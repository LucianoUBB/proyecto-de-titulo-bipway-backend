# Admin de buses â€” CRUD de patentes y activaciÃ³n.
from flask import request, jsonify
from datos.base_datos import bd
from auth import requiere_auth
from servicios.limiter_config import limiter
from patentes_vehiculares_chile import validar_patente, limpiar_patente
from servicios.patente_dv import dv_patente_ok, formato_instructivo
from rutas.routes import api, requiere_admin


# Valida patente de bus: formato (libreria) o instructivo, y DV calculable. Retorna (ok, patente_limpia).
def _validar_patente_bus(patente: str):
    p = limpiar_patente(patente or "")
    if not p:
        return False, ""
    # INSTRUCTIVO MANDA (decision 2026-10-20): la libreria complementa â€”
    # rechaza JB4521/BCDF01 que el instructivo valida; acepta XI1234 que el instructivo rechaza.
    if not (validar_patente(p) or formato_instructivo(p)):
        return False, ""
    if not dv_patente_ok(p):  # corta pares de letras fuera del instructivo (p.ej. XI1234)
        return False, ""
    return True, p


@api.route("/admin/buses", methods=["GET"])
@requiere_auth
@requiere_admin
def admin_listar_buses():
    return jsonify({"exito": True, "buses": bd.listar_buses_todos()}), 200


@api.route("/admin/buses", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
@requiere_admin
def admin_crear_bus():
    data = request.get_json()
    if not data or not isinstance(data.get("patente"), str):
        return jsonify({"exito": False, "mensaje": "Patente requerida"}), 400

    ok, patente = _validar_patente_bus(data["patente"])
    if not ok:
        return jsonify({"exito": False, "mensaje": "Patente invÃ¡lida"}), 400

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
@requiere_admin
def admin_actualizar_bus(bus_id):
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
            return jsonify({"exito": False, "mensaje": "Patente invÃ¡lida"}), 400
        ok, patente_limpia = _validar_patente_bus(patente)
        if not ok:
            return jsonify({"exito": False, "mensaje": "Patente invÃ¡lida"}), 400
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




# Shared de activar/desactivar bus (soft-delete). Solo admin.
def _cambiar_activo_bus(bus_id: int, activo: int, accion: str) -> tuple:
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

