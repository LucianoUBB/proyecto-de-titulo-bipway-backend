import hashlib
import hmac
import json
import logging
import requests
import threading
import time
from datetime import datetime
from typing import Optional

from config import (
    FINTOC_SECRET_KEY,
    FINTOC_WEBHOOK_SECRET,
    FINTOC_API_URL,
    FINTOC_PUBLIC_URL,
    SALDO_MINIMO_RECARGA,
    SALDO_MAXIMO_RECARGA,
    ahora_cl,
)
from models import EstadoPago, Recarga
from base_datos import bd

logger = logging.getLogger("bipway.fintoc")


class FintocService:
    def __init__(self):
        base = FINTOC_API_URL.rstrip("/")
        if base.endswith("/v1"):
            base = base[: -len("/v1")]
        self.api_base = base  # https://api.fintoc.com (los endpoints nuevos son /v2/...)
        self.headers = {
            "Authorization": f"Bearer {FINTOC_SECRET_KEY}",
            "Content-Type": "application/json",
        }
        self._retry_thread = None
        self._retry_running = False

    def _crear_checkout_session(self, monto: float, usuario_rut: str, tipo: str, metadata_extra: dict = None) -> requests.Response:
        metadata = {"usuario_rut": usuario_rut, "tipo": tipo}
        if metadata_extra:
            metadata.update(metadata_extra)
        payload = {
            "amount": int(monto),
            "currency": "CLP",
            # Fintoc exige HTTPS; FINTOC_PUBLIC_URL es el proxy /inter-ruta → :8010
            "success_url": f"{FINTOC_PUBLIC_URL}/api/recarga/retorno?resultado=ok",
            "cancel_url": f"{FINTOC_PUBLIC_URL}/api/recarga/retorno?resultado=cancelado",
            "metadata": metadata,
        }
        return requests.post(
            f"{self.api_base}/v2/checkout_sessions",
            json=payload,
            headers=self.headers,
            timeout=10,
        )

    def crear_link_pago(self, monto: float, usuario_rut: str) -> dict:
        if monto < SALDO_MINIMO_RECARGA:
            return {"exito": False, "mensaje": f"Monto mínimo de recarga: ${SALDO_MINIMO_RECARGA}"}
        if monto > SALDO_MAXIMO_RECARGA:
            return {"exito": False, "mensaje": f"Monto máximo de recarga: ${SALDO_MAXIMO_RECARGA}"}

        billetera = bd.obtener_billetera(usuario_rut)
        if not billetera:
            bd.crear_billetera(usuario_rut, 0.0)
            billetera = bd.obtener_billetera(usuario_rut)

        try:
            respuesta = self._crear_checkout_session(monto, usuario_rut, "recarga_saldo")

            if respuesta.status_code not in (200, 201):
                logger.warning(f"Fintoc error {respuesta.status_code}: {respuesta.text}")
                return self._crear_recarga_pendiente(billetera.id, monto, usuario_rut, f"Error Fintoc: {respuesta.status_code}")

            datos = respuesta.json()

            recarga = Recarga(
                id_billetera=billetera.id,
                monto=monto,
                fintoc_payment_id=datos.get("id", ""),
                link_pago=datos.get("redirect_url", ""),
                estado=EstadoPago.PENDIENTE,
                timestamp=ahora_cl().isoformat(),
            )

            bd.insertar_recarga(recarga)

            return {
                "exito": True,
                "payment_id": datos.get("id"),
                "checkout_url": datos.get("redirect_url"),
                "monto": monto,
            }

        except requests.Timeout:
            logger.warning("Fintoc timeout - creando recarga pendiente")
            return self._crear_recarga_pendiente(billetera.id, monto, usuario_rut, "Timeout de Fintoc")

        except requests.ConnectionError:
            logger.warning("Fintoc connection error - creando recarga pendiente")
            return self._crear_recarga_pendiente(billetera.id, monto, usuario_rut, "Fintoc no disponible")

        except requests.RequestException as e:
            logger.warning(f"Fintoc request error: {e}")
            return self._crear_recarga_pendiente(billetera.id, monto, usuario_rut, str(e))

    def _crear_recarga_pendiente(self, billetera_id: int, monto: float, usuario_rut: str, error: str) -> dict:
        recarga = Recarga(
            id_billetera=billetera_id,
            monto=monto,
            fintoc_payment_id=f"PENDING_{datetime.now().strftime('%Y%m%d%H%M%S')}_{usuario_rut}",
            link_pago="",
            estado=EstadoPago.PENDIENTE,
            timestamp=ahora_cl().isoformat(),
        )

        bd.insertar_recarga(recarga)

        bd.registrar_auditoria(
            accion="RECARGA_PENDIENTE_STANDIN",
            usuario_rut=usuario_rut,
            detalle=f"Monto: ${monto}. Error: {error}. Se reintentara automaticamente.",
        )

        logger.info(f"Recarga pendiente creada para {usuario_rut}: ${monto}")

        return {
            "exito": True,
            "pendiente": True,
            "mensaje": f"Recarga de ${monto} en proceso. Se acreditara cuando el servicio de pagos este disponible.",
            "monto": monto,
            "fintoc_payment_id": recarga.fintoc_payment_id,
        }

    def verificar_pago(self, payment_id: str) -> Optional[dict]:
        try:
            respuesta = requests.get(
                f"{self.api_base}/v2/checkout_sessions/{payment_id}",
                headers=self.headers,
                timeout=10,
            )

            if respuesta.status_code != 200:
                return None

            return respuesta.json()

        except requests.RequestException:
            return None

    def _evento_desde_session(self, session: dict, payment_id: str):
        """Deriva el evento equivalente desde una Checkout Session de Fintoc.

        La clave en nuestra BD es el id de la session (cs_...), por eso el data
        del evento se re-clava con payment_id aunque el payment_intent anidado
        tenga su propio id (pi_...).
        """
        estado = session.get("status")
        pi = (session.get("payment_resource") or {}).get("payment_intent") or {}

        if estado == "finished":
            tipo = {
                "succeeded": "payment_intent.succeeded",
                "failed": "payment_intent.failed",
                "rejected": "payment_intent.rejected",
                "expired": "payment_intent.expired",
                "cancelled": "payment_intent.cancelled",
            }.get(pi.get("status"))
            if tipo:
                return tipo, {**pi, "id": payment_id}
            # p. ej. requires_action: sin estado final, la recarga sigue pendiente
            return None, None

        if estado == "expired":
            return "payment_intent.expired", {"id": payment_id}

        return None, None

    def sincronizar_pago(self, payment_id: str) -> None:
        """Consulta la session en Fintoc y procesa el evento final (si lo hay)."""
        session = self.verificar_pago(payment_id)
        if not session:
            return
        evento, data = self._evento_desde_session(session, payment_id)
        if evento:
            self.procesar_webhook({"type": evento, "data": data}, "")

    def verificar_firma(self, raw_body: bytes, header: str) -> bool:
        """Verifica el header Fintoc-Signature: t=<unix>,v1=<hex>.

        HMAC-SHA256 sobre b"{t}.{raw_body}" con FINTOC_WEBHOOK_SECRET
        (algoritmo oficial: docs.fintoc.com → Validate webhook signatures).
        """
        if not FINTOC_WEBHOOK_SECRET:
            logger.warning("[WEBHOOK] FINTOC_WEBHOOK_SECRET no configurado — rechazando")
            return False
        if not header:
            logger.warning("[WEBHOOK] sin header Fintoc-Signature (¿proxy de la U lo strippeó?)")
            return False
        try:
            partes = dict(p.split("=", 1) for p in header.split(","))
            ts, v1 = partes.get("t", ""), partes.get("v1", "")
            if not ts or not v1:
                logger.warning(f"[WEBHOOK] header malformado: {header[:80]}")
                return False
            # Anti-replay: ±5 min según docs de Fintoc. Los handlers ya son
            # idempotentes (cambiar_estado_recarga_condicional), así que este
            # margen es defensa en profundidad, no la única barrera.
            if abs(time.time() - int(ts)) > 300:
                logger.warning(
                    f"[WEBHOOK] timestamp fuera de ventana (t={ts}, now={int(time.time())})"
                )
                return False
            mensaje = ts.encode("utf-8") + b"." + raw_body
            esperado = hmac.new(
                FINTOC_WEBHOOK_SECRET.encode("utf-8"),
                mensaje,
                hashlib.sha256,
            ).hexdigest()
            ok = hmac.compare_digest(esperado, v1)
            if not ok:
                logger.warning(
                    f"[WEBHOOK] firma no coincide (esperado={esperado[:12]}… "
                    f"recibido={v1[:12]}…)"
                )
            return ok
        except Exception as e:
            logger.warning(f"[WEBHOOK] error verificando firma: {e}")
            return False

    def procesar_webhook(self, payload: dict, signature: str) -> dict:
        event_type = payload.get("type", "")
        data = payload.get("data", {})
        payment_id = data.get("id", "")

        if event_type == "payment_intent.succeeded":
            return self._handle_pago_aprobado(data)
        elif event_type == "payment_intent.expired":
            return self._finalizar_no_aprobado(payment_id, EstadoPago.EXPIRADO)
        elif event_type in (
            "payment_intent.cancelled",
            "payment_intent.failed",
            "payment_intent.rejected",
        ):
            return self._finalizar_no_aprobado(payment_id, EstadoPago.RECHAZADO)
        elif event_type == "checkout_session.finished":
            pi = (data.get("payment_resource") or {}).get("payment_intent") or {}
            pi_status = pi.get("status")
            if pi_status == "succeeded":
                # La clave BD es el id de la session (cs_), no el del intent (pi_)
                return self._handle_pago_aprobado({**pi, "id": payment_id})
            if pi_status in ("failed", "rejected"):
                return self._finalizar_no_aprobado(payment_id, EstadoPago.RECHAZADO)
            if pi_status == "expired":
                return self._finalizar_no_aprobado(payment_id, EstadoPago.EXPIRADO)
            return {"procesado": True, "mensaje": f"Session finished sin estado final (pi={pi_status})"}
        elif event_type == "checkout_session.expired":
            return self._finalizar_no_aprobado(payment_id, EstadoPago.EXPIRADO)
        else:
            return {"procesado": False, "mensaje": f"Evento no manejado: {event_type}"}

    def _handle_pago_aprobado(self, data: dict) -> dict:
        payment_id = data.get("id", "")
        metadata = data.get("metadata", {})

        recarga = bd.obtener_recarga_por_fintoc_id(payment_id)
        if not recarga:
            return {"procesado": False, "mensaje": "Recarga no encontrada en BD"}

        if recarga.estado == EstadoPago.APROBADO:
            return {"procesado": True, "mensaje": "Pago ya procesado previamente"}

        # Cerradura atómica: solo la llamada que gane la carrera (rowcount==1) acredita.
        # 'cancelada' participa: si el usuario canceló en la app pero Fintoc cobró
        # igual, el succeeded firmado significa dinero cobrado y hay que acreditarlo.
        transiciono = bd.cambiar_estado_recarga_condicional(
            payment_id,
            EstadoPago.APROBADO,
            estados_origen=("pendiente", "procesando", "cancelada"),
        )
        if not transiciono:
            return {"procesado": True, "mensaje": "Pago ya procesado (carrera o estado terminal)"}

        billetera = bd.obtener_billetera_por_id(recarga.id_billetera)
        usuario_rut = billetera.rut_usuario if billetera else metadata.get("usuario_rut", "")
        if not usuario_rut:
            logger.error(f"[WEBHOOK] {payment_id}: sin usuario_rut, estado APROBADO sin acreditar")
            return {"procesado": True, "mensaje": "Estado aprobado, pero sin usuario para acreditar"}

        bd.incrementar_saldo(usuario_rut, recarga.monto)

        # Evaluar si la recarga reactiva la cuenta por deuda
        bd.evaluar_suspension_deuda(usuario_rut)

        logger.info(f"[WEBHOOK] {payment_id}: +${recarga.monto} para {usuario_rut}")
        return {
            "procesado": True,
            "mensaje": f"Saldo actualizado: +${recarga.monto} para RUT {usuario_rut}",
        }

    def _finalizar_no_aprobado(self, payment_id: str, nuevo_estado: EstadoPago) -> dict:
        if not payment_id:
            return {"procesado": False, "mensaje": "Sin payment_id"}

        recarga = bd.obtener_recarga_por_fintoc_id(payment_id)
        if not recarga:
            return {"procesado": False, "mensaje": "Recarga no encontrada en BD"}

        if recarga.estado == EstadoPago.APROBADO:
            logger.warning(f"[WEBHOOK] Evento {nuevo_estado.value} ignorado: {payment_id} ya APROBADO")
            return {"procesado": True, "mensaje": "Evento ignorado: recarga ya aprobada (no se sobrescribe)"}

        ok = bd.cambiar_estado_recarga_condicional(
            payment_id, nuevo_estado, estados_origen=("pendiente", "procesando")
        )
        if ok:
            return {"procesado": True, "mensaje": f"Recarga marcada como {nuevo_estado.value}"}
        return {
            "procesado": True,
            "mensaje": f"Sin cambios: estado terminal o concurrente ({recarga.estado.value})",
        }

    # =====================================================
    # STAND-IN: Reintentar recargas pendientes
    # =====================================================

    def iniciar_retry_background(self):
        if self._retry_running:
            return

        self._retry_running = True
        self._retry_thread = threading.Thread(target=self._retry_loop, daemon=True)
        self._retry_thread.start()
        logger.info("[STAND-IN] Background retry thread iniciado")

    def _retry_loop(self):
        while self._retry_running:
            time.sleep(300)  # Cada 5 minutos
            try:
                self.reintentar_recargas_pendientes()
            except Exception as e:
                logger.error(f"[STAND-IN] Error en retry: {e}")

    def reintentar_recargas_pendientes(self) -> dict:
        cursor = bd._conexion.cursor()
        cursor.execute(
            """SELECT r.*, b.rut_usuario FROM recarga r
               JOIN billetera b ON r.id_billetera = b.id
               WHERE r.estado = 'pendiente'
               AND r.fintoc_payment_id LIKE 'PENDING_%'
               AND r.timestamp > datetime('now', '-24 hours')""",
        )
        pendientes = cursor.fetchall()

        if not pendientes:
            return {"procesadas": 0, "mensaje": "No hay recargas pendientes"}

        procesadas = 0
        errores = 0

        for recarga in pendientes:
            try:
                monto = recarga["monto"]
                usuario_rut = recarga["rut_usuario"]

                respuesta = self._crear_checkout_session(
                    monto,
                    usuario_rut,
                    "recarga_saldo_retry",
                    {"original_payment_id": recarga["fintoc_payment_id"]},
                )

                if respuesta.status_code in (200, 201):
                    datos = respuesta.json()
                    nuevo_payment_id = datos.get("id", "")

                    cursor.execute(
                        "UPDATE recarga SET fintoc_payment_id = ?, link_pago = ?, estado = 'procesando' WHERE id = ?",
                        (nuevo_payment_id, datos.get("redirect_url", ""), recarga["id"]),
                    )
                    bd._conexion.commit()

                    bd.registrar_auditoria(
                        accion="STANDIN_RETRY_EXITOSO",
                        usuario_rut=usuario_rut,
                        detalle=f"Recarga ${monto} reenviada a Fintoc. Nuevo ID: {nuevo_payment_id}",
                    )

                    procesadas += 1
                    logger.info(f"[STAND-IN] Recarga {recarga['id']} reenviada exitosamente")
                else:
                    errores += 1
                    logger.warning(f"[STAND-IN] Retry falló para recarga {recarga['id']}: {respuesta.status_code}")

            except Exception as e:
                errores += 1
                logger.warning(f"[STAND-IN] Error en retry de recarga {recarga['id']}: {e}")

        return {
            "procesadas": procesadas,
            "errores": errores,
            "total_pendientes": len(pendientes),
        }

    def obtener_recargas_pendientes(self, usuario_rut: str = None) -> list:
        cursor = bd._conexion.cursor()
        if usuario_rut:
            cursor.execute(
                """SELECT r.*, b.rut_usuario FROM recarga r
                   JOIN billetera b ON r.id_billetera = b.id
                   WHERE b.rut_usuario = ? AND r.estado IN ('pendiente', 'procesando')
                   ORDER BY r.timestamp DESC""",
                (usuario_rut,),
            )
        else:
            cursor.execute(
                """SELECT r.*, b.rut_usuario FROM recarga r
                   JOIN billetera b ON r.id_billetera = b.id
                   WHERE r.estado IN ('pendiente', 'procesando')
                   ORDER BY r.timestamp DESC""",
            )
        return [dict(f) for f in cursor.fetchall()]

    def cancelar_recarga_pendiente(self, recarga_id: int, usuario_rut: str) -> bool:
        cursor = bd._conexion.cursor()
        cursor.execute(
            """UPDATE recarga SET estado = ? WHERE id = ?
               AND estado IN ('pendiente', 'procesando')
               AND id_billetera IN (SELECT id FROM billetera WHERE rut_usuario = ?)""",
            (EstadoPago.CANCELADA.value, recarga_id, usuario_rut),
        )
        bd._conexion.commit()

        if cursor.rowcount > 0:
            bd.registrar_auditoria(
                accion="RECARGA_CANCELADA",
                usuario_rut=usuario_rut,
                detalle=f"Recarga {recarga_id} cancelada por el usuario",
            )
            return True
        return False


fintoc_service = FintocService()
