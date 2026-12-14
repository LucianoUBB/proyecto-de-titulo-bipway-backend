# Auth â€” login, logout, registro y verificaciÃ³n de contraseÃ±a.
from flask import request, jsonify
from datetime import datetime, timedelta, timezone
import uuid
import secrets
from datos.base_datos import bd
from models import Usuario, Personal
from auth import requiere_auth
from auth import generar_token
from servicios.limiter_config import limiter
from config import VERIFICACION_EXPIRA_HORAS, JWT_EXPIRATION_HOURS_CHOFER
from servicios.email_service import enviar_verificacion_email, enviar_recuperacion_password_email
from rutas.routes import api, _MSG_CREDENCIALES_INVALIDAS, _MSG_PASSWORD, _asignar_user_id, _hash_password, _check_password, _login_base, _login_verificar_password, _validar_alta_usuario, _password_es_fuerte


# Login exclusivo para la app Frontend (pasajeros). Solo busca en tabla usuarios.
@api.route("/login/pasajero", methods=["POST"])
@limiter.limit("10/minute")
def login_pasajero():
    base, error = _login_base()
    if error:
        return error
    data, rut, client_ip = base

    usuario = bd.obtener_usuario(rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": _MSG_CREDENCIALES_INVALIDAS}), 401

    if not usuario.activo:
        return jsonify({"exito": False, "mensaje": "Tu cuenta estÃ¡ suspendida. Revisa tu correo para reactivarla."}), 403

    if not usuario.verificado:
        return jsonify({"exito": False, "mensaje": "Correo no verificado. Revisa tu bandeja de entrada."}), 403

    error = _login_verificar_password(usuario, data.get("password", ""), client_ip)
    if error:
        return error

    # Asegurar user_id (solo tabla usuarios, como siempre)
    if not usuario.user_id:
        usuario.user_id = _asignar_user_id("usuarios", usuario.rut, incluir_personal=False)

    session_id = str(uuid.uuid4())
    bd.actualizar_session_id(usuario.rut, session_id, "usuarios")
    token = generar_token(usuario.user_id, usuario.rut, "usuarios", session_id)
    bd.registrar_auditoria("LOGIN_PASAJERO", usuario.rut, "app=frontend", request.remote_addr)

    saldo = bd.obtener_saldo(usuario.rut)
    resp = usuario.to_dict()
    resp["saldo"] = saldo

    return jsonify({
        "exito": True,
        "token": token,
        "usuario": resp,
    })




# Login exclusivo para la app Validador (choferes). Solo busca en tabla personal.
@api.route("/login/chofer", methods=["POST"])
@limiter.limit("10/minute")
def login_chofer():
    base, error = _login_base()
    if error:
        return error
    data, rut, client_ip = base

    personal = bd.obtener_personal(rut)
    if not personal:
        return jsonify({"exito": False, "mensaje": _MSG_CREDENCIALES_INVALIDAS}), 401

    if personal.activo != 1:
        return jsonify({"exito": False, "mensaje": "Cuenta desactivada. Contacta al administrador."}), 403

    error = _login_verificar_password(personal, data.get("password", ""), client_ip)
    if error:
        return error

    # Asegurar user_id
    if not personal.user_id:
        personal.user_id = _asignar_user_id("personal", personal.rut)

    session_id = str(uuid.uuid4())
    bd.actualizar_session_id(personal.rut, session_id, "personal")
    # SesiÃ³n de jornada laboral del chofer/admin del validador
    token = generar_token(personal.user_id, personal.rut, "personal", session_id,
                          horas=JWT_EXPIRATION_HOURS_CHOFER)
    bd.registrar_auditoria("LOGIN_CHOFER", personal.rut, "app=validador", request.remote_addr)

    # Mapear Personal a dict para la respuesta
    resp = {
        "user_id": personal.user_id,
        "rut": personal.rut,
        "nombre": personal.nombre,
        "email": personal.email,
        "tipo_usuario": personal.rol,
        "jornada": personal.jornada or "0",
    }

    return jsonify({
        "exito": True,
        "token": token,
        "usuario": resp,
    })




# Invalida la sesiÃ³n actual del token (best-effort multi-device).
@api.route("/logout", methods=["POST"])
@requiere_auth
def logout():
    rut = request.usuario_rut
    bd.actualizar_session_id(rut, None, "usuarios")
    bd.actualizar_session_id(rut, None, "personal")
    bd.registrar_auditoria("LOGOUT", rut, "sesiÃ³n cerrada", request.remote_addr)
    return jsonify({"exito": True, "mensaje": "SesiÃ³n cerrada"})




# Verifica la contraseÃ±a del usuario sin generar un nuevo token.
@api.route("/verificar-password", methods=["POST"])
@limiter.limit("10/minute")
def verificar_password():
    data = request.get_json()
    if not data or "rut" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT y contraseÃ±a son requeridos"}), 400

    usuario = bd.obtener_usuario(data["rut"])
    if not usuario:
        personal = bd.obtener_personal(data["rut"])
        if personal:
            if not _check_password(data["password"], personal.password_hash):
                return jsonify({"exito": False, "mensaje": "ContraseÃ±a incorrecta"}), 401
            return jsonify({"exito": True, "mensaje": "ContraseÃ±a correcta"})
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    if not usuario.password_hash:
        return jsonify({"exito": True, "mensaje": "ContraseÃ±a correcta"})

    if not _check_password(data["password"], usuario.password_hash):
        return jsonify({"exito": False, "mensaje": "ContraseÃ±a incorrecta"}), 401

    return jsonify({"exito": True, "mensaje": "ContraseÃ±a correcta"})


@api.route("/registro", methods=["POST"])
@limiter.limit("5/minute")
def registrar_pasajero():
    data = request.get_json()
    ok, res = _validar_alta_usuario(data)
    if not ok:
        return jsonify({"exito": False, "mensaje": res}), 400
    rut, email, telefono_norm = res["rut"], res["email"], res["telefono"]

    password_hash = _hash_password(data["password"])

    usuario = Usuario(
        rut=rut,
        nombre=data["nombre"].strip(),
        email=email,
        telefono=telefono_norm,
        sexo=data.get("sexo", ""),
        fecha_nacimiento=data.get("fecha_nacimiento", ""),
        password_hash=password_hash,
        tipo_usuario="pasajero",
    )

    if bd.crear_usuario(usuario):
        bd.crear_billetera(usuario.rut, 0.0)

        # Asignar user_id al nuevo usuario
        _asignar_user_id("usuarios", rut)

        # Generar token de verificacion de email
        ver_token = uuid.uuid4().hex
        # Formato "YYYY-MM-DD HH:MM:SS" (UTC) sin 'T': lo exige la comparaciÃ³n
        # de vencimiento (el isoformat con 'T' rompe el check)
        ver_expira = (datetime.now(timezone.utc) + timedelta(hours=VERIFICACION_EXPIRA_HORAS)).strftime("%Y-%m-%d %H:%M:%S")
        bd.setear_token_verificacion(rut, ver_token, ver_expira)

        # Enviar email de verificacion
        email_enviado = False
        if usuario.email:
            email_enviado = enviar_verificacion_email(usuario.email, usuario.nombre, ver_token)

        bd.registrar_auditoria("REGISTRO_PASAJERO", rut, f"nombre={data['nombre']}", request.remote_addr)

        mensaje = "Registro exitoso. Revisa tu correo para verificar tu cuenta."
        if not email_enviado:
            mensaje = "Registro exitoso. No se pudo enviar el email de verificaciÃ³n. Contacta al administrador."

        return jsonify({
            "exito": True,
            "mensaje": mensaje,
        }), 201
    return jsonify({"exito": False, "mensaje": "El RUT indicado ya dispone de una cuenta. Por favor inicie sesiÃ³n o use un RUT diferente."}), 409


# Solicitud de recuperación de contraseña: envía un código por correo.
# Respuesta genérica e idéntica exista o no el correo (sin enumeración de cuentas).
@api.route("/recuperar-password", methods=["POST"])
@limiter.limit("5/minute")
def solicitar_recuperacion_password():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"exito": False, "mensaje": "Debes ingresar tu correo electrónico."}), 400

    mensaje_generico = (
        "Si el correo está registrado, recibirás un mensaje con el código "
        "para restablecer tu contraseña."
    )

    fila = bd.obtener_rut_nombre_por_email(email)
    if fila:
        # Código corto de6 dígitos (cómodo para copiar del correo); criptográficamente seguro.
        reset_token = f"{secrets.randbelow(1000000):06d}"
        # Mismo formato UTC sin 'T' que usa la verificación de correo.
        reset_expira = (datetime.now(timezone.utc) + timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M:%S")
        bd.setear_token_recuperacion(fila["rut"], reset_token, reset_expira)
        enviar_recuperacion_password_email(email, fila["nombre"], reset_token)
        bd.registrar_auditoria(
            "PASSWORD_RESET_SOLICITADO", fila["rut"], "código de recuperación enviado",
            request.remote_addr,
        )

    return jsonify({"exito": True, "mensaje": mensaje_generico}), 200


# Restablece la contraseña con el código recibido por correo (un solo uso).
@api.route("/restablecer-password", methods=["POST"])
@limiter.limit("5/minute")
def restablecer_password():
    data = request.get_json() or {}
    token = (data.get("token") or "").strip()
    password = data.get("password") or ""

    if not token or not password:
        return jsonify({"exito": False, "mensaje": "El código y la contraseña son requeridos."}), 400
    if not _password_es_fuerte(password):
        return jsonify({"exito": False, "mensaje": _MSG_PASSWORD}), 400

    nuevo_hash = _hash_password(password)
    rut = bd.restablecer_password_con_token(token, nuevo_hash)
    if not rut:
        return jsonify({"exito": False, "mensaje": "El código no es válido o ha expirado."}), 400

    # Limpia bloqueos previos para que el usuario pueda entrar de inmediato.
    bd.clear_login_attempts(rut)
    bd.registrar_auditoria("PASSWORD_RESET", rut, "contraseña restablecida", request.remote_addr)
    return jsonify({"exito": True, "mensaje": "Tu contraseña fue actualizada. Ya puedes iniciar sesión."}), 200

