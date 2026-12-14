from functools import wraps

from flask import Blueprint, request, jsonify
from datetime import datetime, timedelta, timezone
import bcrypt
import re
import time
import uuid

from datos.base_datos import bd
from servicios.fintoc_service import fintoc_service
from models import EstadoPago, Recarga, Usuario, Personal
from auth import generar_token, requiere_auth
from servicios.limiter_config import limiter
from config import (
    VERIFICACION_EXPIRA_HORAS,
    SALDO_MINIMO_RECARGA, SALDO_MAXIMO_RECARGA, ahora_cl,
    JWT_EXPIRATION_HOURS_CHOFER,
)
from servicios.email_service import enviar_verificacion_email, enviar_reactivacion_email
from patentes_vehiculares_chile import validar_patente, limpiar_patente
from servicios.patente_dv import dv_patente_ok, formato_instructivo

api = Blueprint("api", __name__)


# Guardia de admin: mismo JSON y 403 que el if original de cada endpoint.
def requiere_admin(func):
    @wraps(func)
    def _envuelto(*args, **kwargs):
        if not bd.es_admin(request.usuario_rut):
            return jsonify({"exito": False, "mensaje": "No autorizado"}), 403
        return func(*args, **kwargs)
    return _envuelto


# Guardia de chofer: mismo JSON y 403 que el if original de cada endpoint.
def requiere_chofer(func):
    @wraps(func)
    def _envuelto(*args, **kwargs):
        if not bd.es_chofer(request.usuario_rut):
            return jsonify({"exito": False, "mensaje": "No autorizado"}), 403
        return func(*args, **kwargs)
    return _envuelto


# Asigna el próximo user_id (MAX+1) a la tabla indicada y lo persiste.
def _asignar_user_id(tabla: str, rut: str, incluir_personal: bool = True) -> int:
    cursor = bd._conexion.cursor()
    cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
    maximo = cursor.fetchone()["max_id"] or 0
    if incluir_personal:
        cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
        maximo = max(maximo, cursor.fetchone()["max_id"] or 0)
    nuevo_id = maximo + 1
    cursor.execute(f"UPDATE {tabla} SET user_id = %s WHERE rut = %s", (nuevo_id, rut))
    bd._conexion.commit()
    return nuevo_id


# Valida formato RUT chileno: XX.XXX.XXX-X o XXXXXXXX-X
def _validar_rut(rut: str) -> bool:
    patron = r'^(\d{1,2}\.\d{3}\.\d{3}-[\dkK])|(\d{7,8}-[\dkK])$'
    return bool(re.match(patron, rut.strip()))


# Valida dígito verificador (módulo 11). Solo al CREAR usuarios, no en login.
def _dv_es_valido(rut: str) -> bool:
    limpio = rut.strip().replace(".", "").replace("-", "").upper()
    if len(limpio) < 2:
        return False
    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit():
        return False
    suma = 0
    multiplo = 2
    for digito in reversed(cuerpo):
        suma += int(digito) * multiplo
        multiplo += 1
        if multiplo > 7:
            multiplo = 2
    resto = suma % 11
    calculado = "0" if resto == 0 else "K" if resto == 1 else str(11 - resto)
    return dv == calculado


# Formato + dígito verificador.
def _validar_rut_completo(rut: str) -> bool:
    return _validar_rut(rut) and _dv_es_valido(rut)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def _validar_email(email: str) -> bool:
    return bool(_EMAIL_RE.match((email or "").strip()))


def _validar_nombre(nombre: str) -> bool:
    n = (nombre or "").strip()
    return 2 <= len(n) <= 50


# Opcional. Acepta 9XXXXXXXX o +569XXXXXXXX; devuelve (ok, normalizado).
def _validar_telefono(telefono: str):
    t = (telefono or "").replace(" ", "")
    if t == "":
        return True, ""
    if re.fullmatch(r"(\+56)?9\d{8}", t):
        return True, t if t.startswith("+56") else "+56" + t
    return False, None


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


_MSG_PASSWORD = (
    "La contraseña debe tener mínimo 6 caracteres, "
    "1 mayúscula, 1 minúscula, 1 número y 1 carácter especial"
)

_MSG_CREDENCIALES_INVALIDAS = "Credenciales inválidas"


# Política de contraseñas NUEVAS (crear o cambiar). Login no la exige.
def _password_es_fuerte(password: str) -> bool:
    if not password or len(password) < 6:
        return False
    if not re.search(r"[A-Z]", password):
        return False
    if not re.search(r"[a-z]", password):
        return False
    if not re.search(r"[0-9]", password):
        return False
    if not re.search(r"[^A-Za-z0-9]", password):
        return False
    return True


def _check_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


# Precondiciones comunes de login: body, formato RUT e IP bloqueada.
# Devuelve ((data, rut, ip), None) o (None, (respuesta, codigo)).
def _login_base():
    data = request.get_json()
    if not data or "rut" not in data or "password" not in data:
        return None, (jsonify({"exito": False, "mensaje": "RUT y password son requeridos"}), 400)
    rut = data["rut"].strip()
    if not _validar_rut(rut):
        return None, (jsonify({"exito": False, "mensaje": "Formato de RUT inválido"}), 400)
    client_ip = request.remote_addr
    if bd.check_brute_force(f"ip:{client_ip}"):
        return None, (jsonify({"exito": False, "mensaje": "Demasiados intentos desde esta IP"}), 429)
    return (data, rut, client_ip), None


# Tras identificar al usuario: bloqueo por intentos, password y limpieza.
def _login_verificar_password(obj, password: str, client_ip: str):
    if bd.check_brute_force(obj.rut):
        return jsonify({"exito": False, "mensaje": "Cuenta bloqueada temporalmente por múltiples intentos fallidos"}), 429
    if not obj.password_hash or not _check_password(password, obj.password_hash):
        bd.record_failed_attempt(obj.rut)
        bd.record_failed_attempt(f"ip:{client_ip}")
        return jsonify({"exito": False, "mensaje": _MSG_CREDENCIALES_INVALIDAS}), 401
    bd.clear_login_attempts(obj.rut)
    bd.clear_login_attempts(f"ip:{client_ip}")
    return None


# Validación de alta compartida (registro/chofer/personal). OK → (True, datos);
# error → (False, mensaje). con_sexo exige catálogo M/F/Otro (solo personal).
def _validar_alta_usuario(data, con_sexo: bool = False) -> tuple[bool, dict | str]:
    if not data or "rut" not in data or "nombre" not in data or "password" not in data:
        return False, "RUT, nombre y password son requeridos"
    if not _validar_rut_completo(data["rut"].strip()):
        return False, "RUT inválido. Verifica el dígito verificador"
    if not _validar_nombre(data["nombre"]):
        return False, "El nombre debe tener entre 2 y 50 caracteres"
    if not _validar_email(data.get("email", "").strip()):
        return False, "Debes ingresar un correo electrónico válido"
    if con_sexo and data.get("sexo", "") not in ("M", "F", "Otro"):
        return False, "Debes seleccionar el sexo (M, F u Otro)"
    telefono_ok, telefono_norm = _validar_telefono(data.get("telefono", ""))
    if not telefono_ok:
        return False, "Teléfono inválido. Ej: 912345678"
    if not _password_es_fuerte(data["password"]):
        return False, _MSG_PASSWORD
    return True, {
        "rut": data["rut"].strip(),
        "email": data.get("email", "").strip(),
        "telefono": telefono_norm,
        "sexo": data.get("sexo", ""),
    }






























































