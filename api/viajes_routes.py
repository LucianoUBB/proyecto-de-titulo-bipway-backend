from flask import Blueprint, request, jsonify
from datetime import datetime, timezone

from base_datos import bd
from auth import requiere_auth
from tablet_service import parsear_qr_firmado, firmar_qr, estado_tablet
from config import (
    PRECIO_TRAMO, TARIFA_MINIMA, UMBRAL_TRAMOS_MINIMOS,
    PRECIO_NODO_ABIERTO, PRECIO_NODO_CIUDAD, PUNTO_MEDIO_RUTA, es_terminal, ahora_cl,
    a_enteros
)
from limiter_config import limiter
from models import Transaccion

viajes = Blueprint("viajes", __name__)

# Registro de actividad reciente por bus (para refresh inteligente de QR/NFC)
# Clave: bus_id, Valor: timestamp de última actividad
_actividad_reciente = {}

TIMEOUT_TERMINAL_MINUTOS = 8


def calcular_tarifa_diferenciada(tramo_subida: int, tramo_bajada: int, ruta_id: int) -> int:
    """
    Calcula la tarifa contando nodos por tipo y multiplicando por el precio correspondiente.
    ciudad (125m): PRECIO_NODO_CIUDAD | abierto (1km): PRECIO_NODO_ABIERTO
    Cada extremo en nodo suelto suma 1 nodo extra; los terminales (1/180) no expanden el rango.
    Devuelve PESOS ENTEROS (techo a 3 decimales — regla a_enteros).
    """
    lo = min(tramo_subida, tramo_bajada)
    hi = max(tramo_subida, tramo_bajada)
    # fin es exclusivo: hi suelto se incluye como extra; hi terminal queda fuera (como siempre)
    inicio = lo if es_terminal(lo) else lo - 1
    fin = hi if es_terminal(hi) else hi + 1

    checkpoints = bd.obtener_checkpoints(ruta_id)
    if not checkpoints:
        nodos = fin - inicio
        return a_enteros(max(nodos * PRECIO_NODO_ABIERTO, TARIFA_MINIMA))

    cp_dict = {cp["id"]: cp for cp in checkpoints}

    nodos_a_recorrer = range(inicio, fin)

    nodos_ciudad = 0
    nodos_abierto = 0
    for nodo_id in nodos_a_recorrer:
        cp = cp_dict.get(nodo_id)
        tipo = cp.get("tipo", "abierto") if cp else "abierto"
        if tipo == "ciudad":
            nodos_ciudad += 1
        else:
            nodos_abierto += 1

    total = (nodos_ciudad * PRECIO_NODO_CIUDAD) + (nodos_abierto * PRECIO_NODO_ABIERTO)
    return a_enteros(max(total, TARIFA_MINIMA))


def calcular_diferencia_bajada(tarifa_real: float, monto_ya_cobrado: float) -> int:
    """Cobra en bajada solo la diferencia respecto a lo ya cobrado en subida (enteros)."""
    return a_enteros(max(0.0, float(tarifa_real) - float(monto_ya_cobrado or 0.0)))


def calcular_tarifa_simulacion(nodos_recorridos: int) -> int:
    """Tarifa para simulaciones legacy: precio plano por nodo (enteros).
    NOTA: el flujo de simulación principal usa calcular_tarifa_diferenciada (unificado)."""
    return a_enteros(max(nodos_recorridos * PRECIO_NODO_ABIERTO, TARIFA_MINIMA))


def calcular_edad(fecha_nacimiento: str) -> int:
    if not fecha_nacimiento:
        return 0
    try:
        nacimiento = datetime.fromisoformat(fecha_nacimiento)
        hoy = datetime.now()
        edad = hoy.year - nacimiento.year
        if (hoy.month, hoy.day) < (nacimiento.month, nacimiento.day):
            edad -= 1
        return max(edad, 0)
    except (ValueError, TypeError):
        return 0


def detectar_direccion(tramo_actual: int, direccion_seleccionada: str = None) -> str:
    if direccion_seleccionada:
        return direccion_seleccionada
    return "IDA" if tramo_actual <= PUNTO_MEDIO_RUTA else "VUELTA"


def calcular_tramos(tramo_subida: int, tramo_bajada: int, direccion: str) -> int:
    if direccion == "IDA":
        return tramo_bajada - tramo_subida
    else:
        return tramo_subida - tramo_bajada


@viajes.route("/viaje/subida", methods=["POST"])
@requiere_auth
@limiter.limit("5/minute")
def registrar_subida():
    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    # Nuevo flujo: el validador envía user_id_pasajero
    # Flujo legacy: el pasajero envía token_qr y se autentica él mismo
    user_id_pasajero = data.get("user_id_pasajero")
    if user_id_pasajero is not None:
        rut_pasajero = bd.obtener_rut_por_id(user_id_pasajero)
        if not rut_pasajero:
            return jsonify({"exito": False, "mensaje": "Pasajero no encontrado"}), 404
    else:
        rut_pasajero = data.get("rut_pasajero", request.usuario_rut)

    token_qr = data.get("token_qr", "")
    lat = data.get("latitud")
    lng = data.get("longitud")
    bus_id = data.get("bus_id")
    ruta_id = data.get("ruta_id")
    direccion = data.get("direccion", "IDA")

    if lat is None or lng is None:
        return jsonify({"exito": False, "mensaje": "latitud y longitud son requeridas"}), 400

    # Verificar que el pasajero existe
    usuario = bd.obtener_usuario(rut_pasajero)
    if not usuario:
        return jsonify({"exito": False, "mensaje": f"Pasajero {rut_pasajero} no encontrado"}), 404

    viaje_activo = bd.obtener_viaje_activo(rut_pasajero)
    if viaje_activo:
        return jsonify({"exito": False, "mensaje": "Ya tienes un viaje activo", "viaje_id": viaje_activo["id"]}), 409

    deuda = bd.verificar_deuda(rut_pasajero)
    if deuda["suspension_deuda"]:
        return jsonify({
            "exito": False,
            "mensaje": "Cuenta suspendida por deuda excedida. Recarga para regularizar tu situación.",
            "deuda": deuda,
            "requiere_pago": True,
        }), 402

    # Determinar bus_id y ruta_id
    id_bus_token = bus_id
    id_ruta = ruta_id

    if token_qr and not bus_id:
        # Flujo legacy: parsear QR con verificación HMAC
        resultado_qr = parsear_qr_firmado(token_qr)
        if not resultado_qr["exito"]:
            return jsonify({"exito": False, "mensaje": resultado_qr["mensaje"]}), 400

        id_bus_token = str(resultado_qr["bus_id"])
        if not id_ruta:
            id_ruta = resultado_qr["ruta_id"]
        direccion = resultado_qr["direccion"]

    if not id_bus_token:
        return jsonify({"exito": False, "mensaje": "bus_id es requerido"}), 400

    # Buscar ruta si no se proporcionó
    if not id_ruta:
        bus = bd.obtener_bus(id_bus_token)
        if bus:
            cursor = bd._conexion.cursor()
            cursor.execute(
                "SELECT id_ruta FROM recorrido WHERE id_bus = ? ORDER BY id DESC LIMIT 1",
                (id_bus_token,),
            )
            recorrido = cursor.fetchone()
            if recorrido:
                id_ruta = recorrido["id_ruta"]

    # Buscar tramo de subida
    if id_ruta:
        tramo = bd.buscar_tramo_anterior(lat, lng, id_ruta, direccion)
    else:
        tramo = 1

    edad_usuario = calcular_edad(usuario.fecha_nacimiento) if usuario else 0
    sexo_usuario = usuario.sexo if usuario else ''

    # Cobro de subida: TARIFA_MINIMA siempre (puede dejar saldo negativo = deuda)
    saldo_anterior_subida = bd.obtener_saldo(rut_pasajero)
    monto_subida = a_enteros(TARIFA_MINIMA)
    bd.actualizar_saldo(rut_pasajero, saldo_anterior_subida - monto_subida)
    bd.evaluar_suspension_deuda(rut_pasajero)

    viaje_id = bd.insertar_viaje(
        rut_usuario=rut_pasajero,
        id_ruta=id_ruta,
        token_qr=token_qr or f"B{id_bus_token}|{id_ruta}|{'I' if direccion == 'IDA' else 'V'}|T{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        tramo_subida=tramo,
        edad_usuario=edad_usuario,
        sexo_usuario=sexo_usuario,
        bus_id=int(id_bus_token) if id_bus_token and str(id_bus_token).isdigit() else None,
        monto_cobrado_subida=monto_subida,
    )

    bd.registrar_auditoria("VIAJE_SUBIDA", rut_pasajero,
                           f"bus={id_bus_token} tramo={tramo} viaje={viaje_id} cobro_inicial={monto_subida} por={request.usuario_rut}", request.remote_addr)

    if id_bus_token:
        _registrar_actividad(int(id_bus_token) if str(id_bus_token).isdigit() else 0)

    return jsonify({
        "exito": True,
        "viaje_id": viaje_id,
        "tramo_subida": tramo,
        "bus_id": id_bus_token,
        "id_ruta": id_ruta,
        "monto_cobrado_subida": monto_subida,
        "saldo_anterior": saldo_anterior_subida,
        "saldo_nuevo": saldo_anterior_subida - monto_subida,
        "mensaje": f"Subida registrada. Cobro inicial ${monto_subida:.0f}",
    }), 201


@viajes.route("/viaje/bajada", methods=["POST"])
@requiere_auth
@limiter.limit("5/minute")
def registrar_bajada():
    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    # Nuevo flujo: el validador envía user_id_pasajero
    # Flujo legacy: el pasajero se autentica él mismo
    user_id_pasajero = data.get("user_id_pasajero")
    if user_id_pasajero is not None:
        rut_pasajero = bd.obtener_rut_por_id(user_id_pasajero)
        if not rut_pasajero:
            return jsonify({"exito": False, "mensaje": "Pasajero no encontrado"}), 404
    else:
        rut_pasajero = data.get("rut_pasajero", request.usuario_rut)

    viaje_id = data.get("viaje_id")
    lat = data.get("latitud")
    lng = data.get("longitud")

    if lat is None or lng is None:
        return jsonify({"exito": False, "mensaje": "latitud y longitud son requeridas"}), 400

    viaje = bd.obtener_viaje_por_id(viaje_id) if viaje_id else bd.obtener_viaje_activo(rut_pasajero)
    if not viaje:
        return jsonify({"exito": False, "mensaje": "No se encontró viaje activo"}), 404

    if viaje["rut_usuario"] != rut_pasajero:
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    # Validar dirección y progresión de nodos (doble barrera anti-fraude)
    direccion_bajada = data.get("direccion")
    nodo_bajada = data.get("nodo")
    if direccion_bajada and nodo_bajada is not None:
        permitido, msg, _ = bd.validar_direccion_y_nodo(rut_pasajero, direccion_bajada, nodo_bajada)
        if not permitido:
            return jsonify({"exito": False, "mensaje": msg}), 400

    # Validar que el viaje activo sea del mismo bus (protección contra fraude)
    bus_id_bajada = data.get("bus_id")
    if bus_id_bajada:
        bus_id_viaje = bd.extraer_bus_id_del_token(viaje.get("token_qr", ""))
        if bus_id_viaje and int(bus_id_bajada) != bus_id_viaje:
            return jsonify({
                "exito": False,
                "mensaje": f"Tu viaje activo es en el bus {bus_id_viaje}, no en el bus {bus_id_bajada}"
            }), 409

    if viaje["estado"] != "en_curso":
        return jsonify({"exito": False, "mensaje": "Este viaje ya fue finalizado"}), 409

    id_ruta = viaje.get("id_ruta")
    tramo_bajada = bd.buscar_tramo_cercano(lat, lng, id_ruta) if id_ruta else 1

    nodos_recorridos = viaje.get("nodos_recorridos", 1)
    if nodos_recorridos < 1:
        nodos_recorridos = 1

    # Calcular tarifa real y cobrar solo la diferencia vs lo cobrado en subida
    tarifa_real = calcular_tarifa_diferenciada(
        viaje.get("tramo_subida", 1),
        tramo_bajada,
        id_ruta
    )
    monto_ya = viaje.get("monto_cobrado_subida") or 0.0
    tarifa_final = calcular_diferencia_bajada(tarifa_real, monto_ya)

    saldo_anterior = bd.obtener_saldo(rut_pasajero)

    if bd.verificar_transaccion_duplicada(rut_pasajero, viaje["id"]):
        return jsonify({
            "exito": False,
            "mensaje": "Este viaje ya fue cobrado. No se puede procesar dos veces.",
        }), 409

    if tarifa_final <= 0:
        # Viaje corto: la tarifa real ya está cubierta por el cobro de subida
        bd.finalizar_viaje(
            viaje_id=viaje["id"],
            tramo_bajada=tramo_bajada,
        )
        bd.actualizar_estadisticas(rut_pasajero, nodos_recorridos)
        bd.registrar_auditoria("VIAJE_BAJADA", rut_pasajero,
                               f"nodos={nodos_recorridos} tarifa_real={tarifa_real} cobro_extra=0 saldo={saldo_anterior} por={request.usuario_rut}",
                               request.remote_addr)
        bus_id = viaje.get("bus_id")
        if bus_id:
            _registrar_actividad(bus_id)
        return jsonify({
            "exito": True,
            "tramo_subida": viaje["tramo_subida"],
            "tramo_bajada": tramo_bajada,
            "nodos_recorridos": nodos_recorridos,
            "tramos_recorridos": nodos_recorridos,
            "tarifa": 0,
            "tarifa_real": tarifa_real,
            "monto_ya_cobrado": monto_ya,
            "cobro_extra": 0,
            "saldo_anterior": saldo_anterior,
            "saldo_nuevo": saldo_anterior,
            "mensaje": "Bajada registrada. Sin cobro extra",
        })

    bd.actualizar_saldo(rut_pasajero, saldo_anterior - tarifa_final)

    bd.finalizar_viaje(
        viaje_id=viaje["id"],
        tramo_bajada=tramo_bajada,
    )

    tarifa_id = bd.crear_tarifa(
        id_viaje=viaje["id"],
        tramos_recorridos=nodos_recorridos,
        costo_tramo=tarifa_final,
    )

    nuevo_saldo = saldo_anterior - tarifa_final
    es_deuda = nuevo_saldo < 0

    transaccion = Transaccion(
        id_tarifa=tarifa_id,
        rut_usuario=rut_pasajero,
        monto=tarifa_final,
        saldo_pendiente=nuevo_saldo,
        tipo="deuda_viaje" if es_deuda else "pago_viaje",
        datos=f"tarifa_real={tarifa_real} monto_ya_cobrado={monto_ya}",
        timestamp_dispositivo=ahora_cl().isoformat(),
        fecha_pago=ahora_cl().isoformat() if not es_deuda else None,
        fecha_deuda=ahora_cl().isoformat() if es_deuda else None,
    )
    tx_id = bd.crear_transaccion(transaccion)

    if tx_id == -1:
        bd.actualizar_saldo(rut_pasajero, saldo_anterior)
        return jsonify({
            "exito": False,
            "mensaje": "Transaccion duplicada detectada. No se proceso el cobro.",
        }), 409

    bd.actualizar_estadisticas(rut_pasajero, nodos_recorridos)

    # Actualizar suspensión por deuda según el nuevo saldo
    bd.evaluar_suspension_deuda(rut_pasajero)

    bd.registrar_auditoria("VIAJE_BAJADA", rut_pasajero,
                           f"nodos={nodos_recorridos} tarifa_real={tarifa_real} cobro_extra={tarifa_final} saldo={saldo_anterior - tarifa_final} por={request.usuario_rut}",
                           request.remote_addr)

    bus_id = viaje.get("bus_id")
    if bus_id:
        _registrar_actividad(bus_id)

    return jsonify({
        "exito": True,
        "tramo_subida": viaje["tramo_subida"],
        "tramo_bajada": tramo_bajada,
        "nodos_recorridos": nodos_recorridos,
        "tramos_recorridos": nodos_recorridos,
        "tarifa": tarifa_final,
        "tarifa_real": tarifa_real,
        "monto_ya_cobrado": monto_ya,
        "cobro_extra": tarifa_final,
        "saldo_anterior": saldo_anterior,
        "saldo_nuevo": saldo_anterior - tarifa_final,
        "mensaje": f"Viaje completado. Cobro extra ${tarifa_final:.0f} (tarifa real ${tarifa_real:.0f})",
    })


@viajes.route("/viaje/activo/<identificador>", methods=["GET"])
@requiere_auth
def viaje_activo_por_identificador(identificador):
    """Verificar si un pasajero tiene viaje activo (usado por el validador).
    Acepta user_id (numérico) o RUT (string)."""
    # Si es numérico, resolver user_id a RUT
    if identificador.isdigit():
        rut = bd.obtener_rut_por_id(int(identificador))
        if not rut:
            return jsonify({"exito": False, "mensaje": "Pasajero no encontrado"})
    else:
        rut = identificador
    viaje = bd.obtener_viaje_activo(rut)
    if not viaje:
        return jsonify({"exito": False, "mensaje": "Sin viaje activo"})
    return jsonify({"exito": True, "viaje": viaje})


@viajes.route("/viaje/paso-nodo", methods=["POST"])
@requiere_auth
@limiter.limit("60/minute")
def registrar_paso_nodo():
    data = request.get_json()
    if not data or "viaje_id" not in data:
        return jsonify({"exito": False, "mensaje": "viaje_id es requerido"}), 400

    viaje_id = data["viaje_id"]
    viaje = bd.obtener_viaje_por_id(viaje_id)

    if not viaje:
        return jsonify({"exito": False, "mensaje": "Viaje no encontrado"}), 404

    if viaje["rut_usuario"] != request.usuario_rut:
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    if viaje["estado"] != "en_curso":
        return jsonify({"exito": False, "mensaje": "Este viaje ya fue finalizado"}), 409

    nodos = bd.registrar_paso_nodo(viaje_id)

    return jsonify({
        "exito": True,
        "viaje_id": viaje_id,
        "nodos_recorridos": nodos,
        "mensaje": f"Nodo registrado. Total: {nodos}",
    })


@viajes.route("/viaje/paso-nodo-batch", methods=["POST"])
@requiere_auth
@limiter.limit("30/minute")
def registrar_paso_nodo_batch():
    """Endpoint para que el tablet del chofer registre paso-nodo
    para TODOS los viajes activos de un bus de una vez.
    Tambien sirve para sincronizar eventos offline acumulados.

    Body: {
        "bus_id": 1,                          // para registrar todos los activos
        "viajes": [                           // o lista explicita de viajes
            {"viaje_id": 10, "timestamp": "2026-08-27T10:30:00"},
            {"viaje_id": 11, "timestamp": "2026-08-27T10:30:00"}
        ]
    }
    """
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes"}), 403

    data = request.get_json()
    if not data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    procesados = 0
    errores = 0
    detalles = []

    # Modo 1: bus_id -> registrar para todos los viajes activos de ese bus
    if "bus_id" in data:
        bus_id = data["bus_id"]
        # Buscar recorrido activo para obtener la ruta
        cursor = bd._conexion.cursor()
        cursor.execute(
            "SELECT id_ruta FROM recorrido WHERE id_bus = ? ORDER BY id DESC LIMIT 1",
            (bus_id,),
        )
        recorrido = cursor.fetchone()
        if not recorrido:
            return jsonify({"exito": False, "mensaje": "Bus sin recorrido activo"}), 404

        viajes_activos = bd.obtener_viajes_activos_por_ruta(recorrido["id_ruta"])
        for viaje in viajes_activos:
            nodos = bd.registrar_paso_nodo(viaje["id"])
            if nodos > 0:
                procesados += 1
                detalles.append({"viaje_id": viaje["id"], "nodos_recorridos": nodos})
            else:
                errores += 1

    # Modo 2: lista explicita de viajes (para sync offline)
    elif "viajes" in data:
        for item in data["viajes"]:
            viaje_id = item.get("viaje_id")
            if not viaje_id:
                errores += 1
                continue

            viaje = bd.obtener_viaje_por_id(viaje_id)
            if not viaje or viaje["estado"] != "en_curso":
                errores += 1
                continue

            nodos = bd.registrar_paso_nodo(viaje_id)
            if nodos > 0:
                procesados += 1
                detalles.append({"viaje_id": viaje_id, "nodos_recorridos": nodos})
            else:
                errores += 1
    else:
        return jsonify({"exito": False, "mensaje": "bus_id o viajes requerido"}), 400

    bd.registrar_auditoria("PASO_NODO_BATCH", request.usuario_rut,
                           f"procesados={procesados} errores={errores}", request.remote_addr)

    return jsonify({
        "exito": True,
        "procesados": procesados,
        "errores": errores,
        "detalles": detalles,
    })


@viajes.route("/viaje/historial", methods=["GET"])
@requiere_auth
def historial_viajes():
    limite = request.args.get("limite", 20, type=int)
    # tarifa = total real cobrado (800 de subida + extra de bajada); el frontend lee este campo
    cursor = bd._conexion.cursor()
    cursor.execute(
        """SELECT v.*, COALESCE(v.monto_cobrado_subida, 0) + COALESCE(t.costo_tramo, 0) AS tarifa
           FROM viajes v
           LEFT JOIN tarifa t ON t.id_viaje = v.id
           WHERE v.rut_usuario = ?
           ORDER BY v.fecha_hora_inicio DESC LIMIT ?""",
        (request.usuario_rut, limite),
    )
    viajes_lista = []
    for f in cursor.fetchall():
        fila = dict(f)
        if fila.get("tarifa") is not None:
            # Enteros en JSON (históricos REAL pueden traer .0 / decimales viejos)
            fila["tarifa"] = int(round(float(fila["tarifa"])))
        viajes_lista.append(fila)
    return jsonify({"exito": True, "viajes": viajes_lista})


@viajes.route("/chofer/jornada/iniciar", methods=["POST"])
@requiere_auth
def iniciar_jornada():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes pueden iniciar jornadas"}), 403

    bd.verificar_autocierre_jornadas()

    data = request.get_json()
    if not data or "id_bus" not in data:
        return jsonify({"exito": False, "mensaje": "id_bus es requerido"}), 400

    jornada = bd.jornada_activa(request.usuario_rut)
    if jornada:
        return jsonify({"exito": False, "mensaje": "Ya tienes una jornada activa", "jornada_id": jornada["id"]}), 409

    bus = bd.obtener_bus(data["id_bus"])
    ruta_id = data.get("ruta_id")
    direccion = (data.get("direccion") or "IDA").upper()
    if direccion not in ("IDA", "VUELTA"):
        return jsonify({"exito": False, "mensaje": "direccion debe ser IDA o VUELTA"}), 400

    jornada_id = bd.iniciar_jornada(request.usuario_rut, data["id_bus"], ruta_id, direccion)

    # Sincronizar estado_tablet para que datos-jornada funcione
    estado_tablet.iniciar_jornada(request.usuario_rut, data["id_bus"], direccion)

    bd.registrar_auditoria("JORNADA_INICIAR", request.usuario_rut,
                           f"bus={data['id_bus']} ruta={ruta_id} dir={direccion}",
                           request.remote_addr)

    return jsonify({
        "exito": True,
        "jornada_id": jornada_id,
        "bus_id": data["id_bus"],
        "ruta_id": ruta_id,
        "direccion": direccion,
        "mensaje": f"Jornada iniciada para bus {data['id_bus']} en {direccion}",
    }), 201


@viajes.route("/chofer/jornada/cerrar", methods=["POST"])
@requiere_auth
def cerrar_jornada():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes pueden cerrar jornadas"}), 403

    jornada = bd.jornada_activa(request.usuario_rut)
    if not jornada:
        return jsonify({"exito": False, "mensaje": "No tienes jornada activa"}), 404

    recaudacion = bd.recaudacion_jornada(request.usuario_rut)
    viajes_totales = bd.contar_viajes_jornada(request.usuario_rut)

    bd.cerrar_jornada(jornada["id"], recaudacion, viajes_totales)

    # Sincronizar estado_tablet
    estado_tablet.cerrar_jornada()

    bd.registrar_auditoria("JORNADA_CERRAR", request.usuario_rut,
                           f"recaudacion={recaudacion} viajes={viajes_totales}", request.remote_addr)

    return jsonify({
        "exito": True,
        "jornada_id": jornada["id"],
        "recaudacion_total": recaudacion,
        "viajes_totales": viajes_totales,
        "mensaje": "Jornada cerrada exitosamente",
    })


@viajes.route("/chofer/jornada/actual", methods=["GET"])
@requiere_auth
def jornada_actual():
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    jornada = bd.jornada_activa(request.usuario_rut)
    if not jornada:
        return jsonify({"exito": False, "mensaje": "No tienes jornada activa"})

    recaudacion = bd.recaudacion_jornada(request.usuario_rut)
    viajes_totales = bd.contar_viajes_jornada(request.usuario_rut)

    # Contar pasajeros a bordo (viajes en_curso del bus)
    bus_id = jornada.get('bus_id')
    pasajeros_a_bordo = 0
    if bus_id:
        cursor = bd._conexion.cursor()
        cursor.execute(
            "SELECT COUNT(*) as count FROM viajes WHERE estado = 'en_curso' AND bus_id = ?",
            (bus_id,)
        )
        row = cursor.fetchone()
        pasajeros_a_bordo = row['count'] if row else 0

    return jsonify({
        "exito": True,
        "jornada": jornada,
        "recaudacion_acumulada": recaudacion,
        "viajes_realizados": viajes_totales,
        "pasajeros_a_bordo": pasajeros_a_bordo,
    })


@viajes.route("/chofer/presencia", methods=["POST"])
@requiere_auth
def registrar_presencia_chofer():
    """Heartbeat del validador: marca que el chofer esta en linea."""
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403
    ok = bd.registrar_presencia(request.usuario_rut)
    return jsonify({
        "exito": ok,
        "mensaje": "Presencia registrada" if ok else "Error al registrar presencia",
    })


def _registrar_actividad(bus_id: int):
    """Registra actividad reciente para un bus."""
    _actividad_reciente[bus_id] = datetime.now().isoformat()


@viajes.route("/tablet/actividad", methods=["GET"])
@requiere_auth
def verificar_actividad():
    """Verifica si hubo actividad reciente para un bus.
    El validador llama este endpoint cada 3-5 segundos para saber si debe refrescar el QR/NFC.
    Query param: bus_id (requerido), desde (timestamp ISO opcional)
    """
    bus_id = request.args.get("bus_id", type=int)
    desde = request.args.get("desde")

    if not bus_id:
        return jsonify({"exito": False, "mensaje": "bus_id es requerido"}), 400

    ultima_actividad = _actividad_reciente.get(bus_id)

    if ultima_actividad is None:
        return jsonify({"exito": True, "actividad": False})

    if desde and ultima_actividad <= desde:
        return jsonify({"exito": True, "actividad": False})

    return jsonify({
        "exito": True,
        "actividad": True,
        "timestamp": ultima_actividad,
    })


@viajes.route("/usuario/estadisticas", methods=["GET"])
@requiere_auth
def obtener_estadisticas():
    stats = bd.obtener_estadisticas(request.usuario_rut)
    if not stats:
        stats = {
            "viajes_totales": 0,
            "tramos_totales": 0,
            "viajes_mes": 0,
            "tramos_mes": 0,
            "viajes_anio": 0,
            "tramos_anio": 0,
            "ultimo_viaje_fecha": None,
        }
    return jsonify({"exito": True, "estadisticas": stats})


@viajes.route("/admin/limpieza", methods=["POST"])
@requiere_auth
def ejecutar_limpieza():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "No autorizado"}), 403

    resultado = bd.ejecutar_limpieza_general()
    bd.registrar_auditoria("LIMPIEZA_GENERAL", request.usuario_rut,
                           f"resultado={resultado}", request.remote_addr)

    return jsonify({
        "exito": True,
        "mensaje": "Limpieza ejecutada exitosamente",
        "resultado": resultado,
    })


# =====================================================
# HU7: GESTION DE DEUDA
# =====================================================

@viajes.route("/usuario/deuda", methods=["GET"])
@requiere_auth
def verificar_deuda():
    deuda = bd.verificar_deuda(request.usuario_rut)
    return jsonify({"exito": True, "deuda": deuda})


# =====================================================
# AUTO-CIERRE DE VIAJES
# =====================================================

@viajes.route("/viaje/cerrar-terminal", methods=["POST"])
@requiere_auth
def cerrar_viajes_terminal():
    """El chofer llama este endpoint cuando el bus llega al terminal de destino.
    Cierra todos los viajes activos de la ruta y aplica tarifa maxima."""
    if not bd.es_chofer(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo choferes pueden cerrar viajes al terminal"}), 403

    data = request.get_json()
    if not data or "ruta_id" not in data:
        return jsonify({"exito": False, "mensaje": "ruta_id es requerido"}), 400

    ruta_id = data["ruta_id"]

    # Precalcular tarifas diferenciadas para cada viaje activo
    viajes_activos = bd.obtener_viajes_activos_por_ruta(ruta_id)
    terminal = bd.obtener_ultimo_checkpoint_ruta(ruta_id)
    tramo_terminal = terminal["id"] if terminal else 1

    tarifas_precalculadas = {}
    for viaje in viajes_activos:
        tramo_subida = viaje.get("tramo_subida", 1)
        tarifa_completa = calcular_tarifa_diferenciada(tramo_subida, tramo_terminal, ruta_id)
        monto_ya = viaje.get("monto_cobrado_subida") or 0.0
        tarifas_precalculadas[viaje["id"]] = calcular_diferencia_bajada(tarifa_completa, monto_ya)

    resultado = bd.cerrar_viajes_llegada_terminal(ruta_id, PRECIO_TRAMO, tarifas_precalculadas)

    bd.registrar_auditoria("CERRAR_TERMINAL", request.usuario_rut,
                           f"ruta={ruta_id} cerrados={resultado['cerrados']}", request.remote_addr)

    return jsonify({
        "exito": True,
        "mensaje": f"{resultado['cerrados']} viajes cerrados al llegar al terminal",
        "resultado": resultado,
    })


@viajes.route("/viaje/autocierre", methods=["POST"])
@requiere_auth
def autocierre_viajes():
    """Cierra viajes que llevan mas de 4 horas abiertos (timeout)."""
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores"}), 403

    resultado = bd.verificar_autocierre_viajes(horas_limite=4)

    bd.registrar_auditoria("AUTO_CIERRE_VIAJES", request.usuario_rut,
                           f"cerrados={resultado['cerrados']}", request.remote_addr)

    return jsonify({
        "exito": True,
        "mensaje": f"{resultado['cerrados']} viajes cerrados por timeout",
        "resultado": resultado,
    })


@viajes.route("/simular/subida", methods=["POST"])
@requiere_auth
@limiter.limit("5/minute")
def simular_subida():
    """Endpoint de simulación: crea un viaje en_curso para un pasajero de prueba.
    Usa coordenadas del terminal de Chillán (nodo 1) por defecto.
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
    else:
        rut_pasajero = data.get("rut_pasajero", "11.111.111-1")

    bus_id = data.get("bus_id", 1)
    ruta_id = data.get("ruta_id", 1)
    direccion = data.get("direccion", "IDA")
    tramo_subida = data.get("tramo_subida", 1)  # Nodo 1 = Terminal Chillán

    # Verificar que el pasajero existe y tiene billetera
    billetera = bd.obtener_billetera(rut_pasajero)
    if not billetera:
        return jsonify({"exito": False, "mensaje": f"Pasajero no tiene billetera"}), 404

    # Verificar que no tenga un viaje activo ya
    viaje_existente = bd.obtener_viaje_activo(rut_pasajero)
    if viaje_existente:
        return jsonify({
            "exito": False,
            "mensaje": f"El pasajero ya tiene un viaje activo (ID: {viaje_existente['id']})",
        }), 409

    token_qr = f"B{bus_id}|{ruta_id}|{'I' if direccion == 'IDA' else 'V'}|T{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"

    # Coherente con el flujo real: debitar TARIFA_MINIMA en subida
    saldo_previo = bd.obtener_saldo(rut_pasajero)
    monto_subida = a_enteros(TARIFA_MINIMA)
    bd.actualizar_saldo(rut_pasajero, saldo_previo - monto_subida)
    bd.evaluar_suspension_deuda(rut_pasajero)

    viaje_id = bd.insertar_viaje(
        rut_usuario=rut_pasajero,
        id_ruta=ruta_id,
        tramo_subida=tramo_subida,
        token_qr=token_qr,
        bus_id=bus_id,
        monto_cobrado_subida=monto_subida,
    )

    bd.registrar_auditoria(
        accion="SIMULACION_SUBIDA",
        usuario_rut=request.usuario_rut,
        detalle=f"Pasajero: {rut_pasajero}, Bus: {bus_id}, Ruta: {ruta_id}, Viaje: {viaje_id}, Tramo: {tramo_subida}, Cobro inicial: {monto_subida}",
    )

    return jsonify({
        "exito": True,
        "mensaje": f"Viaje simulado creado para {rut_pasajero}. Cobro inicial ${monto_subida:.0f}",
        "viaje_id": viaje_id,
        "bus_id": bus_id,
        "ruta_id": ruta_id,
        "direccion": direccion,
        "tramo_subida": tramo_subida,
        "monto_cobrado_subida": monto_subida,
        "saldo_anterior": saldo_previo,
        "saldo_nuevo": saldo_previo - monto_subida,
    })


@viajes.route("/simular/bajada", methods=["POST"])
@requiere_auth
@limiter.limit("5/minute")
def simular_bajada():
    """Endpoint de simulación: registra bajada con tramo directo (sin GPS).
    Calcula tarifa basándose en la diferencia de tramos.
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
    else:
        rut_pasajero = data.get("rut_pasajero", request.usuario_rut)

    tramo_bajada = data.get("tramo_bajada", 400)  # Nodo 400 por defecto

    viaje = bd.obtener_viaje_activo(rut_pasajero)
    if not viaje:
        return jsonify({"exito": False, "mensaje": "No hay viaje activo"}), 404

    if viaje["estado"] != "en_curso":
        return jsonify({"exito": False, "mensaje": "Este viaje ya fue finalizado"}), 409

    # Validar dirección y progresión de nodos (doble barrera anti-fraude)
    direccion_sim = data.get("direccion")
    if direccion_sim:
        permitido, msg, _ = bd.validar_direccion_y_nodo(rut_pasajero, direccion_sim, tramo_bajada)
        if not permitido:
            return jsonify({"exito": False, "mensaje": msg}), 400

    # Calcular nodos recorridos basándose en tramos reales (sin abs — dirección importa)
    tramo_subida = viaje.get("tramo_subida", 1)
    direccion_viaje = bd.extraer_direccion_del_token(viaje.get("token_qr", ""))
    if direccion_viaje == "VUELTA":
        nodos_recorridos = tramo_subida - tramo_bajada
    else:
        nodos_recorridos = tramo_bajada - tramo_subida
    if nodos_recorridos < 1:
        nodos_recorridos = 1

    # Actualizar nodos_recorridos en el viaje antes de finalizar
    cursor = bd._conexion.cursor()
    cursor.execute(
        "UPDATE viajes SET nodos_recorridos = ? WHERE id = ?",
        (nodos_recorridos, viaje["id"])
    )
    bd._conexion.commit()

    # Tarifa real: UNIFICADA con la fórmula real (expansión de pares + zonas + enteros)
    # — la simulación replica exactamente el cobro de producción.
    tarifa_real = calcular_tarifa_diferenciada(tramo_subida, tramo_bajada, viaje.get("id_ruta") or 1)
    monto_ya = viaje.get("monto_cobrado_subida") or 0.0
    tarifa_final = calcular_diferencia_bajada(tarifa_real, monto_ya)

    saldo_anterior = bd.obtener_saldo(rut_pasajero)

    if tarifa_final > 0:
        nuevo_saldo = saldo_anterior - tarifa_final
        es_deuda = nuevo_saldo < 0
        bd.actualizar_saldo(rut_pasajero, nuevo_saldo)
    else:
        nuevo_saldo = saldo_anterior
        es_deuda = False

    bd.finalizar_viaje(
        viaje_id=viaje["id"],
        tramo_bajada=tramo_bajada,
        nodos_recorridos=nodos_recorridos,
    )

    if tarifa_final > 0:
        tarifa_id = bd.crear_tarifa(
            id_viaje=viaje["id"],
            tramos_recorridos=nodos_recorridos,
            costo_tramo=tarifa_final,
        )

        transaccion = Transaccion(
            id_tarifa=tarifa_id,
            rut_usuario=rut_pasajero,
            monto=tarifa_final,
            saldo_pendiente=nuevo_saldo,
            tipo="deuda_viaje" if es_deuda else "pago_viaje",
            datos=f"tarifa_real={tarifa_real} monto_ya_cobrado={monto_ya}",
            timestamp_dispositivo=ahora_cl().isoformat(),
            fecha_pago=ahora_cl().isoformat() if not es_deuda else None,
            fecha_deuda=ahora_cl().isoformat() if es_deuda else None,
        )
        bd.crear_transaccion(transaccion)

        # Actualizar suspensión por deuda según el nuevo saldo
        bd.evaluar_suspension_deuda(rut_pasajero)

    bd.registrar_auditoria(
        accion="SIMULACION_BAJADA",
        usuario_rut=request.usuario_rut,
        detalle=f"Pasajero: {rut_pasajero}, Viaje: {viaje['id']}, Tramo: {tramo_bajada}, Tarifa: ${tarifa_final}",
    )

    saldo_nuevo = bd.obtener_saldo(rut_pasajero)

    return jsonify({
        "exito": True,
        "mensaje": "Viaje completado (simulación)",
        "tramos_recorridos": nodos_recorridos,
        "tarifa": tarifa_final,
        "saldo_anterior": saldo_anterior,
        "saldo_nuevo": saldo_nuevo,
        "tramo_subida": viaje.get("tramo_subida"),
        "tramo_bajada": tramo_bajada,
    })


@viajes.route("/simular/tarifa", methods=["POST"])
@requiere_auth
@limiter.limit("60/minute")
def simular_tarifa_estimada():
    """Estimación de tarifa con la MISMA fórmula del cobro real
    (calcular_tarifa_diferenciada: expansión de pares + zonas + enteros).
    La usa la app pasajero en la pantalla de simulación para que la
    'Tarifa estimada' calce con el cobro y el historial.
    """
    data = request.get_json()
    if not data or "nodo_subida" not in data or "nodo_bajada" not in data:
        return jsonify({"exito": False, "mensaje": "Datos requeridos"}), 400

    try:
        nodo_subida = int(data["nodo_subida"])
        nodo_bajada = int(data["nodo_bajada"])
        ruta_id = int(data.get("ruta_id", 1))
    except (TypeError, ValueError):
        return jsonify({"exito": False, "mensaje": "nodo_subida y nodo_bajada deben ser enteros"}), 400

    tarifa = calcular_tarifa_diferenciada(nodo_subida, nodo_bajada, ruta_id)

    return jsonify({
        "exito": True,
        "mensaje": "Tarifa estimada calculada",
        "datos": {
            "tarifa": tarifa,
            "nodo_subida": nodo_subida,
            "nodo_bajada": nodo_bajada,
            "ruta_id": ruta_id,
        },
    })
