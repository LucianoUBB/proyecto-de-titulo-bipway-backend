# Admin de personal â€” choferes, cuentas, suspensiÃ³n y activaciÃ³n.
from flask import request, jsonify
from datetime import datetime, timedelta, timezone
import uuid
from datos.base_datos import bd
from models import Usuario, Personal
from auth import requiere_auth
from servicios.limiter_config import limiter
from servicios.email_service import enviar_reactivacion_email
from rutas.routes import api, requiere_admin, _MSG_PASSWORD, _asignar_user_id, _validar_email, _validar_nombre, _validar_telefono, _hash_password, _password_es_fuerte, _validar_alta_usuario


@api.route("/admin/chofer", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def crear_chofer():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores pueden crear choferes"}), 403

    data = request.get_json()
    ok, res = _validar_alta_usuario(data)
    if not ok:
        return jsonify({"exito": False, "mensaje": res}), 400
    rut, email, telefono_norm = res["rut"], res["email"], res["telefono"]

    password_hash = _hash_password(data["password"])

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
        nuevo_id = _asignar_user_id("personal", data["rut"])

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
@requiere_admin
def listar_choferes():
    choferes = bd.listar_choferes()
    return jsonify({"exito": True, "choferes": choferes})


@api.route("/admin/personal", methods=["GET"])
@requiere_auth
@requiere_admin
def admin_listar_personal():
    lista = bd.listar_personal_con_jornada()
    return jsonify({"exito": True, "personal": lista})


@api.route("/admin/personal", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
@requiere_admin
def admin_crear_personal():
    data = request.get_json()
    ok, res = _validar_alta_usuario(data, con_sexo=True)
    if not ok:
        return jsonify({"exito": False, "mensaje": res}), 400
    rut, email, telefono_norm, sexo = res["rut"], res["email"], res["telefono"], res["sexo"]

    rol = data.get("rol", "chofer")
    if rol not in ("chofer", "admin"):
        return jsonify({"exito": False, "mensaje": "Rol invÃ¡lido"}), 400

    password_hash = _hash_password(data["password"])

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
        nuevo_id = _asignar_user_id("personal", data["rut"])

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
@requiere_admin
def admin_actualizar_personal(rut):
    existente = bd.obtener_personal(rut)
    if not existente:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    rol = data.get("rol", existente.rol)
    if rol not in ("chofer", "admin"):
        return jsonify({"exito": False, "mensaje": "Rol invÃ¡lido"}), 400

    # Valida solo las keys con valor no vacÃ­o (no rompe datos viejos)
    nombre = data.get("nombre")
    if nombre and not _validar_nombre(nombre):
        return jsonify({"exito": False, "mensaje": "El nombre debe tener entre 2 y 50 caracteres"}), 400
    email = data.get("email")
    if email and not _validar_email(email):
        return jsonify({"exito": False, "mensaje": "Correo electrÃ³nico invÃ¡lido"}), 400
    sexo = data.get("sexo")
    if sexo and sexo not in ("M", "F", "Otro"):
        return jsonify({"exito": False, "mensaje": "Sexo invÃ¡lido (M, F u Otro)"}), 400
    telefono = data.get("telefono")
    telefono_norm = telefono
    if telefono:
        telefono_ok, telefono_norm = _validar_telefono(telefono)
        if not telefono_ok:
            return jsonify({"exito": False, "mensaje": "TelÃ©fono invÃ¡lido. Ej: 912345678"}), 400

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
@requiere_admin
def admin_eliminar_personal(rut):
    if request.usuario_rut == rut:
        return jsonify({"exito": False, "mensaje": "No puedes eliminarte a ti mismo"}), 400

    existente = bd.obtener_personal(rut)
    if not existente:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    bd.eliminar_personal(rut)
    bd.registrar_auditoria("ELIMINAR_PERSONAL", request.usuario_rut, f"personal_rut={rut}", request.remote_addr)
    return jsonify({"exito": True, "mensaje": "Usuario eliminado exitosamente"})




# Shared de activar/desactivar personal (soft-delete). Solo admin.
def _cambiar_activo_personal(rut: str, activo: int, accion: str) -> tuple:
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



@api.route("/admin/usuario/<rut>/activar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
@requiere_admin
def activar_usuario(rut):
    cursor = bd._conexion.cursor()
    cursor.execute("UPDATE usuarios SET activo = 1 WHERE rut = %s", (rut,))
    bd._conexion.commit()
    return jsonify({"exito": True, "mensaje": "Usuario activado"})


@api.route("/admin/usuario/<rut>/desactivar", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
@requiere_admin
def desactivar_usuario(rut):
    cursor = bd._conexion.cursor()
    cursor.execute("UPDATE usuarios SET activo = 0 WHERE rut = %s", (rut,))
    bd._conexion.commit()
    return jsonify({"exito": True, "mensaje": "Usuario desactivado"})


# =====================================================
# FINCOT STAND-IN: Recargas pendientes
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
        <h1 style="color:#d32f2f;">Enlace expirado o invÃ¡lido</h1>
        <p>El enlace de reactivaciÃ³n no es vÃ¡lido o ya expirÃ³.</p>
        <p>Solicita uno nuevo desde la app.</p>
        </body></html>""", 400

    bd.registrar_auditoria("REACTIVACION_CUENTA", rut, "cuenta_reactivada", request.remote_addr)
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><title>BipWay</title></head>
    <body style="font-family:Arial,sans-serif;text-align:center;padding:60px 20px;">
    <h1 style="color:#2E7D32;">âœ… Cuenta reactivada</h1>
    <p>Tu cuenta ha sido reactivada exitosamente.</p>
    <p style="font-size:18px;">Ya puedes iniciar sesiÃ³n en BipWay.</p>
    </body></html>""", 200

