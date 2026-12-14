# Recargas â€” checkout Fintoc, webhook, pendientes y recarga de prueba.
from flask import request, jsonify
from datetime import datetime
from datos.base_datos import bd
from servicios.fintoc_service import fintoc_service
from models import EstadoPago, Recarga, Usuario
from auth import requiere_auth
from servicios.limiter_config import limiter
from config import SALDO_MINIMO_RECARGA, SALDO_MAXIMO_RECARGA, ahora_cl
from rutas.routes import api, requiere_admin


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
        # La fila de recarga la inserta crear_link_pago (o el stand-in); aquÃ­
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
        # Releer el estado real desde la BD (el handler decide la transiciÃ³n)
        recarga = bd.obtener_recarga_por_fintoc_id(payment_id) or recarga

    return jsonify({
        "exito": True,
        "estado": recarga.estado.value,
        "monto": recarga.monto,
        "fecha_confirmacion": recarga.fecha_confirmacion,
    })




# PÃ¡gina de retorno de Fintoc (success_url / cancel_url de la session).
@api.route("/recarga/retorno", methods=["GET"])
def recarga_retorno():
    ok = request.args.get("resultado") == "ok"
    titulo = "Pago procesado" if ok else "Pago cancelado"
    color = "#0a7d3c" if ok else "#b3261e"
    if ok:
        mensaje = "Tu pago estÃ¡ siendo confirmado."
        extra = """
    <p>Volviendo a la app BipWay en <strong id="s">5</strong>â€¦</p>
    <a id="btn" href="bipway://recarga-exitosa" style="display:inline-block;margin-top:16px;background:#0a7d3c;color:#fff;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:bold;">Volver ahora</a>
    <script>
      let s = 5;
      const el = document.getElementById('s');
      const t = setInterval(() => { s--; if (s <= 0) { clearInterval(t); window.location.href = 'bipway://recarga-exitosa'; } else { el.textContent = s; } }, 1000);
      document.getElementById('btn').onclick = (e) => { e.preventDefault(); clearInterval(t); window.location.href = 'bipway://recarga-exitosa'; };
    </script>"""
    else:
        mensaje = "No se completÃ³ el pago. Vuelve a la app BipWay."
        extra = """
    <a href="javascript:history.back()" style="display:inline-block;margin-top:16px;background:#b3261e;color:#fff;padding:12px 24px;border-radius:8px;text-decoration:none;font-weight:bold;">Volver</a>"""
    return (
        f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo} â€” BipWay</title>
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
    # la verificaciÃ³n).
    raw = request.get_data()
    payload = request.get_json(silent=True)
    signature = request.headers.get("Fintoc-Signature", "")

    if not payload:
        return jsonify({"exito": False, "mensaje": "Payload vacÃ­o"}), 400

    if not fintoc_service.verificar_firma(raw, signature):
        return jsonify({"exito": False, "mensaje": "Firma invÃ¡lida"}), 401

    resultado = fintoc_service.procesar_webhook(payload, signature)

    bd.registrar_auditoria("WEBHOOK_FINTOC", None,
                           f"tipo={payload.get('type', 'unknown')}", request.remote_addr)

    return jsonify(resultado)


@api.route("/recarga/historial", methods=["GET"])
@requiere_auth
def historial_recargas():
    recargas = bd.historial_recargas(request.usuario_rut)
    return jsonify({"exito": True, "recargas": recargas})


@api.route("/recarga/pendientes", methods=["GET"])
@requiere_auth
def obtener_recargas_pendientes():
    from servicios.fintoc_service import fintoc_service
    pendientes = fintoc_service.obtener_recargas_pendientes(request.usuario_rut)
    return jsonify({"exito": True, "pendientes": pendientes})


@api.route("/recarga/cancelar/<int:recarga_id>", methods=["POST"])
@requiere_auth
def cancelar_recarga_pendiente(recarga_id):
    from servicios.fintoc_service import fintoc_service
    if fintoc_service.cancelar_recarga_pendiente(recarga_id, request.usuario_rut):
        return jsonify({"exito": True, "mensaje": "Recarga cancelada"})
    return jsonify({"exito": False, "mensaje": "No se pudo cancelar la recarga"}), 400


@api.route("/admin/recargas/reintentar", methods=["POST"])
@requiere_auth
@requiere_admin
def reintentar_recargas_pendientes():
    from servicios.fintoc_service import fintoc_service
    resultado = fintoc_service.reintentar_recargas_pendientes()

    bd.registrar_auditoria("STANDIN_RETRY_MANUAL", request.usuario_rut,
                           f"resultado={resultado}", request.remote_addr)

    return jsonify({
        "exito": True,
        "mensaje": f"{resultado['procesadas']} recargas reintentadas",
        "resultado": resultado,
    })


# Endpoint de test para acreditar saldo sin Fintoc.
# Solo para desarrollo y pruebas locales.
@api.route("/recarga/test", methods=["POST"])
@requiere_auth
@limiter.limit("10/minute")
def recarga_test():
    data = request.get_json()
    if not data or "monto" not in data:
        return jsonify({"exito": False, "mensaje": "monto es requerido"}), 400

    try:
        monto = float(data["monto"])
    except (ValueError, TypeError):
        return jsonify({"exito": False, "mensaje": "monto debe ser un nÃºmero"}), 400
    if monto < SALDO_MINIMO_RECARGA:
        return jsonify({"exito": False, "mensaje": "Monto mÃ­nimo: $1.000"}), 400
    if monto > SALDO_MAXIMO_RECARGA:
        maximo_txt = f"{int(SALDO_MAXIMO_RECARGA):,}".replace(",", ".")
        return jsonify({"exito": False, "mensaje": f"Monto mÃ¡ximo: ${maximo_txt}"}), 400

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
        detalle=f"Monto: ${monto}. Saldo: ${saldo_anterior} â†’ ${saldo_nuevo}",
    )

    return jsonify({
        "exito": True,
        "mensaje": f"Recarga de test exitosa: +${monto}",
        "saldo_anterior": saldo_anterior,
        "saldo_nuevo": saldo_nuevo,
        "monto": monto,
    })





