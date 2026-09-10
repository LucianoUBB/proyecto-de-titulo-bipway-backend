import jwt
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import request, jsonify
from config import JWT_SECRET_KEY, JWT_EXPIRATION_HOURS


def generar_token(rut: str) -> str:
    payload = {
        "rut": rut,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS),
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm="HS256")


def verificar_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


def requiere_auth(f):
    @wraps(f)
    def decorador(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify({"exito": False, "mensaje": "Token requerido"}), 401

        token = header.split(" ", 1)[1]
        datos = verificar_token(token)
        if not datos:
            return jsonify({"exito": False, "mensaje": "Token inválido o expirado"}), 401

        request.usuario_rut = datos["rut"]
        return f(*args, **kwargs)
    return decorador
