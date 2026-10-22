from flask import Blueprint, request, jsonify, send_file
from datetime import datetime, timedelta
from io import BytesIO
import re

from base_datos import bd
from auth import requiere_auth
from config import ahora_cl

reportes = Blueprint("reportes", __name__)

# Validación de querystring: falla temprana (defensa en profundidad). Los valores
# igual van como parámetros `?` a SQLite, pero un formato estricto evita basura.
_RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_ANIO = re.compile(r"^\d{4}$")


def _fecha_query(param: str, defecto: str) -> str | None:
    """Valor del querystring: defecto si no viene; None si el formato o la fecha no son válidos."""
    valor = request.args.get(param)
    if valor is None:
        return defecto
    if not _RE_FECHA.match(valor):
        return None
    try:
        datetime.strptime(valor, "%Y-%m-%d")  # fecha real de calendario (mes 13 / día 99 → None)
    except ValueError:
        return None
    return valor


def _anio_query(param: str, defecto: str) -> str | None:
    """Igual que _fecha_query pero exige AAAA."""
    valor = request.args.get(param)
    if valor is None:
        return defecto
    return valor if _RE_ANIO.match(valor) else None


def _obtener_datos_reporte(fecha_inicio: str, fecha_fin: str) -> dict:
    cursor = bd._conexion.cursor()

    # Total viajes completados en el rango
    cursor.execute(
        """SELECT COUNT(*) as total_viajes,
                  COALESCE(SUM(CASE WHEN t.costo_tramo IS NOT NULL THEN t.costo_tramo ELSE 0 END), 0)
                    + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos_totales,
                  COUNT(DISTINCT v.rut_usuario) as pasajeros_unicos
           FROM viajes v
           LEFT JOIN tarifa t ON t.id_viaje = v.id
           WHERE v.estado = 'completado'
             AND v.fecha_hora_inicio >= ?
             AND v.fecha_hora_inicio <= ?""",
        (fecha_inicio, fecha_fin + "T23:59:59"),
    )
    totales = dict(cursor.fetchone())

    # Viajes por dia
    cursor.execute(
        """SELECT DATE(v.fecha_hora_inicio) as dia,
                  COUNT(*) as viajes,
                  COALESCE(SUM(CASE WHEN t.costo_tramo IS NOT NULL THEN t.costo_tramo ELSE 0 END), 0)
                    + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos
           FROM viajes v
           LEFT JOIN tarifa t ON t.id_viaje = v.id
           WHERE v.estado = 'completado'
             AND v.fecha_hora_inicio >= ?
             AND v.fecha_hora_inicio <= ?
           GROUP BY DATE(v.fecha_hora_inicio)
           ORDER BY dia""",
        (fecha_inicio, fecha_fin + "T23:59:59"),
    )
    por_dia = [dict(f) for f in cursor.fetchall()]

    # Viajes por ruta
    cursor.execute(
        """SELECT r.nombre as ruta,
                  COUNT(*) as viajes,
                  COALESCE(SUM(CASE WHEN t.costo_tramo IS NOT NULL THEN t.costo_tramo ELSE 0 END), 0)
                    + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos
           FROM viajes v
           LEFT JOIN tarifa t ON t.id_viaje = v.id
           LEFT JOIN rutas r ON r.id = v.id_ruta
           WHERE v.estado = 'completado'
             AND v.fecha_hora_inicio >= ?
             AND v.fecha_hora_inicio <= ?
           GROUP BY v.id_ruta
           ORDER BY viajes DESC""",
        (fecha_inicio, fecha_fin + "T23:59:59"),
    )
    por_ruta = [dict(f) for f in cursor.fetchall()]

    # Recargas en el rango
    cursor.execute(
        """SELECT COUNT(*) as total_recargas,
                  COALESCE(SUM(monto), 0) as monto_recargas
           FROM recarga
           WHERE estado = 'aprobado'
             AND timestamp >= ?
             AND timestamp <= ?""",
        (fecha_inicio, fecha_fin + "T23:59:59"),
    )
    recargas = dict(cursor.fetchone())

    # Viajes en curso (no finalizados)
    cursor.execute(
        """SELECT COUNT(*) as viajes_en_curso
           FROM viajes
           WHERE estado = 'en_curso'""",
    )
    en_curso = dict(cursor.fetchone())

    return {
        "periodo": {
            "inicio": fecha_inicio,
            "fin": fecha_fin,
        },
        "totales": {
            "viajes_completados": totales["total_viajes"],
            "ingresos_totales": totales["ingresos_totales"],
            "pasajeros_unicos": totales["pasajeros_unicos"],
            "viajes_en_curso": en_curso["viajes_en_curso"],
        },
        "recargas": {
            "total_recargas": recargas["total_recargas"],
            "monto_total": recargas["monto_recargas"],
        },
        "por_dia": por_dia,
        "por_ruta": por_ruta,
        "generado_en": ahora_cl().isoformat(),
    }


@reportes.route("/reportes/diario", methods=["GET"])
@requiere_auth
def reporte_diario_json():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores pueden generar reportes"}), 403

    fecha_inicio = _fecha_query("inicio", ahora_cl().strftime("%Y-%m-%d"))
    fecha_fin = _fecha_query("fin", ahora_cl().strftime("%Y-%m-%d"))
    if fecha_inicio is None or fecha_fin is None:
        return jsonify({"exito": False, "mensaje": "Fecha inválida (usar YYYY-MM-DD)"}), 400

    datos = _obtener_datos_reporte(fecha_inicio, fecha_fin)

    bd.registrar_auditoria("REPORTE_GENERADO", request.usuario_rut,
                           f"periodo={fecha_inicio} a {fecha_fin}", request.remote_addr)

    return jsonify({"exito": True, "reporte": datos})


@reportes.route("/reportes/diario/pdf", methods=["GET"])
@requiere_auth
def reporte_diario_pdf():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores pueden generar reportes"}), 403

    fecha_inicio = _fecha_query("inicio", ahora_cl().strftime("%Y-%m-%d"))
    fecha_fin = _fecha_query("fin", ahora_cl().strftime("%Y-%m-%d"))
    if fecha_inicio is None or fecha_fin is None:
        return jsonify({"exito": False, "mensaje": "Fecha inválida (usar YYYY-MM-DD)"}), 400

    datos = _obtener_datos_reporte(fecha_inicio, fecha_fin)

    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Titulo
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 12, "BipWay - Reporte Operativo", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(4)

    # Periodo
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Periodo: {fecha_inicio} a {fecha_fin}", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.cell(0, 8, f"Generado: {datos['generado_en'][:19]}", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(8)

    # Resumen
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "Resumen General", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(52, 152, 219)
    pdf.set_line_width(0.5)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(4)

    pdf.set_font("Helvetica", "", 11)
    totales = datos["totales"]
    recargas = datos["recargas"]

    items = [
        ("Viajes completados", str(totales["viajes_completados"])),
        ("Viajes en curso", str(totales["viajes_en_curso"])),
        ("Pasajeros unicos", str(totales["pasajeros_unicos"])),
        ("Ingresos totales", f"${totales['ingresos_totales']:,.0f} CLP"),
        ("Total recargas", str(recargas["total_recargas"])),
        ("Monto recargas", f"${recargas['monto_total']:,.0f} CLP"),
    ]

    for label, value in items:
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(70, 8, label + ":")
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 8, value, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(6)

    # Tabla por dia
    if datos["por_dia"]:
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, "Detalle por Dia", new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(52, 152, 219)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(4)

        # Header
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_fill_color(52, 152, 219)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(60, 8, "Fecha", border=1, fill=True, align="C")
        pdf.cell(50, 8, "Viajes", border=1, fill=True, align="C")
        pdf.cell(60, 8, "Ingresos (CLP)", border=1, fill=True, align="C")
        pdf.ln()

        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "", 10)
        for dia in datos["por_dia"]:
            pdf.cell(60, 7, str(dia["dia"]), border=1, align="C")
            pdf.cell(50, 7, str(dia["viajes"]), border=1, align="C")
            pdf.cell(60, 7, f"${dia['ingresos']:,.0f}", border=1, align="C")
            pdf.ln()

        pdf.ln(6)

    # Tabla por ruta
    if datos["por_ruta"]:
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, "Detalle por Ruta", new_x="LMARGIN", new_y="NEXT")
        pdf.set_draw_color(52, 152, 219)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(4)

        pdf.set_font("Helvetica", "B", 10)
        pdf.set_fill_color(52, 152, 219)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(70, 8, "Ruta", border=1, fill=True, align="C")
        pdf.cell(40, 8, "Viajes", border=1, fill=True, align="C")
        pdf.cell(60, 8, "Ingresos (CLP)", border=1, fill=True, align="C")
        pdf.ln()

        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "", 10)
        for ruta in datos["por_ruta"]:
            nombre = ruta["ruta"] or "Sin ruta"
            pdf.cell(70, 7, nombre[:35], border=1, align="C")
            pdf.cell(40, 7, str(ruta["viajes"]), border=1, align="C")
            pdf.cell(60, 7, f"${ruta['ingresos']:,.0f}", border=1, align="C")
            pdf.ln()

    # Footer
    pdf.ln(10)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(128, 128, 128)
    pdf.cell(0, 8, "BipWay - Sistema de Gestion de Pagos para Transporte Interurbano", align="C")

    # Generar PDF en memoria
    pdf_buffer = BytesIO()
    pdf.output(pdf_buffer)
    pdf_buffer.seek(0)

    bd.registrar_auditoria("REPORTE_PDF_GENERADO", request.usuario_rut,
                           f"periodo={fecha_inicio} a {fecha_fin}", request.remote_addr)

    filename = f"bipway_reporte_{fecha_inicio}_{fecha_fin}.pdf"

    return send_file(
        pdf_buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@reportes.route("/reportes/zonas", methods=["GET"])
@requiere_auth
def reporte_zonas():
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores pueden generar reportes"}), 403

    from config import ZONAS_REFERENCIA

    fecha_inicio = _fecha_query("inicio", ahora_cl().strftime("%Y-%m-%d"))
    fecha_fin = _fecha_query("fin", ahora_cl().strftime("%Y-%m-%d"))
    if fecha_inicio is None or fecha_fin is None:
        return jsonify({"exito": False, "mensaje": "Fecha inválida (usar YYYY-MM-DD)"}), 400

    zonas = bd.estadisticas_por_zona(fecha_inicio, fecha_fin, ZONAS_REFERENCIA)
    rutas_populares = bd.rutas_populares(fecha_inicio, fecha_fin, ZONAS_REFERENCIA)

    bd.registrar_auditoria("REPORTE_ZONAS", request.usuario_rut,
                           f"periodo={fecha_inicio} a {fecha_fin}", request.remote_addr)

    return jsonify({
        "exito": True,
        "reporte": {
            "periodo": {"inicio": fecha_inicio, "fin": fecha_fin},
            "zonas": zonas,
            "rutas_populares": rutas_populares,
            "generado_en": ahora_cl().isoformat(),
        },
    })


# =====================================================
# REPORTES DE RECAUDACION POR BUS
# =====================================================

@reportes.route("/reportes/diario/bus", methods=["GET"])
@requiere_auth
def reporte_diario_por_bus():
    """Recaudación diaria desglosada por bus. Filtro opcional: bus_id."""
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores"}), 403

    fecha_inicio = _fecha_query("inicio", ahora_cl().strftime("%Y-%m-%d"))
    fecha_fin = _fecha_query("fin", ahora_cl().strftime("%Y-%m-%d"))
    if fecha_inicio is None or fecha_fin is None:
        return jsonify({"exito": False, "mensaje": "Fecha inválida (usar YYYY-MM-DD)"}), 400
    bus_id = request.args.get("bus_id", type=int)

    datos = bd.recaudacion_diaria_por_bus(fecha_inicio, fecha_fin, bus_id)

    bd.registrar_auditoria("REPORTE_DIARIO_BUS", request.usuario_rut,
                           f"periodo={fecha_inicio} a {fecha_fin} bus={bus_id}", request.remote_addr)

    return jsonify({
        "exito": True,
        "reporte": {
            "periodo": {"inicio": fecha_inicio, "fin": fecha_fin},
            "datos": datos,
            "generado_en": ahora_cl().isoformat(),
        },
    })


@reportes.route("/reportes/mensual/bus", methods=["GET"])
@requiere_auth
def reporte_mensual_por_bus():
    """Recaudación mensual desglosada por bus para un año."""
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores"}), 403

    anio = _anio_query("anio", ahora_cl().strftime("%Y"))
    bus_id = request.args.get("bus_id", type=int)
    if anio is None:
        return jsonify({"exito": False, "mensaje": "Año inválido (usar AAAA)"}), 400

    datos = bd.recaudacion_mensual_por_bus(anio, bus_id)

    bd.registrar_auditoria("REPORTE_MENSUAL_BUS", request.usuario_rut,
                           f"anio={anio} bus={bus_id}", request.remote_addr)

    return jsonify({
        "exito": True,
        "reporte": {
            "anio": anio,
            "datos": datos,
            "generado_en": ahora_cl().isoformat(),
        },
    })


@reportes.route("/reportes/anual/bus", methods=["GET"])
@requiere_auth
def reporte_anual_por_bus():
    """Recaudación anual desglosada por bus en un rango de años."""
    if not bd.es_admin(request.usuario_rut):
        return jsonify({"exito": False, "mensaje": "Solo administradores"}), 403

    anio_inicio = _anio_query("inicio", ahora_cl().strftime("%Y"))
    anio_fin = _anio_query("fin", ahora_cl().strftime("%Y"))
    bus_id = request.args.get("bus_id", type=int)
    if anio_inicio is None or anio_fin is None:
        return jsonify({"exito": False, "mensaje": "Año inválido (usar AAAA)"}), 400

    datos = bd.recaudacion_anual_por_bus(anio_inicio, anio_fin, bus_id)

    bd.registrar_auditoria("REPORTE_ANUAL_BUS", request.usuario_rut,
                           f"periodo={anio_inicio} a {anio_fin} bus={bus_id}", request.remote_addr)

    return jsonify({
        "exito": True,
        "reporte": {
            "periodo": {"inicio": anio_inicio, "fin": anio_fin},
            "datos": datos,
            "generado_en": ahora_cl().isoformat(),
        },
    })
