import json
import hmac
import hashlib
from datetime import datetime, timedelta
from typing import Optional
from flask import Blueprint, request, jsonify
from base_datos import bd
from auth import requiere_auth
from config import QR_HMAC_SECRET, QR_EXPIRATION_SECONDS

tablet = Blueprint("tablet", __name__)

PUNTO_MEDIO_RUTA = 765
TIMEOUT_TERMINAL_MINUTOS = 8
TRAMO_INICIO_IDA = 1
TRAMO_FIN_IDA = 765
TRAMO_INICIO_VUELTA = 766
TRAMO_FIN_VUELTA = 1529
TRAMO_TERMINAL_INICIO = 1525
TRAMO_TERMINAL_FIN = 1529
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


def generar_qr_firmado(bus_id: int, ruta_id: int, direccion: str, timestamp: int) -> str:
    """Genera QR con firma HMAC-SHA256."""
    dir_char = "I" if direccion == "IDA" else "V"
    datos = f"B{bus_id}|{ruta_id}|{dir_char}|T{timestamp}"
    firma = firmar_qr(datos)
    return f"{datos}|{firma}"


def parsear_qr_firmado(token: str) -> dict:
    """Parsea QR firmado y verifica HMAC-SHA256."""
    partes = token.split("|")

    # Formato nuevo: B{bus}|{ruta}|{dir}|T{ts}|{firma} (5 partes)
    if len(partes) == 5:
        try:
            bus_id = int(partes[0].replace("B", ""))
            ruta_id = int(partes[1])
            direccion = "IDA" if partes[2] == "I" else "VUELTA"
            timestamp = int(partes[3].replace("T", ""))
            firma = partes[4]

            datos = f"B{bus_id}|{ruta_id}|{partes[2]}|T{timestamp}"

            if not verificar_firma(datos, firma):
                return {"exito": False, "mensaje": "QR con firma inválida"}

            ahora = int(datetime.now().timestamp())
            if (ahora - timestamp) > QR_EXPIRATION_SECONDS:
                return {"exito": False, "mensaje": "QR expirado"}

            return {
                "exito": True,
                "bus_id": bus_id,
                "ruta_id": ruta_id,
                "direccion": direccion,
                "timestamp": timestamp,
                "firmado": True,
            }
        except (ValueError, IndexError):
            return {"exito": False, "mensaje": "QR firmado malformado"}

    # Formato legacy sin firma: B{bus}|{ruta}|{dir}|T{ts} (4 partes)
    resultado = parsear_qr_comprimido(token)
    if resultado["exito"]:
        resultado["firmado"] = False
        ahora = int(datetime.now().timestamp())
        if (ahora - resultado["timestamp"]) > QR_EXPIRATION_SECONDS:
            return {"exito": False, "mensaje": "QR expirado"}
    return resultado


@tablet.route("/tablet/buses", methods=["GET"])
@requiere_auth
def listar_buses():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    buses = bd.listar_buses_disponibles()
    return jsonify({"exito": True, "buses": buses})


@tablet.route("/tablet/estado", methods=["GET"])
@requiere_auth
def obtener_estado_tablet():
    estado = estado_tablet.obtener_estado()
    return jsonify({"exito": True, "estado": estado})


@tablet.route("/tablet/direccion", methods=["POST"])
@requiere_auth
def seleccionar_direccion():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    data = request.get_json()
    if not data or "direccion" not in data:
        return jsonify({"exito": False, "mensaje": "direccion es requerido"}), 400

    direccion = data["direccion"].upper()
    if direccion not in ("IDA", "VUELTA"):
        return jsonify({"exito": False, "mensaje": "direccion debe ser IDA o VUELTA"}), 400

    estado_tablet.seleccionar_direccion(direccion)
    return jsonify({"exito": True, "direccion": direccion})


@tablet.route("/tablet/auto-detect", methods=["POST"])
@requiere_auth
def toggle_auto_detect():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    data = request.get_json()
    activar = data.get("activar", True)

    if activar:
        estado_tablet.activar_auto_detect()
    else:
        estado_tablet.desactivar_auto_detect()

    return jsonify({"exito": True, "auto_detect": activar})


@tablet.route("/tablet/detectar", methods=["POST"])
@requiere_auth
def detectar_direccion_endpoint():
    data = request.get_json()
    if not data or "tramo" not in data:
        return jsonify({"exito": False, "mensaje": "tramo es requerido"}), 400

    tramo = data["tramo"]
    direccion = estado_tablet.detectar_direccion(tramo)

    return jsonify({
        "exito": True,
        "direccion": direccion,
        "tramo": tramo,
        "auto_detectado": not estado_tablet._chofer_selecciono,
    })


@tablet.route("/tablet/qr/generar", methods=["POST"])
@requiere_auth
def generar_qr():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    data = request.get_json()
    if not data or "bus_id" not in data or "ruta_id" not in data:
        return jsonify({"exito": False, "mensaje": "bus_id y ruta_id son requeridos"}), 400

    bus_id = data["bus_id"]
    ruta_id = data["ruta_id"]
    direccion = estado_tablet.detectar_direccion(data.get("tramo_actual", PUNTO_MEDIO_RUTA))
    timestamp = int(datetime.now().timestamp())

    qr_token = generar_qr_firmado(bus_id, ruta_id, direccion, timestamp)

    return jsonify({
        "exito": True,
        "token_qr": qr_token,
        "direccion": direccion,
        "timestamp": timestamp,
    })


@tablet.route("/tablet/qr/validar", methods=["POST"])
@requiere_auth
def validar_qr():
    data = request.get_json()
    if not data or "token_qr" not in data:
        return jsonify({"exito": False, "mensaje": "token_qr es requerido"}), 400

    resultado = parsear_qr_firmado(data["token_qr"])

    if not resultado["exito"]:
        return jsonify(resultado), 400

    timestamp = resultado["timestamp"]
    ahora = int(datetime.now().timestamp())
    if (ahora - timestamp) > 30:
        return jsonify({"exito": False, "mensaje": "Token QR expirado"}), 400

    return jsonify(resultado)


@tablet.route("/tablet/iniciar-jornada", methods=["POST"])
@requiere_auth
def iniciar_jornada_tablet():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    data = request.get_json()
    if not data or "bus_id" not in data:
        return jsonify({"exito": False, "mensaje": "bus_id es requerido"}), 400

    direccion = data.get("direccion", "IDA").upper()
    if direccion not in ("IDA", "VUELTA"):
        return jsonify({"exito": False, "mensaje": "direccion debe ser IDA o VUELTA"}), 400

    estado_tablet.iniciar_jornada(request.usuario_rut, data["bus_id"], direccion)

    return jsonify({
        "exito": True,
        "mensaje": f"Jornada iniciada en dirección {direccion}",
        "estado": estado_tablet.obtener_estado(),
    })


@tablet.route("/tablet/cerrar-jornada", methods=["POST"])
@requiere_auth
def cerrar_jornada_tablet():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    estado_tablet.cerrar_jornada()

    return jsonify({
        "exito": True,
        "mensaje": "Jornada cerrada",
    })


@tablet.route("/tablet/audit/sync", methods=["POST"])
@requiere_auth
def sync_audit_local():
    data = request.get_json()
    if not data or "transacciones" not in data:
        return jsonify({"exito": False, "mensaje": "transacciones es requerido"}), 400

    transacciones = data["transacciones"]
    if not isinstance(transacciones, list):
        return jsonify({"exito": False, "mensaje": "transacciones debe ser un array"}), 400

    guardadas = 0
    for tx in transacciones:
        try:
            bd.registrar_auditoria(
                accion=f"AUDIT_LOCAL_{tx.get('tipo', 'UNKNOWN').upper()}",
                usuario_rut=request.usuario_rut,
                detalle=json.dumps({
                    'local_uuid': tx.get('local_uuid'),
                    'bus_id': tx.get('bus_id'),
                    'passenger_rut': tx.get('passenger_rut'),
                    'amount': tx.get('amount'),
                    'direction': tx.get('direction'),
                    'tramo_subida': tx.get('tramo_subida'),
                    'tramo_bajada': tx.get('tramo_bajada'),
                    'token_qr': tx.get('token_qr'),
                    'timestamp_device': tx.get('timestamp'),
                }),
                ip_address=request.remote_addr,
            )
            guardadas += 1
        except Exception:
            continue

    return jsonify({
        "exito": True,
        "mensaje": f"{guardadas} transacciones sincronizadas",
        "recibidas": len(transacciones),
        "guardadas": guardadas,
    })


@tablet.route("/tablet/audit/verify", methods=["GET"])
@requiere_auth
def verify_audit_local():
    stats = estado_tablet.obtener_estado()
    return jsonify({
        "exito": True,
        "estado_tablet": stats,
        "mensaje": "Verificacion de auditoria local",
    })
