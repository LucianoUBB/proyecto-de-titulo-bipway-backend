import hashlib
import hmac
import json
import logging
import requests
import threading
import time
from datetime import datetime
from typing import Optional

from config import FINTOC_SECRET_KEY, FINTOC_WEBHOOK_SECRET, FINTOC_API_URL, SALDO_MINIMO_RECARGA, SALDO_MAXIMO_RECARGA
from models import EstadoPago, Recarga
from base_datos import bd

logger = logging.getLogger("bipway.fintoc")


class FintocService:
    def __init__(self):
        self.api_url = FINTOC_API_URL
        self.headers = {
            "Authorization": f"Bearer {FINTOC_SECRET_KEY}",
            "Content-Type": "application/json",
        }
        self._retry_thread = None
        self._retry_running = False

    def crear_link_pago(self, monto: float, usuario_rut: str, receptor_id: str) -> dict:
        if monto < SALDO_MINIMO_RECARGA:
            return {"exito": False, "mensaje": f"Monto mínimo de recarga: ${SALDO_MINIMO_RECARGA}"}
        if monto > SALDO_MAXIMO_RECARGA:
            return {"exito": False, "mensaje": f"Monto máximo de recarga: ${SALDO_MAXIMO_RECARGA}"}

        billetera = bd.obtener_billetera(usuario_rut)
        if not billetera:
            bd.crear_billetera(usuario_rut, 0.0)
            billetera = bd.obtener_billetera(usuario_rut)

        payload = {
            "amount": int(monto),
            "currency": "CLP",
            "receiver_id": receptor_id,
            "description": f"Recarga BipWay - RUT {usuario_rut}",
            "metadata": {
                "usuario_rut": usuario_rut,
                "tipo": "recarga_saldo",
            },
        }

        try:
            respuesta = requests.post(
                f"{self.api_url}/payment_intents",
                json=payload,
                headers=self.headers,
                timeout=15,
            )

            if respuesta.status_code not in (200, 201):
                logger.warning(f"Fintoc error {respuesta.status_code}: {respuesta.text}")
                return self._crear_recarga_pendiente(billetera.id, monto, usuario_rut, f"Error Fintoc: {respuesta.status_code}")

            datos = respuesta.json()

            recarga = Recarga(
                id_billetera=billetera.id,
                monto=monto,
                fintoc_payment_id=datos.get("id", ""),
                link_pago=datos.get("checkout_url", ""),
                estado=EstadoPago.PENDIENTE,
                timestamp=datetime.now().isoformat(),
            )

            bd.insertar_recarga(recarga)

            return {
                "exito": True,
                "payment_id": datos.get("id"),
                "checkout_url": datos.get("checkout_url"),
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
            timestamp=datetime.now().isoformat(),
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
                f"{self.api_url}/payment_intents/{payment_id}",
                headers=self.headers,
                timeout=15,
            )

            if respuesta.status_code != 200:
                return None

            return respuesta.json()

        except requests.RequestException:
            return None

    def verificar_firma(self, payload: dict, signature: str) -> bool:
        if not FINTOC_WEBHOOK_SECRET:
            logger.warning("FINTOC_WEBHOOK_SECRET no configurado — rechazando firma")
            return False
        if not signature:
            return False
        try:
            payload_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            expected = hmac.new(
                FINTOC_WEBHOOK_SECRET.encode("utf-8"),
                payload_bytes,
                hashlib.sha256,
            ).hexdigest()
            return hmac.compare_digest(expected, signature)
        except Exception:
            return False

    def procesar_webhook(self, payload: dict, signature: str) -> dict:
        event_type = payload.get("type", "")
        data = payload.get("data", {})

        if event_type == "payment_intent.succeeded":
            return self._handle_pago_aprobado(data)
        elif event_type == "payment_intent.expired":
            return self._handle_pago_expirado(data)
        elif event_type == "payment_intent.cancelled":
            return self._handle_pago_cancelado(data)
        else:
            return {"procesado": False, "mensaje": f"Evento no manejado: {event_type}"}

    def _handle_pago_aprobado(self, data: dict) -> dict:
        payment_id = data.get("id", "")
        metadata = data.get("metadata", {})
        usuario_rut = metadata.get("usuario_rut", "")

        recarga = bd.obtener_recarga_por_fintoc_id(payment_id)
        if not recarga:
            return {"procesado": False, "mensaje": "Recarga no encontrada en BD"}

        if recarga.estado == EstadoPago.APROBADO:
            return {"procesado": True, "mensaje": "Pago ya procesado previamente"}

        bd.actualizar_estado_recarga(payment_id, EstadoPago.APROBADO)
        bd.incrementar_saldo(usuario_rut, recarga.monto)

        return {
            "procesado": True,
            "mensaje": f"Saldo actualizado: +${recarga.monto} para RUT {usuario_rut}",
        }

    def _handle_pago_expirado(self, data: dict) -> dict:
        payment_id = data.get("id", "")
        bd.actualizar_estado_recarga(payment_id, EstadoPago.EXPIRADO)
        return {"procesado": True, "mensaje": "Pago expirado registrado"}

    def _handle_pago_cancelado(self, data: dict) -> dict:
        payment_id = data.get("id", "")
        bd.actualizar_estado_recarga(payment_id, EstadoPago.RECHAZADO)
        return {"procesado": True, "mensaje": "Pago cancelado registrado"}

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

                payload = {
                    "amount": int(monto),
                    "currency": "CLP",
                    "description": f"Recarga BipWay - RUT {usuario_rut} (retry)",
                    "metadata": {
                        "usuario_rut": usuario_rut,
                        "tipo": "recarga_saldo_retry",
                        "original_payment_id": recarga["fintoc_payment_id"],
                    },
                }

                respuesta = requests.post(
                    f"{self.api_url}/payment_intents",
                    json=payload,
                    headers=self.headers,
                    timeout=15,
                )

                if respuesta.status_code in (200, 201):
                    datos = respuesta.json()
                    nuevo_payment_id = datos.get("id", "")

                    cursor.execute(
                        "UPDATE recarga SET fintoc_payment_id = ?, link_pago = ?, estado = 'procesando' WHERE id = ?",
                        (nuevo_payment_id, datos.get("checkout_url", ""), recarga["id"]),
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
            """UPDATE recarga SET estado = 'cancelada' WHERE id = ?
               AND id_billetera IN (SELECT id FROM billetera WHERE rut_usuario = ?)""",
            (recarga_id, usuario_rut),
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
