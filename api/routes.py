from flask import Blueprint, request, jsonify
from datetime import datetime, timedelta, timezone
import bcrypt
import re
import time
import uuid

from base_datos import bd
from fintoc_service import fintoc_service
from models import EstadoPago, Recarga, Usuario, Personal, Billetera
from auth import generar_token, requiere_auth
from limiter_config import limiter
from config import (
    TARIFA_MINIMA, VERIFICACION_EXPIRA_HORAS,
    SALDO_MINIMO_RECARGA, SALDO_MAXIMO_RECARGA, ahora_cl,
    JWT_EXPIRATION_HOURS_CHOFER,
)
from email_service import enviar_verificacion_email, enviar_reactivacion_email
from patentes_vehiculares_chile import validar_patente, limpiar_patente
from patente_dv import dv_patente_ok, formato_instructivo

api = Blueprint("api", __name__)


def _validar_rut(rut: str) -> bool:
    """Valida formato RUT chileno: XX.XXX.XXX-X o XXXXXXXX-X"""
    patron = r'^(\d{1,2}\.\d{3}\.\d{3}-[\dkK])|(\d{7,8}-[\dkK])$'
    return bool(re.match(patron, rut.strip()))


def _dv_es_valido(rut: str) -> bool:
    """Valida dígito verificador (módulo 11). Solo al CREAR usuarios, no en login."""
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


def _validar_rut_completo(rut: str) -> bool:
    """Formato + dígito verificador."""
    return _validar_rut(rut) and _dv_es_valido(rut)


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def _validar_email(email: str) -> bool:
    return bool(_EMAIL_RE.match((email or "").strip()))


def _validar_nombre(nombre: str) -> bool:
    n = (nombre or "").strip()
    return 2 <= len(n) <= 50


def _validar_telefono(telefono: str):
    """Opcional. Acepta 9XXXXXXXX o +569XXXXXXXX; devuelve (ok, normalizado)."""
    t = (telefono or "").replace(" ", "")
    if t == "":
        return True, ""
    if re.fullmatch(r"(\+56)?9\d{8}", t):
        return True, t if t.startswith("+56") else "+56" + t
    return False, None

# Brute-force protection (persistente en SQLite via base_datos)
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300  # 5 minutos de bloqueo


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


_MSG_PASSWORD = (
    "La contraseña debe tener mínimo 6 caracteres, "
    "1 mayúscula, 1 minúscula, 1 número y 1 carácter especial"
)


def _password_es_fuerte(password: str) -> bool:
    """Política de contraseñas NUEVAS (crear o cambiar). Login no la exige."""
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


@api.route("/login/pasajero", methods=["POST"])
@limiter.limit("10/minute")
def login_pasajero():
    """Login exclusivo para la app Frontend (pasajeros). Solo busca en tabla usuarios."""
    data = request.get_json()
    if not data or "rut" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT y password son requeridos"}), 400

    rut = data["rut"].strip()
    if not _validar_rut(rut):
        return jsonify({"exito": False, "mensaje": "Formato de RUT inválido"}), 400

    MSG_CREDENCIALES_INVALIDAS = "Credenciales inválidas"

    client_ip = request.remote_addr
    if bd.check_brute_force(f"ip:{client_ip}"):
        return jsonify({"exito": False, "mensaje": "Demasiados intentos desde esta IP"}), 429

    usuario = bd.obtener_usuario(rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": MSG_CREDENCIALES_INVALIDAS}), 401

    if not usuario.activo:
        return jsonify({"exito": False, "mensaje": "Tu cuenta está suspendida. Revisa tu correo para reactivarla."}), 403

    if not usuario.verificado:
        return jsonify({"exito": False, "mensaje": "Correo no verificado. Revisa tu bandeja de entrada."}), 403

    if bd.check_brute_force(usuario.rut):
        return jsonify({"exito": False, "mensaje": "Cuenta bloqueada temporalmente por múltiples intentos fallidos"}), 429

    password = data.get("password", "")
    if not usuario.password_hash or not _check_password(password, usuario.password_hash):
        bd.record_failed_attempt(usuario.rut)
        bd.record_failed_attempt(f"ip:{client_ip}")
        return jsonify({"exito": False, "mensaje": MSG_CREDENCIALES_INVALIDAS}), 401

    bd.clear_login_attempts(usuario.rut)
    bd.clear_login_attempts(f"ip:{client_ip}")

    # Asegurar user_id
    if not usuario.user_id:
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
        max_id = cursor.fetchone()["max_id"] or 0
        nuevo_id = max_id + 1
        cursor.execute("UPDATE usuarios SET user_id = ? WHERE rut = ?", (nuevo_id, usuario.rut))
        bd._conexion.commit()
        usuario.user_id = nuevo_id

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


@api.route("/login/chofer", methods=["POST"])
@limiter.limit("10/minute")
def login_chofer():
    """Login exclusivo para la app Validador (choferes). Solo busca en tabla personal."""
    data = request.get_json()
    if not data or "rut" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT y password son requeridos"}), 400

    rut = data["rut"].strip()
    if not _validar_rut(rut):
        return jsonify({"exito": False, "mensaje": "Formato de RUT inválido"}), 400

    MSG_CREDENCIALES_INVALIDAS = "Credenciales inválidas"

    client_ip = request.remote_addr
    if bd.check_brute_force(f"ip:{client_ip}"):
        return jsonify({"exito": False, "mensaje": "Demasiados intentos desde esta IP"}), 429

    personal = bd.obtener_personal(rut)
    if not personal:
        return jsonify({"exito": False, "mensaje": MSG_CREDENCIALES_INVALIDAS}), 401

    if personal.activo != 1:
        return jsonify({"exito": False, "mensaje": "Cuenta desactivada. Contacta al administrador."}), 403

    if bd.check_brute_force(personal.rut):
        return jsonify({"exito": False, "mensaje": "Cuenta bloqueada temporalmente por múltiples intentos fallidos"}), 429

    password = data.get("password", "")
    if not personal.password_hash or not _check_password(password, personal.password_hash):
        bd.record_failed_attempt(personal.rut)
        bd.record_failed_attempt(f"ip:{client_ip}")
        return jsonify({"exito": False, "mensaje": MSG_CREDENCIALES_INVALIDAS}), 401

    bd.clear_login_attempts(personal.rut)
    bd.clear_login_attempts(f"ip:{client_ip}")

    # Asegurar user_id
    if not personal.user_id:
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
        max_id_usuarios = cursor.fetchone()["max_id"] or 0
        cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
        max_id_personal = cursor.fetchone()["max_id"] or 0
        nuevo_id = max(max_id_usuarios, max_id_personal) + 1
        cursor.execute("UPDATE personal SET user_id = ? WHERE rut = ?", (nuevo_id, personal.rut))
        bd._conexion.commit()
        personal.user_id = nuevo_id

    session_id = str(uuid.uuid4())
    bd.actualizar_session_id(personal.rut, session_id, "personal")
    # Sesión de jornada laboral del chofer/admin del validador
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


@api.route("/logout", methods=["POST"])
@requiere_auth
def logout():
    """Invalida la sesión actual del token (best-effort multi-device)."""
    rut = request.usuario_rut
    bd.actualizar_session_id(rut, None, "usuarios")
    bd.actualizar_session_id(rut, None, "personal")
    bd.registrar_auditoria("LOGOUT", rut, "sesión cerrada", request.remote_addr)
    return jsonify({"exito": True, "mensaje": "Sesión cerrada"})


@api.route("/verificar-password", methods=["POST"])
@limiter.limit("10/minute")
def verificar_password():
    """Verifica la contraseña del usuario sin generar un nuevo token."""
    data = request.get_json()
    if not data or "rut" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT y contraseña son requeridos"}), 400

    usuario = bd.obtener_usuario(data["rut"])
    if not usuario:
        personal = bd.obtener_personal(data["rut"])
        if personal:
            if not _check_password(data["password"], personal.password_hash):
                return jsonify({"exito": False, "mensaje": "Contraseña incorrecta"}), 401
            return jsonify({"exito": True, "mensaje": "Contraseña correcta"})
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    if not usuario.password_hash:
        return jsonify({"exito": True, "mensaje": "Contraseña correcta"})

    if not _check_password(data["password"], usuario.password_hash):
        return jsonify({"exito": False, "mensaje": "Contraseña incorrecta"}), 401

    return jsonify({"exito": True, "mensaje": "Contraseña correcta"})


@api.route("/registro", methods=["POST"])
@limiter.limit("5/minute")
def registrar_pasajero():
    data = request.get_json()
    if not data or "rut" not in data or "nombre" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT, nombre y password son requeridos"}), 400

    rut = data["rut"].strip()
    if not _validar_rut_completo(rut):
        return jsonify({"exito": False, "mensaje": "RUT inválido. Verifica el dígito verificador"}), 400

    if not _validar_nombre(data["nombre"]):
        return jsonify({"exito": False, "mensaje": "El nombre debe tener entre 2 y 50 caracteres"}), 400

    email = data.get("email", "").strip()
    if not _validar_email(email):
        return jsonify({"exito": False, "mensaje": "Debes ingresar un correo electrónico válido"}), 400

    telefono_ok, telefono_norm = _validar_telefono(data.get("telefono", ""))
    if not telefono_ok:
        return jsonify({"exito": False, "mensaje": "Teléfono inválido. Ej: 912345678"}), 400

    password = data["password"]
    if not _password_es_fuerte(password):
        return jsonify({"exito": False, "mensaje": _MSG_PASSWORD}), 400

    password_hash = _hash_password(password)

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
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
        max_id_usuarios = cursor.fetchone()["max_id"] or 0
        cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
        max_id_personal = cursor.fetchone()["max_id"] or 0
        nuevo_id = max(max_id_usuarios, max_id_personal) + 1
        cursor.execute("UPDATE usuarios SET user_id = ? WHERE rut = ?", (nuevo_id, rut))
        bd._conexion.commit()

        # Generar token de verificacion de email
        ver_token = uuid.uuid4().hex
        # Formato "YYYY-MM-DD HH:MM:SS" (UTC) para que la comparación con
        # datetime('now') de SQLite sea correcta (isoformat con 'T' rompe el check)
        ver_expira = (datetime.now(timezone.utc) + timedelta(hours=VERIFICACION_EXPIRA_HORAS)).strftime("%Y-%m-%d %H:%M:%S")
        bd.setear_token_verificacion(rut, ver_token, ver_expira)

        # Enviar email de verificacion
        email_enviado = False
        if usuario.email:
            email_enviado = enviar_verificacion_email(usuario.email, usuario.nombre, ver_token)

        bd.registrar_auditoria("REGISTRO_PASAJERO", rut, f"nombre={data['nombre']}", request.remote_addr)

        mensaje = "Registro exitoso. Revisa tu correo para verificar tu cuenta."
        if not email_enviado:
            mensaje = "Registro exitoso. No se pudo enviar el email de verificación. Contacta al administrador."

        return jsonify({
            "exito": True,
            "mensaje": mensaje,
        }), 201
    return jsonify({"exito": False, "mensaje": "El RUT indicado ya dispone de una cuenta. Por favor inicie sesión o use un RUT diferente."}), 409


@api.route("/admin/chofer", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def crear_chofer():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores pueden crear choferes"}), 403

    data = request.get_json()
    if not data or "rut" not in data or "nombre" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT, nombre y password son requeridos"}), 400

    rut = data["rut"].strip()
    if not _validar_rut_completo(rut):
        return jsonify({"exito": False, "mensaje": "RUT inválido. Verifica el dígito verificador"}), 400

    if not _validar_nombre(data["nombre"]):
        return jsonify({"exito": False, "mensaje": "El nombre debe tener entre 2 y 50 caracteres"}), 400

    email = data.get("email", "").strip()
    if not _validar_email(email):
        return jsonify({"exito": False, "mensaje": "Debes ingresar un correo electrónico válido"}), 400

    telefono_ok, telefono_norm = _validar_telefono(data.get("telefono", ""))
    if not telefono_ok:
        return jsonify({"exito": False, "mensaje": "Teléfono inválido. Ej: 912345678"}), 400

    password = data["password"]
    if not _password_es_fuerte(password):
        return jsonify({"exito": False, "mensaje": _MSG_PASSWORD}), 400

    password_hash = _hash_password(password)

    personal = Personal(
        rut=rut,
        nombre=data["nombre"].strip(),
        email=email,
        telefono=telefono_norm,
        sexo=data.get("sexo", ""),
        password_hash=password_hash,
        rol="chofer",
    )

    if bd.crear_personal(personal):
        # Asignar user_id al nuevo personal
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
        max_id_usuarios = cursor.fetchone()["max_id"] or 0
        cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
        max_id_personal = cursor.fetchone()["max_id"] or 0
        nuevo_id = max(max_id_usuarios, max_id_personal) + 1
        cursor.execute("UPDATE personal SET user_id = ? WHERE rut = ?", (nuevo_id, data["rut"]))
        bd._conexion.commit()

        bd.registrar_auditoria("CREAR_CHOFER", request.usuario_rut, f"chofer_rut={personal.rut}", request.remote_addr)
        resp = personal.to_dict()
        resp["user_id"] = nuevo_id
        return jsonify({
            "exito": True,
            "personal": resp,
            "mensaje": "Chofer creado exitosamente",
        }), 201
    return jsonify({"exito": False, "mensaje": "Personal ya existe"}), 409


@api.route("/admin/choferes", methods=["GET"])
@requiere_auth
def listar_choferes():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    choferes = bd.listar_choferes()
    return jsonify({"exito": True, "choferes": choferes})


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


@api.route("/usuario/perfil", methods=["PUT"])
@requiere_auth
@limiter.limit("10/minute")
def actualizar_perfil():
    """Actualiza el nombre del pasajero autenticado (pantalla 'Mis Datos')."""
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


@api.route("/verificar-deuda/<int:user_id>", methods=["GET"])
def verificar_deuda_usuario(user_id):
    """Verifica si un pasajero tiene deuda pendiente. Endpoint público (sin auth)
    para que el validador pueda consultar offline-online."""
    rut = bd.obtener_rut_por_id(user_id)
    if not rut:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404
    resultado = bd.verificar_deuda(rut)
    return jsonify({"exito": True, **resultado})


@api.route("/recarga/iniciar", methods=["POST"])
@requiere_auth
@limiter.limit("3/minute")
def iniciar_recarga():
    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    monto = data.get("monto")

    if not monto:
        return jsonify({"exito": False, "mensaje": "monto es requerido"}), 400

    usuario = bd.obtener_usuario(request.usuario_rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    resultado = fintoc_service.crear_link_pago(monto, request.usuario_rut)

    if resultado["exito"]:
        # La fila de recarga la inserta crear_link_pago (o el stand-in); aquí
        # solo se audita para no duplicar el historial.
        bd.registrar_auditoria("RECARGA_INICIAR", request.usuario_rut,
                               f"monto={monto}", request.remote_addr)
        return jsonify(resultado), 201
    return jsonify(resultado), 400


@api.route("/recarga/verificar/<payment_id>", methods=["GET"])
@requiere_auth
def verificar_recarga(payment_id: str):
    recarga = bd.obtener_recarga_por_fintoc_id(payment_id)
    if not recarga:
        return jsonify({"exito": False, "mensaje": "Pago no encontrado"}), 404

    billetera = bd.obtener_billetera_por_id(recarga.id_billetera)
    if not billetera or billetera.rut_usuario != request.usuario_rut:
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    if recarga.estado in (EstadoPago.PENDIENTE, EstadoPago.PROCESANDO):
        fintoc_service.sincronizar_pago(payment_id)
        # Releer el estado real desde la BD (el handler decide la transición)
        recarga = bd.obtener_recarga_por_fintoc_id(payment_id) or recarga

    return jsonify({
        "exito": True,
        "estado": recarga.estado.value,
        "monto": recarga.monto,
        "fecha_confirmacion": recarga.fecha_confirmacion,
    })


@api.route("/recarga/retorno", methods=["GET"])
def recarga_retorno():
    """Página de retorno de Fintoc (success_url / cancel_url de la session)."""
    ok = request.args.get("resultado") == "ok"
    titulo = "Pago procesado" if ok else "Pago cancelado"
    color = "#0a7d3c" if ok else "#b3261e"
    if ok:
        mensaje = "Tu pago está siendo confirmado."
        extra = """
    <p>Volviendo a la app BipWay en <strong id="s">5</strong>…</p>
    <a id="btn" href="bipway://recarga-exitosa" style="display:inline-block;margin-top:16px;background:#0a7d3c;color:#fff;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:bold;">Volver ahora</a>
    <script>
      let s = 5;
      const el = document.getElementById('s');
      const t = setInterval(() => { s--; if (s <= 0) { clearInterval(t); window.location.href = 'bipway://recarga-exitosa'; } else { el.textContent = s; } }, 1000);
      document.getElementById('btn').onclick = (e) => { e.preventDefault(); clearInterval(t); window.location.href = 'bipway://recarga-exitosa'; };
    </script>"""
    else:
        mensaje = "No se completó el pago. Vuelve a la app BipWay."
        extra = """
    <a href="javascript:history.back()" style="display:inline-block;margin-top:16px;background:#b3261e;color:#fff;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:bold;">Volver</a>"""
    return (
        f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo} — BipWay</title>
<style>
  body {{ font-family: system-ui, sans-serif; display: flex; justify-content: center;
         align-items: center; min-height: 100vh; margin: 0; background: #f5f5f5; }}
  .card {{ background: #fff; border-radius: 12px; padding: 32px; max-width: 360px;
           text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,.12); }}
  h1 {{ color: {color}; font-size: 1.3rem; margin: 0 0 12px; }}
  p {{ color: #444; font-size: .95rem; line-height: 1.5; margin: 0 0 10px; }}
</style>
</head>
<body>
  <div class="card">
    <h1>{titulo}</h1>
    <p>{mensaje}</p>
    {extra}
  </div>
</body>
</html>""",
        200,
        {"Content-Type": "text/html; charset=utf-8"},
    )


@api.route("/webhook/fintoc", methods=["POST"])
def webhook_fintoc():
    # El raw body se toma ANTES de parsear: la firma de Fintoc cubre los
    # bytes tal cual llegan (re-serializar el JSON cambia los bytes y rompe
    # la verificación).
    raw = request.get_data()
    payload = request.get_json(silent=True)
    signature = request.headers.get("Fintoc-Signature", "")

    if not payload:
        return jsonify({"exito": False, "mensaje": "Payload vacío"}), 400

    if not fintoc_service.verificar_firma(raw, signature):
        return jsonify({"exito": False, "mensaje": "Firma inválida"}), 401

    resultado = fintoc_service.procesar_webhook(payload, signature)

    bd.registrar_auditoria("WEBHOOK_FINTOC", None,
                           f"tipo={payload.get('type', 'unknown')}", request.remote_addr)

    return jsonify(resultado)


@api.route("/recarga/historial", methods=["GET"])
@requiere_auth
def historial_recargas():
    recargas = bd.historial_recargas(request.usuario_rut)
    return jsonify({"exito": True, "recargas": recargas})


@api.route("/admin/usuario/<rut>/activar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def activar_usuario(rut):
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    cursor = bd._conexion.cursor()
    cursor.execute("UPDATE usuarios SET activo = 1 WHERE rut = ?", (rut,))
    bd._conexion.commit()
    return jsonify({"exito": True, "mensaje": "Usuario activado"})


@api.route("/admin/usuario/<rut>/desactivar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def desactivar_usuario(rut):
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    cursor = bd._conexion.cursor()
    cursor.execute("UPDATE usuarios SET activo = 0 WHERE rut = ?", (rut,))
    bd._conexion.commit()
    return jsonify({"exito": True, "mensaje": "Usuario desactivado"})


# =====================================================
# FINCOT STAND-IN: Recargas pendientes
# =====================================================

@api.route("/recarga/pendientes", methods=["GET"])
@requiere_auth
def obtener_recargas_pendientes():
    from fintoc_service import fintoc_service
    pendientes = fintoc_service.obtener_recargas_pendientes(request.usuario_rut)
    return jsonify({"exito": True, "pendientes": pendientes})


@api.route("/recarga/cancelar/<int:recarga_id>", methods=["POST"])
@requiere_auth
def cancelar_recarga_pendiente(recarga_id):
    from fintoc_service import fintoc_service
    if fintoc_service.cancelar_recarga_pendiente(recarga_id, request.usuario_rut):
        return jsonify({"exito": True, "mensaje": "Recarga cancelada"})
    return jsonify({"exito": False, "mensaje": "No se pudo cancelar la recarga"}), 400


@api.route("/admin/recargas/reintentar", methods=["POST"])
@requiere_auth
def reintentar_recargas_pendientes():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    from fintoc_service import fintoc_service
    resultado = fintoc_service.reintentar_recargas_pendientes()

    bd.registrar_auditoria("STANDIN_RETRY_MANUAL", request.usuario_rut,
                           f"resultado={resultado}", request.remote_addr)

    return jsonify({
        "exito": True,
        "mensaje": f"{resultado['procesadas']} recargas reintentadas",
        "resultado": resultado,
    })


@api.route("/rutas", methods=["GET"])
@requiere_auth
def listar_rutas():
    rutas = bd.listar_rutas()
    return jsonify({
        "exito": True,
        "rutas": rutas,
    })


@api.route("/nfc/read", methods=["POST"])
@requiere_auth
@limiter.limit("30/minute")
def nfc_read():
    """Endpoint para procesar lectura NFC del ACR1552U.
    Recibe el user_id o RUT del pasajero y auto-detecta subida/bajada.
    """
    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    # Soportar user_id_pasajero o rut_pasajero
    user_id_pasajero = data.get("user_id_pasajero")
    if user_id_pasajero is not None:
        rut_pasajero = bd.obtener_rut_por_id(user_id_pasajero)
        if not rut_pasajero:
            return jsonify({"exito": False, "mensaje": "Pasajero no encontrado"}), 404
    elif "rut_pasajero" in data:
        rut_pasajero = data["rut_pasajero"]
    else:
        return jsonify({"exito": False, "mensaje": "user_id_pasajero o rut_pasajero es requerido"}), 400

    bus_id = data.get("bus_id", 1)
    ruta_id = data.get("ruta_id", 1)
    direccion = data.get("direccion", "IDA")
    latitud = data.get("latitud", -36.6067)
    longitud = data.get("longitud", -72.1034)

    # Verificar que el pasajero existe
    usuario = bd.obtener_usuario(rut_pasajero)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Pasajero no encontrado"}), 404

    # Auto-detectar: verificar si tiene viaje activo
    viaje_activo = bd.obtener_viaje_activo(rut_pasajero)

    if viaje_activo:
        # BAJADA
        from viajes_routes import registrar_bajada
        from flask import request as flask_request

        # Validar dirección y progresión de nodos (doble barrera anti-fraude)
        nodo_nfc = data.get("nodo")
        if nodo_nfc is not None:
            permitido, msg, _ = bd.validar_direccion_y_nodo(rut_pasajero, direccion, nodo_nfc)
            if not permitido:
                return jsonify({"exito": False, "mensaje": msg}), 400

        # Validar que el viaje activo sea del mismo bus (protección contra fraude)
        bus_id_nfc = data.get("bus_id")
        if bus_id_nfc:
            bus_id_viaje = bd.extraer_bus_id_del_token(viaje_activo.get("token_qr", ""))
            if bus_id_viaje and int(bus_id_nfc) != bus_id_viaje:
                return jsonify({
                    "exito": False,
                    "mensaje": f"Tu viaje activo es en el bus {bus_id_viaje}, no en este bus"
                }), 409

        # Simular request para bajada
        viaje = viaje_activo
        if viaje["estado"] != "en_curso":
            return jsonify({"exito": False, "mensaje": "Viaje ya finalizado"}), 409

        nodos_recorridos = viaje.get("nodos_recorridos", 1)
        if nodos_recorridos < 1:
            nodos_recorridos = 1

        # Calcular tarifa real con nodo real (no hardcodear nodo 1) y cobrar solo diferencia
        from viajes_routes import calcular_tarifa_diferenciada, calcular_diferencia_bajada
        nodo_nfc_bajada = data.get("nodo")
        if nodo_nfc_bajada is not None:
            tramo_bajada_nfc = int(nodo_nfc_bajada)
        else:
            tramo_bajada_nfc = bd.buscar_tramo_cercano(latitud, longitud, viaje.get("id_ruta")) or 1

        tarifa_real = calcular_tarifa_diferenciada(
            viaje.get("tramo_subida", 1),
            tramo_bajada_nfc,
            viaje.get("id_ruta")
        )
        monto_ya = viaje.get("monto_cobrado_subida") or 0.0
        tarifa_final = calcular_diferencia_bajada(tarifa_real, monto_ya)

        saldo_anterior = bd.obtener_saldo(rut_pasajero)

        if bd.verificar_transaccion_duplicada(rut_pasajero, viaje["id"]):
            return jsonify({"exito": False, "mensaje": "Viaje ya cobrado"}), 409

        if tarifa_final > 0:
            nuevo_saldo = saldo_anterior - tarifa_final
            es_deuda = nuevo_saldo < 0

            bd.actualizar_saldo(rut_pasajero, nuevo_saldo)
            bd.finalizar_viaje(viaje_id=viaje["id"], tramo_bajada=tramo_bajada_nfc)

            from models import Transaccion
            from datetime import datetime
            tarifa_id = bd.crear_tarifa(id_viaje=viaje["id"], tramos_recorridos=nodos_recorridos, costo_tramo=tarifa_final)
            transaccion = Transaccion(
                id_tarifa=tarifa_id, rut_usuario=rut_pasajero, monto=tarifa_final,
                saldo_pendiente=nuevo_saldo,
                tipo="deuda_viaje" if es_deuda else "pago_viaje",
                datos=f"tarifa_real={tarifa_real} monto_ya_cobrado={monto_ya}",
                timestamp_dispositivo=ahora_cl().isoformat(),
                fecha_pago=ahora_cl().isoformat() if not es_deuda else None,
                fecha_deuda=ahora_cl().isoformat() if es_deuda else None,
            )
            bd.crear_transaccion(transaccion)

            bd.evaluar_suspension_deuda(rut_pasajero)
        else:
            nuevo_saldo = saldo_anterior
            bd.finalizar_viaje(viaje_id=viaje["id"], tramo_bajada=tramo_bajada_nfc)

        bd.actualizar_estadisticas(rut_pasajero, nodos_recorridos)

        bd.registrar_auditoria("NFC_BAJADA", rut_pasajero, f"tarifa_real={tarifa_real} cobro_extra={tarifa_final} viaje={viaje['id']}", request.remote_addr)

        return jsonify({
            "exito": True,
            "accion": "bajada",
            "mensaje": f"Bajada registrada. Cobro extra: ${tarifa_final:.0f}",
            "tarifa": tarifa_final,
            "tarifa_real": tarifa_real,
            "monto_ya_cobrado": monto_ya,
            "cobro_extra": tarifa_final,
            "saldo_anterior": saldo_anterior,
            "saldo_nuevo": nuevo_saldo,
            "nodos_recorridos": nodos_recorridos,
        })
    else:
        # SUBIDA NFC: debitar TARIFA_MINIMA y persistir en el viaje
        tramo = bd.buscar_tramo_anterior(latitud, longitud, ruta_id, direccion) if ruta_id else 1
        edad = 0
        sexo = ''
        if usuario:
            from viajes_routes import calcular_edad
            edad = calcular_edad(usuario.fecha_nacimiento)
            sexo = usuario.sexo

        saldo_previo = bd.obtener_saldo(rut_pasajero)
        monto_subida = float(TARIFA_MINIMA)
        bd.actualizar_saldo(rut_pasajero, saldo_previo - monto_subida)

        from datetime import datetime, timezone
        token_qr = f"B{bus_id}|{ruta_id}|{'I' if direccion == 'IDA' else 'V'}|T{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"
        viaje_id = bd.insertar_viaje(
            rut_usuario=rut_pasajero, id_ruta=ruta_id, token_qr=token_qr,
            tramo_subida=tramo, edad_usuario=edad, sexo_usuario=sexo,
            bus_id=bus_id, monto_cobrado_subida=monto_subida,
        )

        bd.registrar_auditoria("NFC_SUBIDA", rut_pasajero, f"bus={bus_id} tramo={tramo} viaje={viaje_id} cobro_inicial={monto_subida}", request.remote_addr)

        return jsonify({
            "exito": True,
            "accion": "subida",
            "mensaje": f"Subida registrada. Cobro inicial ${monto_subida:.0f}",
            "viaje_id": viaje_id,
            "tramo_subida": tramo,
            "monto_cobrado_subida": monto_subida,
            "saldo_anterior": saldo_previo,
            "saldo_nuevo": saldo_previo - monto_subida,
        })


@api.route("/recarga/test", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def recarga_test():
    """Endpoint de test para acreditar saldo sin Fintoc.
    Solo para desarrollo y pruebas locales.
    Cualquier usuario autenticado puede usarlo.
    """
    data = request.get_json()
    if not data or "monto" not in data:
        return jsonify({"exito": False, "mensaje": "monto es requerido"}), 400

    try:
        monto = float(data["monto"])
    except (ValueError, TypeError):
        return jsonify({"exito": False, "mensaje": "monto debe ser un número"}), 400
    if monto < SALDO_MINIMO_RECARGA:
        return jsonify({"exito": False, "mensaje": "Monto mínimo: $1.000"}), 400
    if monto > SALDO_MAXIMO_RECARGA:
        maximo_txt = f"{int(SALDO_MAXIMO_RECARGA):,}".replace(",", ".")
        return jsonify({"exito": False, "mensaje": f"Monto máximo: ${maximo_txt}"}), 400

    usuario_rut = request.usuario_rut

    billetera = bd.obtener_billetera(usuario_rut)
    if not billetera:
        bd.crear_billetera(usuario_rut, 0.0)
        billetera = bd.obtener_billetera(usuario_rut)

    saldo_anterior = bd.obtener_saldo(usuario_rut)
    bd.incrementar_saldo(usuario_rut, monto)
    saldo_nuevo = bd.obtener_saldo(usuario_rut)

    # Evaluar si la recarga reactiva la cuenta por deuda
    bd.evaluar_suspension_deuda(usuario_rut)

    recarga = Recarga(
        id_billetera=billetera.id,
        monto=monto,
        fintoc_payment_id=f"TEST_{datetime.now().strftime('%Y%m%d%H%M%S')}_{usuario_rut}",
        link_pago="",
        estado=EstadoPago.APROBADO,
        timestamp=ahora_cl().isoformat(),
        fecha_confirmacion=ahora_cl().isoformat(),
    )
    bd.insertar_recarga(recarga)

    bd.registrar_auditoria(
        accion="RECARGA_TEST",
        usuario_rut=usuario_rut,
        detalle=f"Monto: ${monto}. Saldo: ${saldo_anterior} → ${saldo_nuevo}",
    )

    return jsonify({
        "exito": True,
        "mensaje": f"Recarga de test exitosa: +${monto}",
        "saldo_anterior": saldo_anterior,
        "saldo_nuevo": saldo_nuevo,
        "monto": monto,
    })


# ============================================================
# Scan notification: notifica al pasajero que su QR/NFC fue leido
# ============================================================

# Almacén temporal en memoria (no necesita DB, se limpia automáticamente)
_scan_events: dict = {}  # {rut: timestamp}


@api.route("/scan-notify", methods=["POST"])
@requiere_auth
def scan_notify():
    """El validador llama esto después de un escaneo exitoso para notificar al pasajero."""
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


@api.route("/scan-check/<rut>", methods=["GET"])
def scan_check(rut):
    """El frontend llama esto para verificar si alguien escaneó su QR/NFC."""
    timestamp = _scan_events.get(rut)
    if timestamp and (time.time() - timestamp) < 10:
        # Evento reciente (< 10 segundos)
        del _scan_events[rut]  # Consumir el evento
        return jsonify({"exito": True, "escaneado": True})
    return jsonify({"exito": True, "escaneado": False})


# =====================================================
# ADMIN - GESTION DE PERSONAL
# =====================================================

@api.route("/admin/personal", methods=["GET"])
@requiere_auth
def admin_listar_personal():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    lista = bd.listar_personal_con_jornada()
    return jsonify({"exito": True, "personal": lista})


@api.route("/admin/personal", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def admin_crear_personal():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    data = request.get_json()
    if not data or "rut" not in data or "nombre" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT, nombre y password son requeridos"}), 400

    rut = data["rut"].strip()
    if not _validar_rut_completo(rut):
        return jsonify({"exito": False, "mensaje": "RUT inválido. Verifica el dígito verificador"}), 400

    if not _validar_nombre(data["nombre"]):
        return jsonify({"exito": False, "mensaje": "El nombre debe tener entre 2 y 50 caracteres"}), 400

    email = data.get("email", "").strip()
    if not _validar_email(email):
        return jsonify({"exito": False, "mensaje": "Debes ingresar un correo electrónico válido"}), 400

    sexo = data.get("sexo", "")
    if sexo not in ("M", "F", "Otro"):
        return jsonify({"exito": False, "mensaje": "Debes seleccionar el sexo (M, F u Otro)"}), 400

    telefono_ok, telefono_norm = _validar_telefono(data.get("telefono", ""))
    if not telefono_ok:
        return jsonify({"exito": False, "mensaje": "Teléfono inválido. Ej: 912345678"}), 400

    password = data["password"]
    if not _password_es_fuerte(password):
        return jsonify({"exito": False, "mensaje": _MSG_PASSWORD}), 400

    rol = data.get("rol", "chofer")
    if rol not in ("chofer", "admin"):
        return jsonify({"exito": False, "mensaje": "Rol inválido"}), 400

    password_hash = _hash_password(password)

    personal = Personal(
        rut=rut,
        nombre=data["nombre"].strip(),
        email=email,
        telefono=telefono_norm,
        sexo=sexo,
        password_hash=password_hash,
        jornada="0",
        rol=rol,
    )

    if bd.crear_personal(personal):
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
        max_id_usuarios = cursor.fetchone()["max_id"] or 0
        cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
        max_id_personal = cursor.fetchone()["max_id"] or 0
        nuevo_id = max(max_id_usuarios, max_id_personal) + 1
        cursor.execute("UPDATE personal SET user_id = ? WHERE rut = ?", (nuevo_id, data["rut"]))
        bd._conexion.commit()

        bd.registrar_auditoria("CREAR_PERSONAL", request.usuario_rut, f"personal_rut={personal.rut}, rol={rol}", request.remote_addr)
        resp = personal.to_dict()
        resp["user_id"] = nuevo_id
        return jsonify({
            "exito": True,
            "personal": resp,
            "mensaje": "Usuario creado exitosamente",
        }), 201
    return jsonify({"exito": False, "mensaje": "Usuario ya existe"}), 409


@api.route("/admin/personal/<rut>", methods=["PUT"])
@requiere_auth
@limiter.limit("10/minute")
def admin_actualizar_personal(rut):
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    existente = bd.obtener_personal(rut)
    if not existente:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    rol = data.get("rol", existente.rol)
    if rol not in ("chofer", "admin"):
        return jsonify({"exito": False, "mensaje": "Rol inválido"}), 400

    # Valida solo las keys con valor no vacío (no rompe datos viejos)
    nombre = data.get("nombre")
    if nombre and not _validar_nombre(nombre):
        return jsonify({"exito": False, "mensaje": "El nombre debe tener entre 2 y 50 caracteres"}), 400
    email = data.get("email")
    if email and not _validar_email(email):
        return jsonify({"exito": False, "mensaje": "Correo electrónico inválido"}), 400
    sexo = data.get("sexo")
    if sexo and sexo not in ("M", "F", "Otro"):
        return jsonify({"exito": False, "mensaje": "Sexo inválido (M, F u Otro)"}), 400
    telefono = data.get("telefono")
    telefono_norm = telefono
    if telefono:
        telefono_ok, telefono_norm = _validar_telefono(telefono)
        if not telefono_ok:
            return jsonify({"exito": False, "mensaje": "Teléfono inválido. Ej: 912345678"}), 400

    bd.actualizar_personal(rut, {
        "nombre": nombre,
        "email": email,
        "telefono": telefono_norm,
        "sexo": sexo,
        "rol": rol,
    })

    password = data.get("password", "").strip()
    if password:
        if not _password_es_fuerte(password):
            return jsonify({"exito": False, "mensaje": _MSG_PASSWORD}), 400
        bd.actualizar_password_personal(rut, _hash_password(password))

    bd.registrar_auditoria("ACTUALIZAR_PERSONAL", request.usuario_rut, f"personal_rut={rut}", request.remote_addr)
    actualizado = bd.obtener_personal(rut)
    return jsonify({
        "exito": True,
        "personal": actualizado.to_dict(),
        "mensaje": "Usuario actualizado exitosamente",
    })


@api.route("/admin/personal/<rut>", methods=["DELETE"])
@requiere_auth
def admin_eliminar_personal(rut):
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    if request.usuario_rut == rut:
        return jsonify({"exito": False, "mensaje": "No puedes eliminarte a ti mismo"}), 400

    existente = bd.obtener_personal(rut)
    if not existente:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    bd.eliminar_personal(rut)
    bd.registrar_auditoria("ELIMINAR_PERSONAL", request.usuario_rut, f"personal_rut={rut}", request.remote_addr)
    return jsonify({"exito": True, "mensaje": "Usuario eliminado exitosamente"})


def _cambiar_activo_personal(rut: str, activo: int, accion: str) -> tuple:
    """Shared de activar/desactivar personal (soft-delete). Solo admin."""
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    if activo == 0 and request.usuario_rut == rut:
        return jsonify({"exito": False, "mensaje": "No puedes desactivarte a ti mismo"}), 400

    if not bd.obtener_personal(rut):
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    bd.setear_activo_personal(rut, activo)
    bd.registrar_auditoria(
        f"PERSONAL_{accion}", request.usuario_rut, f"personal_rut={rut}", request.remote_addr
    )
    mensaje = "Personal habilitado" if activo == 1 else "Personal deshabilitado (datos conservados)"
    return jsonify({"exito": True, "mensaje": mensaje})


@api.route("/admin/personal/<rut>/activar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def activar_personal(rut):
    return _cambiar_activo_personal(rut, 1, "ACTIVAR")


@api.route("/admin/personal/<rut>/desactivar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def desactivar_personal(rut):
    return _cambiar_activo_personal(rut, 0, "DESACTIVAR")


# =====================================================
# ADMIN - BUSES / PATENTES
# =====================================================

def _validar_patente_bus(patente: str):
    """Valida patente de bus: formato (libreria) o instructivo, y DV calculable. Retorna (ok, patente_limpia)."""
    p = limpiar_patente(patente or "")
    if not p:
        return False, ""
    # INSTRUCTIVO MANDA (decision 2026-10-20): la libreria complementa —
    # rechaza JB4521/BCDF01 que el instructivo valida; acepta XI1234 que el instructivo rechaza.
    if not (validar_patente(p) or formato_instructivo(p)):
        return False, ""
    if not dv_patente_ok(p):  # corta pares de letras fuera del instructivo (p.ej. XI1234)
        return False, ""
    return True, p


@api.route("/admin/buses", methods=["GET"])
@requiere_auth
def admin_listar_buses():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403
    return jsonify({"exito": True, "buses": bd.listar_buses_todos()}), 200


@api.route("/admin/buses", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def admin_crear_bus():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    data = request.get_json()
    if not data or not isinstance(data.get("patente"), str):
        return jsonify({"exito": False, "mensaje": "Patente requerida"}), 400

    ok, patente = _validar_patente_bus(data["patente"])
    if not ok:
        return jsonify({"exito": False, "mensaje": "Patente inválida"}), 400

    pasajeros = data.get("pasajeros", 40)
    if isinstance(pasajeros, bool) or not isinstance(pasajeros, int) or not (1 <= pasajeros <= 200):
        return jsonify({"exito": False, "mensaje": "Capacidad debe ser un entero entre 1 y 200"}), 400

    if bd.buscar_bus_por_patente(patente):
        return jsonify({"exito": False, "mensaje": "Ya existe un bus con esa patente"}), 409

    bus_id = bd.crear_bus_auto(patente, pasajeros)
    bd.registrar_auditoria(
        "CREAR_BUS", request.usuario_rut, f"bus_id={bus_id}, patente={patente}", request.remote_addr
    )
    return jsonify({
        "exito": True,
        "bus": bd.obtener_bus(bus_id),
        "mensaje": "Patente registrada exitosamente",
    }), 201


@api.route("/admin/buses/<int:bus_id>", methods=["PUT"])
@requiere_auth
@limiter.limit("10/minute")
def admin_actualizar_bus(bus_id):
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    existente = bd.obtener_bus(bus_id)
    if not existente:
        return jsonify({"exito": False, "mensaje": "Bus no encontrado"}), 404

    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    campos = {}
    patente = data.get("patente")
    if patente is not None:
        if not isinstance(patente, str):
            return jsonify({"exito": False, "mensaje": "Patente inválida"}), 400
        ok, patente_limpia = _validar_patente_bus(patente)
        if not ok:
            return jsonify({"exito": False, "mensaje": "Patente inválida"}), 400
        otra = bd.buscar_bus_por_patente(patente_limpia)
        if otra and otra["id"] != bus_id:
            return jsonify({"exito": False, "mensaje": "Ya existe un bus con esa patente"}), 409
        campos["patente"] = patente_limpia

    pasajeros = data.get("pasajeros")
    if pasajeros is not None:
        if isinstance(pasajeros, bool) or not isinstance(pasajeros, int) or not (1 <= pasajeros <= 200):
            return jsonify({"exito": False, "mensaje": "Capacidad debe ser un entero entre 1 y 200"}), 400
        campos["pasajeros"] = pasajeros

    if not campos:
        return jsonify({"exito": False, "mensaje": "Envia patente y/o pasajeros para actualizar"}), 400

    bd.actualizar_bus(bus_id, campos)
    bd.registrar_auditoria(
        "ACTUALIZAR_BUS", request.usuario_rut,
        f"bus_id={bus_id}, campos={sorted(campos)}", request.remote_addr
    )
    return jsonify({
        "exito": True,
        "bus": bd.obtener_bus(bus_id),
        "mensaje": "Bus actualizado exitosamente",
    })


def _cambiar_activo_bus(bus_id: int, activo: int, accion: str) -> tuple:
    """Shared de activar/desactivar bus (soft-delete). Solo admin."""
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    if not bd.obtener_bus(bus_id):
        return jsonify({"exito": False, "mensaje": "Bus no encontrado"}), 404

    bd.setear_activo_bus(bus_id, activo)
    bd.registrar_auditoria(
        f"BUS_{accion}", request.usuario_rut, f"bus_id={bus_id}", request.remote_addr
    )
    mensaje = "Patente habilitada" if activo == 1 else "Patente deshabilitada (datos conservados)"
    return jsonify({"exito": True, "mensaje": mensaje})


@api.route("/admin/buses/<int:bus_id>/activar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def activar_bus(bus_id):
    return _cambiar_activo_bus(bus_id, 1, "ACTIVAR")


@api.route("/admin/buses/<int:bus_id>/desactivar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def desactivar_bus(bus_id):
    return _cambiar_activo_bus(bus_id, 0, "DESACTIVAR")


# =====================================================
# VERIFICACION DE EMAIL
# =====================================================

@api.route("/verificar-email/<token>", methods=["GET"])
def verificar_email(token):
    rut = bd.verificar_usuario_por_token(token)
    if not rut:
        return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
        <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
        <h1 style="color:#d32f2f;">Enlace expirado o inválido</h1>
        <p>El enlace de verificación no es válido o ya expiró.</p>
        <p>Solicita uno nuevo desde la app.</p>
        </body></html>""", 400

    bd.registrar_auditoria("VERIFICACION_EMAIL", rut, "email_verificado", request.remote_addr)
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
    <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
    <h1 style="color:#2E7D32;">✉️ Correo verificado</h1>
    <p>Tu correo ha sido verificado exitosamente.</p>
    <p style="font-size:18px;">Ya puedes iniciar sesión en BipWay.</p>
    </body></html>""", 200


@api.route("/reenviar-verificacion", methods=["POST"])
@limiter.limit("3/minute")
def reenviar_verificacion():
    data = request.get_json()
    if not data or "email" not in data:
        return jsonify({"exito": False, "mensaje": "Email requerido"}), 400

    email = data["email"].strip()
    cursor = bd._conexion.cursor()
    cursor.execute("SELECT rut, nombre, verificado FROM usuarios WHERE email = ?", (email,))
    fila = cursor.fetchone()

    if not fila:
        return jsonify({"exito": False, "mensaje": "Si el correo está registrado, recibirás un enlace."}), 200

    if fila["verificado"]:
        return jsonify({"exito": False, "mensaje": "Tu correo ya está verificado. Puedes iniciar sesión."}), 200

    ver_token = uuid.uuid4().hex
    ver_expira = (datetime.now(timezone.utc) + timedelta(hours=VERIFICACION_EXPIRA_HORAS)).strftime("%Y-%m-%d %H:%M:%S")
    bd.setear_token_verificacion(fila["rut"], ver_token, ver_expira)

    enviar_verificacion_email(email, fila["nombre"], ver_token)
    return jsonify({"exito": True, "mensaje": "Si el correo está registrado, recibirás un enlace de verificación."}), 200


@api.route("/estado-verificacion/<email>", methods=["GET"])
def estado_verificacion(email):
    verificado = bd.esta_verificado_por_email(email)
    return jsonify({"exito": True, "verificado": verificado})


# =====================================================
# SUSPENSION Y REACTIVACION DE CUENTA
# =====================================================

@api.route("/cuenta/suspender", methods=["POST"])
@requiere_auth
def suspender_cuenta():
    rut = request.usuario_rut
    usuario = bd.obtener_usuario(rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    # Generar token de reactivacion
    reactivar_token = uuid.uuid4().hex
    reactivar_expira = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
    bd.setear_token_verificacion(rut, reactivar_token, reactivar_expira)

    # Suspender cuenta
    bd.suspender_cuenta(rut)

    # Enviar email de reactivacion
    if usuario.email:
        enviar_reactivacion_email(usuario.email, usuario.nombre, reactivar_token)

    bd.registrar_auditoria("SUSPENSION_CUENTA", rut, "cuenta_suspendida", request.remote_addr)
    return jsonify({"exito": True, "mensaje": "Cuenta suspendida. Revisa tu correo para reactivarla."})


@api.route("/cuenta/reactivar/<token>", methods=["GET"])
def reactivar_cuenta(token):
    rut = bd.reactivar_por_token(token)
    if not rut:
        return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
        <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
        <h1 style="color:#d32f2f;">Enlace expirado o inválido</h1>
        <p>El enlace de reactivación no es válido o ya expiró.</p>
        <p>Solicita uno nuevo desde la app.</p>
        </body></html>""", 400

    bd.registrar_auditoria("REACTIVACION_CUENTA", rut, "cuenta_reactivada", request.remote_addr)
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
    <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
    <h1 style="color:#2E7D32;">✅ Cuenta reactivada</h1>
    <p>Tu cuenta ha sido reactivada exitosamente.</p>
    <p style="font-size:18px;">Ya puedes iniciar sesión en BipWay.</p>
    </body></html>""", 200
