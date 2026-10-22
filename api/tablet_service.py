import json
import hmac
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional
from flask import Blueprint, request, jsonify
from base_datos import bd
from auth import requiere_auth
from config import QR_HMAC_SECRET, QR_EXPIRATION_SECONDS, PUNTO_MEDIO_RUTA, KM_TOTALES_RUTA

tablet = Blueprint("tablet", __name__)

TIMEOUT_TERMINAL_MINUTOS = 8
# Con 180 nodos nuevos:
TRAMO_INICIO_IDA = 1
TRAMO_FIN_IDA = PUNTO_MEDIO_RUTA  # nodo 90
TRAMO_INICIO_VUELTA = PUNTO_MEDIO_RUTA + 1  # nodo 91
TRAMO_FIN_VUELTA = 180
TRAMO_TERMINAL_INICIO = 175
TRAMO_TERMINAL_FIN = 180
TRAMO_ORIGEN_INICIO = 1
TRAMO_ORIGEN_FIN = 5


class EstadoTablet:
    _instancia = None

    def __new__(cls):
        if cls._instancia is None:
            cls._instancia = super().__new__(cls)
            cls._instancia._inicializar()
        return cls._instancia

    def _inicializar(self):
        self._direccion_actual = "IDA"
        self._chofer_selecciono = False
        self._fecha_llegada_terminal: Optional[datetime] = None
        self._jornada_activa = False
        self._chofer_rut = ""
        self._bus_id = 0

    def iniciar_jornada(self, chofer_rut: str, bus_id: int, direccion: str = "IDA"):
        self._chofer_rut = chofer_rut
        self._bus_id = bus_id
        self._direccion_actual = direccion
        self._chofer_selecciono = True
        self._fecha_llegada_terminal = None
        self._jornada_activa = True

    def cerrar_jornada(self):
        self._chofer_rut = ""
        self._bus_id = 0
        self._direccion_actual = "IDA"
        self._chofer_selecciono = False
        self._fecha_llegada_terminal = None
        self._jornada_activa = False

    def detectar_direccion(self, tramo_actual: int) -> str:
        if not self._jornada_activa:
            return self._direccion_actual

        if self._chofer_selecciono:
            self._verificar_terminal(tramo_actual)
            return self._direccion_actual

        detectada = "IDA" if tramo_actual <= PUNTO_MEDIO_RUTA else "VUELTA"

        if detectada != self._direccion_actual:
            self._direccion_actual = detectada

        self._verificar_terminal(tramo_actual)
        return self._direccion_actual

    def _verificar_terminal(self, tramo_actual: int):
        es_terminal = (tramo_actual >= TRAMO_TERMINAL_INICIO or
                      tramo_actual <= TRAMO_ORIGEN_FIN)

        if es_terminal and self._fecha_llegada_terminal is None:
            self._fecha_llegada_terminal = datetime.now()

        if self._fecha_llegada_terminal is not None:
            minutos_transcurridos = (datetime.now() - self._fecha_llegada_terminal).total_seconds() / 60

            if minutos_transcurridos >= TIMEOUT_TERMINAL_MINUTOS:
                self._direccion_actual = "VUELTA" if self._direccion_actual == "IDA" else "IDA"
                self._chofer_selecciono = False
                self._fecha_llegada_terminal = None

                bd.registrar_auditoria(
                    accion="SOFT_RESET_DIRECCION",
                    usuario_rut=self._chofer_rut,
                    detalle=f"Nueva dirección: {self._direccion_actual}"
                )

        elif not es_terminal and self._fecha_llegada_terminal is not None:
            self._fecha_llegada_terminal = None

    def seleccionar_direccion(self, direccion: str):
        if direccion in ("IDA", "VUELTA"):
            self._direccion_actual = direccion
            self._chofer_selecciono = True

            bd.registrar_auditoria(
                accion="SELECCION_DIRECCION",
                usuario_rut=self._chofer_rut,
                detalle=f"Dirección seleccionada: {direccion}"
            )

    def desactivar_auto_detect(self):
        self._chofer_selecciono = True

    def activar_auto_detect(self):
        self._chofer_selecciono = False

    def obtener_estado(self) -> dict:
        return {
            "direccion_actual": self._direccion_actual,
            "chofer_selecciono": self._chofer_selecciono,
            "en_terminal": self._fecha_llegada_terminal is not None,
            "jornada_activa": self._jornada_activa,
            "chofer_rut": self._chofer_rut,
            "bus_id": self._bus_id,
        }


estado_tablet = EstadoTablet()


def generar_qr_comprimido(bus_id: int, ruta_id: int, direccion: str, timestamp: int) -> str:
    dir_char = "I" if direccion == "IDA" else "V"
    return f"B{bus_id}|{ruta_id}|{dir_char}|T{timestamp}"


def parsear_qr_comprimido(token: str) -> dict:
    partes = token.split("|")
    if len(partes) < 4:
        return {"exito": False, "mensaje": "QR malformado"}

    try:
        bus_id = int(partes[0].replace("B", ""))
        ruta_id = int(partes[1])
        direccion = "IDA" if partes[2] == "I" else "VUELTA"
        timestamp = int(partes[3].replace("T", ""))

        return {
            "exito": True,
            "bus_id": bus_id,
            "ruta_id": ruta_id,
            "direccion": direccion,
            "timestamp": timestamp,
        }
    except (ValueError, IndexError):
        return {"exito": False, "mensaje": "QR inválido"}


def firmar_qr(data: str) -> str:
    """Genera firma HMAC-SHA256 para datos del QR."""
    return hmac.new(
        QR_HMAC_SECRET.encode(),
        data.encode(),
        hashlib.sha256
    ).hexdigest()


def verificar_firma(data: str, firma: str) -> bool:
    """Verifica que la firma del QR sea válida."""
    firma_calculada = firmar_qr(data)
    return hmac.compare_digest(firma_calculada, firma)


def generar_qr_firmado(bus_id: int, ruta_id: int, direccion: str, timestamp=None) -> str:
    """Genera QR con firma HMAC-SHA256 y timestamp UTC ISO 8601."""
    dir_char = "I" if direccion == "IDA" else "V"
    if timestamp is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    datos = f"B{bus_id}|{ruta_id}|{dir_char}|T{timestamp}"
    firma = firmar_qr(datos)
    return f"{datos}|{firma}"


def _parsear_timestamp_qr(ts_str: str):
    """Parsea timestamp QR: soporta ISO 8601 UTC y unix legacy."""
    ts_str = ts_str.replace("T", "", 1) if ts_str.startswith("T") else ts_str
    # Intentar ISO 8601: 2026-09-15T14:30:00Z
    if "T" in ts_str or "-" in ts_str:
        try:
            dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            return dt.timestamp()
        except (ValueError, TypeError):
            pass
    # Fallback: unix timestamp
    return float(ts_str)


def _verificar_expiracion_qr(timestamp_val: float) -> bool:
    """Retorna True si el QR NO está expirado (es válido)."""
    ahora = datetime.now(timezone.utc).timestamp()
    return (ahora - timestamp_val) <= QR_EXPIRATION_SECONDS


def parsear_qr_firmado(token: str) -> dict:
    """Parsea QR firmado y verifica HMAC-SHA256."""
    partes = token.split("|")

    # Formato nuevo: B{bus}|{ruta}|{dir}|T{ts}|{firma} (5 partes)
    if len(partes) == 5:
        try:
            bus_id = int(partes[0].replace("B", ""))
            ruta_id = int(partes[1])
            direccion = "IDA" if partes[2] == "I" else "VUELTA"
            ts_raw = partes[3].replace("T", "", 1) if partes[3].startswith("T") else partes[3]
            firma = partes[4]

            datos = f"B{bus_id}|{ruta_id}|{partes[2]}|T{ts_raw}"

            if not verificar_firma(datos, firma):
                return {"exito": False, "mensaje": "QR con firma inválida"}

            timestamp_epoch = _parsear_timestamp_qr(ts_raw)
            if not _verificar_expiracion_qr(timestamp_epoch):
                return {"exito": False, "mensaje": "QR expirado"}

            return {
                "exito": True,
                "bus_id": bus_id,
                "ruta_id": ruta_id,
                "direccion": direccion,
                "timestamp": ts_raw,
                "timestamp_epoch": timestamp_epoch,
                "firmado": True,
            }
        except (ValueError, IndexError):
            return {"exito": False, "mensaje": "QR firmado malformado"}

    # Formato legacy sin firma: B{bus}|{ruta}|{dir}|T{ts} (4 partes)
    resultado = parsear_qr_comprimido(token)
    if resultado["exito"]:
        resultado["firmado"] = False
        if not _verificar_expiracion_qr(resultado["timestamp"]):
            return {"exito": False, "mensaje": "QR expirado"}
    return resultado


@tablet.route("/tablet/buses", methods=["GET"])
@requiere_auth
def listar_buses():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    buses = bd.listar_buses_disponibles()
    return jsonify({"exito": True, "buses": buses})


@tablet.route("/tablet/usuarios-baneados", methods=["GET"])
@requiere_auth
def obtener_usuarios_baneados():
    """Retorna lista de IDs de usuarios suspendidos por deuda excedida."""
    baneados = bd.obtener_usuarios_baneados()
    return jsonify({
        "exito": True,
        "baneados": [{"id": u["id"]} for u in baneados],
        "total": len(baneados),
    })


@tablet.route("/tablet/datos-jornada", methods=["GET"])
@requiere_auth
def datos_jornada():
    """Retorna tarifas, ruta y checkpoints para calculo local en la tablet."""
    from config import (
        PRECIO_TRAMO, TARIFA_MINIMA, UMBRAL_TRAMOS_MINIMOS,
        PRECIO_NODO_ABIERTO, PRECIO_NODO_CIUDAD, TARIFA_TOTAL_RUTA,
        KM_TOTALES_RUTA, PUNTO_MEDIO_RUTA
    )

    stats = estado_tablet.obtener_estado()
    bus_id = stats.get("bus_id", 0)

    if not bus_id:
        return jsonify({"exito": False, "mensaje": "No hay jornada activa"}), 400

    # Obtener ruta del bus
    bus = bd.obtener_bus(bus_id) if hasattr(bd, 'obtener_bus') else None
    ruta_id = bus.get("id_ruta") if bus else 1

    # Obtener checkpoints/nodos de la ruta
    checkpoints = bd.obtener_checkpoints(ruta_id)

    return jsonify({
        "exito": True,
        "datos": {
            "tarifas": {
                "precio_tramo": PRECIO_TRAMO,
                "tarifa_minima": TARIFA_MINIMA,
                "umbral_tramos_minimos": UMBRAL_TRAMOS_MINIMOS,
                "precio_nodo_abierto": PRECIO_NODO_ABIERTO,
                "precio_nodo_ciudad": PRECIO_NODO_CIUDAD,
                "tarifa_total_ruta": TARIFA_TOTAL_RUTA,
                "km_total": KM_TOTALES_RUTA,
                "punto_medio": PUNTO_MEDIO_RUTA,
            },
            "ruta": {
                "id": ruta_id,
                "checkpoints": [
                    {
                        "id": cp["id"],
                        "nombre": cp.get("nombre", ""),
                        "latitud": cp["latitud"],
                        "longitud": cp["longitud"],
                        "orden": cp.get("orden", cp["id"]),
                        "tipo": cp.get("tipo", "abierto"),
                    }
                    for cp in checkpoints
                ],
            },
            "bus": {
                "id": bus_id,
            },
        },
        "mensaje": "Datos de jornada para calculo local",
    })


@tablet.route("/tablet/ruta-version/<int:ruta_id>", methods=["GET"])
@requiere_auth
def verificar_version_ruta(ruta_id):
    """Retorna la versión y metadata de una ruta para verificar actualizaciones."""
    ruta = bd.obtener_ruta(ruta_id) if hasattr(bd, 'obtener_ruta') else None
    
    if not ruta:
        return jsonify({"exito": False, "mensaje": "Ruta no encontrada"}), 404
    
    # Obtener cantidad de checkpoints
    checkpoints = bd.obtener_checkpoints(ruta_id)
    
    return jsonify({
        "exito": True,
        "ruta": {
            "id": ruta_id,
            "nombre": ruta.get("nombre", ""),
            "version": ruta.get("version", 1),
            "total_checkpoints": len(checkpoints),
            # `or` para no confiar en 0 de la BD (columna sin migrar / seed viejo)
            "km_total": ruta.get("km_total") or KM_TOTALES_RUTA,
            "tarifa_total": ruta.get("tarifa_maxima") or 4800.0,
            "punto_medio": ruta.get("punto_medio") or PUNTO_MEDIO_RUTA,
        }
    })

