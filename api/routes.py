from flask import Blueprint, request, jsonify
from datetime import datetime
import bcrypt

from base_datos import bd
from fintoc_service import fintoc_service
from models import EstadoPago, Recarga, Usuario, Personal, Billetera
from auth import generar_token, requiere_auth
from limiter_config import limiter

api = Blueprint("api", __name__)


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _check_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


@api.route("/login", methods=["POST"])
@limiter.limit("10/minute")
def login():
    data = request.get_json()
    if not data or ("rut" not in data and "email" not in data):
        return jsonify({"exito": False, "mensaje": "RUT o email es requerido"}), 400

    usuario = None
    es_personal = False

    if "rut" in data:
        usuario = bd.obtener_usuario(data["rut"])
        if not usuario:
            personal = bd.obtener_personal(data["rut"])
            if personal:
                usuario = Usuario(
                    rut=personal.rut,
                    nombre=personal.nombre,
                    email=personal.email,
                    telefono=personal.telefono,
                    sexo=personal.sexo,
                    password_hash=personal.password_hash,
                    tipo_usuario=personal.rol,
                    activo=1,
                )
                es_personal = True
    elif "email" in data:
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE email = ?", (data["email"],))
        fila = cursor.fetchone()
        if fila:
            usuario = Usuario.from_dict(dict(fila))
        else:
            cursor.execute("SELECT * FROM personal WHERE email = ?", (data["email"],))
            fila = cursor.fetchone()
            if fila:
                personal = Personal.from_dict(dict(fila))
                usuario = Usuario(
                    rut=personal.rut,
                    nombre=personal.nombre,
                    email=personal.email,
                    telefono=personal.telefono,
                    sexo=personal.sexo,
                    password_hash=personal.password_hash,
                    tipo_usuario=personal.rol,
                    activo=1,
                )
                es_personal = True

    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    if not usuario.activo:
        return jsonify({"exito": False, "mensaje": "Usuario desactivado"}), 403

    password = data.get("password", "")
    if usuario.password_hash:
        if not password:
            return jsonify({"exito": False, "mensaje": "Contraseña requerida"}), 400
        if not _check_password(password, usuario.password_hash):
            return jsonify({"exito": False, "mensaje": "Contraseña incorrecta"}), 401

    token = generar_token(usuario.rut)
    bd.registrar_auditoria("LOGIN_EXITOSO", usuario.rut, f"tipo={usuario.tipo_usuario}", request.remote_addr)

    saldo = bd.obtener_saldo(usuario.rut)
    resp = usuario.to_dict()
    resp["saldo"] = saldo

    return jsonify({
        "exito": True,
        "token": token,
        "usuario": resp,
    })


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

    password_hash = _hash_password(data["password"])

    usuario = Usuario(
        rut=data["rut"],
        nombre=data["nombre"],
        email=data.get("email", ""),
        telefono=data.get("telefono", ""),
        sexo=data.get("sexo", ""),
        fecha_nacimiento=data.get("fecha_nacimiento", ""),
        password_hash=password_hash,
        tipo_usuario="pasajero",
    )

    if bd.crear_usuario(usuario):
        bd.crear_billetera(usuario.rut, 0.0)
        token = generar_token(usuario.rut)
        bd.registrar_auditoria("REGISTRO_PASAJERO", usuario.rut, f"nombre={usuario.nombre}", request.remote_addr)
        resp = usuario.to_dict()
        resp["saldo"] = 0.0
        return jsonify({
            "exito": True,
            "usuario": resp,
            "token": token,
        }), 201
    return jsonify({"exito": False, "mensaje": "Usuario ya existe"}), 409


@api.route("/admin/chofer", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def crear_chofer():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores pueden crear choferes"}), 403

    data = request.get_json()
    if not data or "rut" not in data or "nombre" not in data or "password" not in data:
        return jsonify({"exito": False, "mensaje": "RUT, nombre y password son requeridos"}), 400

    password_hash = _hash_password(data["password"])

    personal = Personal(
        rut=data["rut"],
        nombre=data["nombre"],
        email=data.get("email", ""),
        telefono=data.get("telefono", ""),
        sexo=data.get("sexo", ""),
        password_hash=password_hash,
        rol="chofer",
    )

    if bd.crear_personal(personal):
        bd.registrar_auditoria("CREAR_CHOFER", request.usuario_rut, f"chofer_rut={personal.rut}", request.remote_addr)
        return jsonify({
            "exito": True,
            "personal": personal.to_dict(),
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

    if len(password_nuevo) < 6:
        return jsonify({"exito": False, "mensaje": "El nuevo password debe tener al menos 6 caracteres"}), 400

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


@api.route("/saldo", methods=["GET"])
@requiere_auth
def obtener_saldo():
    usuario = bd.obtener_usuario(request.usuario_rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404
    saldo = bd.obtener_saldo(request.usuario_rut)
    return jsonify({"exito": True, "saldo": saldo})


@api.route("/recarga/iniciar", methods=["POST"])
@requiere_auth
@limiter.limit("3/minute")
def iniciar_recarga():
    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    monto = data.get("monto")
    receptor_id = data.get("receptor_id", "")

    if not monto:
        return jsonify({"exito": False, "mensaje": "monto es requerido"}), 400

    usuario = bd.obtener_usuario(request.usuario_rut)
    if not usuario:
        return jsonify({"exito": False, "mensaje": "Usuario no encontrado"}), 404

    billetera = bd.obtener_billetera(request.usuario_rut)
    if not billetera:
        bd.crear_billetera(request.usuario_rut, 0.0)
        billetera = bd.obtener_billetera(request.usuario_rut)

    resultado = fintoc_service.crear_link_pago(monto, request.usuario_rut, receptor_id)

    if resultado["exito"]:
        recarga = Recarga(
            id_billetera=billetera.id,
            monto=monto,
            fintoc_payment_id=resultado.get("payment_id", ""),
            link_pago=resultado.get("link_pago", ""),
            estado=EstadoPago.PENDIENTE,
            timestamp=datetime.now().isoformat(),
        )
        bd.insertar_recarga(recarga)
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

    if recarga.estado == EstadoPago.PENDIENTE:
        datos_fintoc = fintoc_service.verificar_pago(payment_id)
        if datos_fintoc and datos_fintoc.get("status") == "succeeded":
            fintoc_service.procesar_webhook({"type": "payment_intent.succeeded", "data": datos_fintoc}, "")
            recarga.estado = EstadoPago.APROBADO

    return jsonify({
        "exito": True,
        "estado": recarga.estado.value,
        "monto": recarga.monto,
        "fecha_confirmacion": recarga.fecha_confirmacion,
    })


@api.route("/webhook/fintoc", methods=["POST"])
def webhook_fintoc():
    payload = request.get_json()
    signature = request.headers.get("X-Fintoc-Signature", "")

    if not payload:
        return jsonify({"exito": False, "mensaje": "Payload vacío"}), 400

    if not fintoc_service.verificar_firma(payload, signature):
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
    """Endpoint para procesar lectura NFC del ACR122U.
    Recibe el RUT del pasajero y auto-detecta subida/bajada.
    """
    data = request.get_json()
    if not data or "rut_pasajero" not in data:
        return jsonify({"exito": False, "mensaje": "rut_pasajero es requerido"}), 400

    rut_pasajero = data["rut_pasajero"]
    bus_id = data.get("bus_id", 1)
    ruta_id = data.get("ruta_id", 1)
    direccion = data.get("direccion", "IDA")
    latitud = data.get("latitud", -36.6067)
    longitud = data.get("longitud", -72.1034)

    # Verificar que el pasajero existe
    usuario = bd.obtener_usuario(rut_pasajero)
    if not usuario:
        return jsonify({"exito": False, "mensaje": f"Pasajero {rut_pasajero} no encontrado"}), 404

    # Auto-detectar: verificar si tiene viaje activo
    viaje_activo = bd.obtener_viaje_activo(rut_pasajero)

    if viaje_activo:
        # BAJADA
        from viajes_routes import registrar_bajada
        from flask import request as flask_request

        # Simular request para bajada
        viaje = viaje_activo
        if viaje["estado"] != "en_curso":
            return jsonify({"exito": False, "mensaje": "Viaje ya finalizado"}), 409

        nodos_recorridos = viaje.get("nodos_recorridos", 1)
        if nodos_recorridos < 1:
            nodos_recorridos = 1

        from config import PRECIO_TRAMO, TARIFA_MINIMA, UMBRAL_TRAMOS_MINIMOS
        tarifa_calculada = nodos_recorridos * PRECIO_TRAMO
        if nodos_recorridos < UMBRAL_TRAMOS_MINIMOS:
            tarifa_final = max(tarifa_calculada, TARIFA_MINIMA)
        else:
            tarifa_final = tarifa_calculada

        saldo_anterior = bd.obtener_saldo(rut_pasajero)

        if saldo_anterior < tarifa_final:
            return jsonify({
                "exito": False,
                "mensaje": f"Saldo insuficiente. Necesitas ${tarifa_final}, tienes ${saldo_anterior}",
            }), 400

        if bd.verificar_transaccion_duplicada(rut_pasajero, viaje["id"]):
            return jsonify({"exito": False, "mensaje": "Viaje ya cobrado"}), 409

        bd.actualizar_saldo(rut_pasajero, saldo_anterior - tarifa_final)
        bd.finalizar_viaje(viaje_id=viaje["id"], tramo_bajada=1)

        from models import Transaccion
        from datetime import datetime
        tarifa_id = bd.crear_tarifa(id_viaje=viaje["id"], tramos_recorridos=nodos_recorridos, costo_tramo=tarifa_final)
        transaccion = Transaccion(
            id_tarifa=tarifa_id, rut_usuario=rut_pasajero, monto=tarifa_final,
            saldo_pendiente=saldo_anterior - tarifa_final, tipo="pago_viaje",
            timestamp_dispositivo=datetime.now().isoformat(), fecha_pago=datetime.now().isoformat(),
        )
        bd.crear_transaccion(transaccion)
        bd.actualizar_estadisticas(rut_pasajero, nodos_recorridos)

        bd.registrar_auditoria("NFC_BAJADA", rut_pasajero, f"tarifa={tarifa_final} viaje={viaje['id']}", request.remote_addr)

        return jsonify({
            "exito": True,
            "accion": "bajada",
            "mensaje": f"Bajada registrada. Tarifa: ${tarifa_final}",
            "tarifa": tarifa_final,
            "saldo_anterior": saldo_anterior,
            "saldo_nuevo": saldo_anterior - tarifa_final,
            "nodos_recorridos": nodos_recorridos,
        })
    else:
        # SUBIDA
        tramo = bd.buscar_tramo_anterior(latitud, longitud, ruta_id, direccion) if ruta_id else 1
        edad = 0
        sexo = ''
        if usuario:
            from viajes_routes import calcular_edad
            edad = calcular_edad(usuario.fecha_nacimiento)
            sexo = usuario.sexo

        from datetime import datetime
        token_qr = f"B{bus_id}|{ruta_id}|{'I' if direccion == 'IDA' else 'V'}|T{int(datetime.now().timestamp())}"
        viaje_id = bd.insertar_viaje(
            rut_usuario=rut_pasajero, id_ruta=ruta_id, token_qr=token_qr,
            tramo_subida=tramo, edad_usuario=edad, sexo_usuario=sexo,
        )

        bd.registrar_auditoria("NFC_SUBIDA", rut_pasajero, f"bus={bus_id} tramo={tramo} viaje={viaje_id}", request.remote_addr)

        return jsonify({
            "exito": True,
            "accion": "subida",
            "mensaje": f"Subida registrada. Tramo {tramo}",
            "viaje_id": viaje_id,
            "tramo_subida": tramo,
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
    if monto < 1000:
        return jsonify({"exito": False, "mensaje": "Monto mínimo: $1.000"}), 400
    if monto > 100000:
        return jsonify({"exito": False, "mensaje": "Monto máximo: $100.000"}), 400

    usuario_rut = request.usuario_rut

    billetera = bd.obtener_billetera(usuario_rut)
    if not billetera:
        bd.crear_billetera(usuario_rut, 0.0)
        billetera = bd.obtener_billetera(usuario_rut)

    saldo_anterior = bd.obtener_saldo(usuario_rut)
    bd.incrementar_saldo(usuario_rut, monto)
    saldo_nuevo = bd.obtener_saldo(usuario_rut)

    recarga = Recarga(
        id_billetera=billetera.id,
        monto=monto,
        fintoc_payment_id=f"TEST_{datetime.now().strftime('%Y%m%d%H%M%S')}_{usuario_rut}",
        link_pago="",
        estado=EstadoPago.APROBADO,
        timestamp=datetime.now().isoformat(),
        fecha_confirmacion=datetime.now().isoformat(),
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
