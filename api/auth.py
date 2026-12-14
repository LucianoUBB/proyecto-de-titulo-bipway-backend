import logging

import jwt
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import request, jsonify
from config import JWT_SECRET_KEY, JWT_EXPIRATION_HOURS

logger = logging.getLogger("bipway.auth")


def generar_token(
    user_id: int,
    rut: str,
    tabla: str = "usuarios",
    session_id: str | None = None,
    horas: int | None = None,
) -> str:
    payload = {
        "user_id": user_id,
        "rut": rut,
        "tabla": tabla,
        "session_id": session_id,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=horas or JWT_EXPIRATION_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm="HS256")


def requiere_auth(f):
    @wraps(f)
    def decorador(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            logger.info("[AUTH_401] codigo=token_requerido rut=- path=%s", request.path)
            return jsonify({"exito": False, "codigo": "token_requerido", "mensaje": "Token requerido"}), 401

        token = header.split(" ", 1)[1]
        try:
            datos = jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])
        except jwt.ExpiredSignatureError:
            logger.info("[AUTH_401] codigo=token_expirado rut=- path=%s", request.path)
            return jsonify({"exito": False, "codigo": "token_expirado", "mensaje": "Sesión expirada"}), 401
        except jwt.InvalidTokenError:
            logger.info("[AUTH_401] codigo=token_invalido rut=- path=%s", request.path)
            return jsonify({"exito": False, "codigo": "token_invalido", "mensaje": "Token inválido"}), 401

        # Sesión multi-device: el token debe traer session_id y coincidir con la BD.
        # Import tardío para evitar ciclos con base_datos.
        from datos.base_datos import bd
        token_session = datos.get("session_id")
        if not token_session:
            # Token antiguo (sin session_id) o inválido → forzar re-login
            logger.info("[AUTH_401] codigo=token_antiguo rut=%s path=%s", datos.get("rut"), request.path)
            return jsonify({
                "exito": False,
                "codigo": "token_antiguo",
                "mensaje": "Sesión expirada. Inicia sesión nuevamente.",
            }), 401
        tabla = datos.get("tabla", "usuarios")
        if tabla not in ("usuarios", "personal"):
            tabla = "usuarios"
        session_bd = bd.obtener_session_id(datos["rut"], tabla)
        if session_bd != token_session:
            logger.info("[AUTH_401] codigo=sesion_reemplazada rut=%s path=%s", datos.get("rut"), request.path)
            return jsonify({
                "exito": False,
                "codigo": "sesion_reemplazada",
                "mensaje": "La sesión fue cerrada en otro dispositivo",
            }), 401

        request.usuario_id = datos.get("user_id")
        request.usuario_rut = datos.get("rut")
        request.usuario_tabla = tabla
        return f(*args, **kwargs)
    return decorador
