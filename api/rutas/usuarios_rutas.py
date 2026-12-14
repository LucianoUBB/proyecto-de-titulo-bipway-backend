# Usuarios â€” perfil, saldo, deuda, escaneo y verificaciÃ³n de email.
from flask import request, jsonify
from datetime import datetime, timedelta, timezone
import time
import uuid
from datos.base_datos import bd
from models import Usuario
from auth import requiere_auth
from servicios.limiter_config import limiter
from config import VERIFICACION_EXPIRA_HORAS
from servicios.email_service import enviar_verificacion_email
from rutas.routes import api, _MSG_PASSWORD, _validar_nombre, _hash_password, _password_es_fuerte, _check_password


@api.route("/usuario/<rut>", methods=["GET"])
@requiere_auth
def obtener_usuario(rut: str):
    if request.usuario_rut != rut and not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    usuario = bd.obtener_usuario(rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    resp = usuario.to_dict()
    resp["saldo"] = bd.obtener_saldo(rut)
    return jsonify({"exito": True, "usuario": resp})


@api.route("/usuario/password", methods=["PUT"])
@requiere_auth
@limiter.limit("5/minute")
def cambiar_password():
    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    password_actual = data.get("password_actual", "")
    password_nuevo = data.get("password_nuevo", "")

    if not password_actual or not password_nuevo:
        return jsonify({"exito": False, "mensaje": "Password actual y nuevo son requeridos"}), 400

    if not _password_es_fuerte(password_nuevo):
        return jsonify({"exito": False, "mensaje": _MSG_PASSWORD}), 400

    usuario = bd.obtener_usuario(request.usuario_rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    if usuario.password_hash and not _check_password(password_actual, usuario.password_hash):
        return jsonify({"exito": False, "mensaje": "Password actual incorrecto"}), 400

    nuevo_hash = _hash_password(password_nuevo)
    if bd.actualizar_password(request.usuario_rut, nuevo_hash):
        bd.registrar_auditoria("CAMBIO_PASSWORD", request.usuario_rut, "Password actualizado", request.remote_addr)
        return jsonify({"exito": True, "mensaje": "Password actualizado exitosamente"})
    return jsonify({"exito": False, "mensaje": "Error al actualizar password"}), 500




# Actualiza el nombre del pasajero autenticado (pantalla 'Mis Datos').
@api.route("/usuario/perfil", methods=["PUT"])
@requiere_auth
@limiter.limit("10/minute")
def actualizar_perfil():
    data = request.get_json()
    if not data or "nombre" not in data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    nombre = (data.get("nombre") or "").strip()
    if not _validar_nombre(nombre):
        return jsonify({"exito": False, "mensaje": "El nombre debe tener entre 2 y 50 caracteres"}), 400

    if bd.actualizar_usuario_nombre(request.usuario_rut, nombre):
        bd.registrar_auditoria("ACTUALIZAR_PERFIL", request.usuario_rut,
                               f"Nombre actualizado a '{nombre}'", request.remote_addr)
        return jsonify({
            "exito": True,
            "mensaje": "Nombre actualizado",
            "datos": {"nombre": nombre},
        })
    return jsonify({"exito": False, "mensaje": "Error al actualizar el nombre"}), 500


@api.route("/saldo", methods=["GET"])
@requiere_auth
def obtener_saldo():
    usuario = bd.obtener_usuario(request.usuario_rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404
    saldo = bd.obtener_saldo(request.usuario_rut)
    return jsonify({"exito": True, "saldo": saldo})




# Verifica deuda de un pasajero. Endpoint pÃºblico (sin auth) para el validador.
@api.route("/verificar-deuda/<int:user_id>", methods=["GET"])
def verificar_deuda_usuario(user_id):
    rut = bd.obtener_rut_por_id(user_id)
    if not rut:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404
    resultado = bd.verificar_deuda(rut)
    return jsonify({"exito": True, **resultado})


@api.route("/rutas", methods=["GET"])
@requiere_auth
def listar_rutas():
    rutas = bd.listar_rutas()
    return jsonify({
        "exito": True,
        "rutas": rutas,
    })




# Eventos de escaneo notificados por el validador: {rut: timestamp}
_scan_events: dict = {}


# El validador llama esto despuÃ©s de un escaneo exitoso para notificar al pasajero.
@api.route("/scan-notify", methods=["POST"])
@requiere_auth
def scan_notify():
    data = request.get_json()
    rut = data.get("rut") if data else None
    if not rut:
        return jsonify({"exito": False, "mensaje": "RUT requerido"}), 400

    _scan_events[rut] = time.time()

    # Limpiar eventos viejos (> 30 segundos)
    ahora = time.time()
    ruts_a_limpiar = [r for r, t in _scan_events.items() if ahora - t > 30]
    for r in ruts_a_limpiar:
        del _scan_events[r]

    return jsonify({"exito": True, "mensaje": "Scan notificado"})




# El frontend llama esto para verificar si alguien escaneÃ³ su QR.
@api.route("/scan-check/<rut>", methods=["GET"])
def scan_check(rut):
    timestamp = _scan_events.get(rut)
    if timestamp and (time.time() - timestamp) < 10:
        # Evento reciente (< 10 segundos)
        del _scan_events[rut]  # Consumir el evento
        return jsonify({"exito": True, "escaneado": True})
    return jsonify({"exito": True, "escaneado": False})


# =====================================================
# ADMIN - GESTION DE PERSONAL
# =====================================================


@api.route("/verificar-email/<token>", methods=["GET"])
def verificar_email(token):
    rut = bd.verificar_usuario_por_token(token)
    if not rut:
        return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
        <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
        <h1 style="color:#d32f2f;">Enlace expirado o invÃ¡lido</h1>
        <p>El enlace de verificaciÃ³n no es vÃ¡lido o ya expirÃ³.</p>
        <p>Solicita uno nuevo desde la app.</p>
        </body></html>""", 400

    bd.registrar_auditoria("VERIFICACION_EMAIL", rut, "email_verificado", request.remote_addr)
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
    <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
    <h1 style="color:#2E7D32;">âœ‰ï¸ Correo verificado</h1>
    <p>Tu correo ha sido verificado exitosamente.</p>
    <p style="font-size:18px;">Ya puedes iniciar sesiÃ³n en BipWay.</p>
    </body></html>""", 200


@api.route("/reenviar-verificacion", methods=["POST"])
@limiter.limit("3/minute")
def reenviar_verificacion():
    data = request.get_json()
    if not data or "email" not in data:
        return jsonify({"exito": False, "mensaje": "Email requerido"}), 400

    email = data["email"].strip()
    cursor = bd._conexion.cursor()
    cursor.execute("SELECT rut, nombre, verificado FROM usuarios WHERE email = %s", (email,))
    fila = cursor.fetchone()

    if not fila:
        return jsonify({"exito": False, "mensaje": "Si el correo estÃ¡ registrado, recibirÃ¡s un enlace."}), 200

    if fila["verificado"]:
        return jsonify({"exito": False, "mensaje": "Tu correo ya estÃ¡ verificado. Puedes iniciar sesiÃ³n."}), 200

    ver_token = uuid.uuid4().hex
    ver_expira = (datetime.now(timezone.utc) + timedelta(hours=VERIFICACION_EXPIRA_HORAS)).strftime("%Y-%m-%d %H:%M:%S")
    bd.setear_token_verificacion(fila["rut"], ver_token, ver_expira)

    enviar_verificacion_email(email, fila["nombre"], ver_token)
    return jsonify({"exito": True, "mensaje": "Si el correo estÃ¡ registrado, recibirÃ¡s un enlace de verificaciÃ³n."}), 200


@api.route("/estado-verificacion/<email>", methods=["GET"])
def estado_verificacion(email):
    verificado = bd.esta_verificado_por_email(email)
    return jsonify({"exito": True, "verificado": verificado})


# =====================================================
# SUSPENSION Y REACTIVACION DE CUENTA
# =====================================================

