# Auditoría, estadísticas, limpieza y reportes de recaudación por bus.
import logging

logger = logging.getLogger("bipway.audit")
from config import ahora_cl
from typing import Optional


class ReportesMixin:
    # AUDITORIA (auxiliar)
    # =====================================================

    def registrar_auditoria(self, accion: str, usuario_rut: str = None,
                            detalle: str = None, ip_address: str = None):
        cursor = self._conexion.cursor()
        cursor.execute(
            """INSERT INTO audit_log (timestamp, usuario_rut, accion, detalle, ip_address)
               VALUES (%s, %s, %s, %s, %s)""",
            (ahora_cl().isoformat(), usuario_rut, accion, detalle, ip_address),
        )
        self._conexion.commit()
        logger.info(f"[AUDIT] {accion} | user={usuario_rut} | {detalle}")

    # =====================================================
    # ESTADISTICAS (auxiliar)
    # =====================================================

    def actualizar_estadisticas(self, usuario_rut: str, tramos: int):
        ahora = ahora_cl()
        mes_actual = ahora.month
        anio_actual = ahora.year

        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM estadisticas_usuario WHERE usuario_rut = %s", (usuario_rut,))
        fila = cursor.fetchone()

        if fila:
            stats = dict(fila)
            if stats['mes_actual'] != mes_actual or stats['anio_actual'] != anio_actual:
                cursor.execute(
                    """UPDATE estadisticas_usuario SET
                       viajes_totales = viajes_totales + 1,
                       tramos_totales = tramos_totales + %s,
                       viajes_mes = 1,
                       tramos_mes = %s,
                       viajes_anio = viajes_anio + 1,
                       tramos_anio = tramos_anio + %s,
                       ultimo_viaje_fecha = %s,
                       mes_actual = %s,
                       anio_actual = %s
                       WHERE usuario_rut = %s""",
                    (tramos, tramos, tramos, ahora.isoformat(), mes_actual, anio_actual, usuario_rut)
                )
            else:
                cursor.execute(
                    """UPDATE estadisticas_usuario SET
                       viajes_totales = viajes_totales + 1,
                       tramos_totales = tramos_totales + %s,
                       viajes_mes = viajes_mes + 1,
                       tramos_mes = tramos_mes + %s,
                       ultimo_viaje_fecha = %s
                       WHERE usuario_rut = %s""",
                    (tramos, tramos, ahora.isoformat(), usuario_rut)
                )
        else:
            cursor.execute(
                """INSERT INTO estadisticas_usuario
                   (usuario_rut, viajes_totales, tramos_totales, viajes_mes, tramos_mes,
                    viajes_anio, tramos_anio, ultimo_viaje_fecha, mes_actual, anio_actual)
                   VALUES (%s, 1, %s, 1, %s, 1, %s, %s, %s, %s)""",
                (usuario_rut, tramos, tramos, tramos, ahora.isoformat(), mes_actual, anio_actual)
            )
        self._conexion.commit()

    def obtener_estadisticas(self, usuario_rut: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM estadisticas_usuario WHERE usuario_rut = %s", (usuario_rut,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    # =====================================================
    # ESTADISTICAS POR ZONA (reportes)
    # =====================================================

    def obtener_zona_de_tramo(self, tramo: int, zonas: list) -> str:
        for zona in zonas:
            if zona["inicio"] <= tramo <= zona["fin"]:
                return zona["nombre"]
        return "Desconocida"

    def estadisticas_por_zona(self, fecha_inicio: str, fecha_fin: str, zonas: list) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT tramo_subida, tramo_bajada, COUNT(*) as viajes
               FROM viajes
               WHERE estado = 'completado'
                 AND fecha_hora_inicio >= %s
                 AND fecha_hora_inicio <= %s
               GROUP BY tramo_subida, tramo_bajada""",
            (fecha_inicio, fecha_fin + "T23:59:59"),
        )
        filas = cursor.fetchall()

        zona_stats = {}
        for zona in zonas:
            zona_stats[zona["nombre"]] = {
                "nombre": zona["nombre"],
                "tipo": zona["tipo"],
                "viajes_origen": 0,
                "viajes_destino": 0,
                "viajes_totales": 0,
            }

        for fila in filas:
            tramo_sub = fila["tramo_subida"]
            tramo_baj = fila["tramo_bajada"]
            viajes = fila["viajes"]

            zona_origen = self.obtener_zona_de_tramo(tramo_sub, zonas)
            zona_destino = self.obtener_zona_de_tramo(tramo_baj, zonas)

            if zona_origen in zona_stats:
                zona_stats[zona_origen]["viajes_origen"] += viajes
                zona_stats[zona_origen]["viajes_totales"] += viajes

            if zona_destino in zona_stats:
                zona_stats[zona_destino]["viajes_destino"] += viajes
                zona_stats[zona_destino]["viajes_totales"] += viajes

        return list(zona_stats.values())

    def rutas_populares(self, fecha_inicio: str, fecha_fin: str, zonas: list, limite: int = 10) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT tramo_subida, tramo_bajada, COUNT(*) as viajes
               FROM viajes
               WHERE estado = 'completado'
                 AND fecha_hora_inicio >= %s
                 AND fecha_hora_inicio <= %s
               GROUP BY tramo_subida, tramo_bajada
               ORDER BY viajes DESC
               LIMIT %s""",
            (fecha_inicio, fecha_fin + "T23:59:59", limite),
        )
        filas = cursor.fetchall()

        rutas = []
        for fila in filas:
            zona_origen = self.obtener_zona_de_tramo(fila["tramo_subida"], zonas)
            zona_destino = self.obtener_zona_de_tramo(fila["tramo_bajada"], zonas)
            rutas.append({
                "origen": zona_origen,
                "destino": zona_destino,
                "tramo_subida": fila["tramo_subida"],
                "tramo_bajada": fila["tramo_bajada"],
                "viajes": fila["viajes"],
            })

        return rutas

    # =====================================================
    # LIMPIEZA
    # =====================================================

    def limpiar_auditoria_antigua(self, dias: int = 90):
        cursor = self._conexion.cursor()
        cursor.execute(
            "DELETE FROM audit_log WHERE NULLIF(timestamp, '')::timestamptz < NOW() + (%s)::interval",
            (f'-{dias} days',)
        )
        self._conexion.commit()
        return cursor.rowcount

    def limpiar_transacciones_sincronizadas(self):
        cursor = self._conexion.cursor()
        cursor.execute("DELETE FROM transaccion WHERE sincronizado = 1")
        self._conexion.commit()
        return cursor.rowcount

    def limpiar_transacciones_antiguas(self, horas: int = 24):
        cursor = self._conexion.cursor()
        cursor.execute(
            "DELETE FROM transaccion WHERE NULLIF(timestamp_dispositivo, '')::timestamptz < NOW() + (%s)::interval",
            (f'-{horas} hours',)
        )
        self._conexion.commit()
        return cursor.rowcount

    def ejecutar_limpieza_general(self):
        auditoria = self.limpiar_auditoria_antigua(90)
        sync = self.limpiar_transacciones_sincronizadas()
        antiguas = self.limpiar_transacciones_antiguas(24)
        self.verificar_autocierre_jornadas()
        return {
            "auditoria_eliminada": auditoria,
            "sync_eliminadas": sync,
            "antiguas_eliminadas": antiguas
        }

    def cerrar(self):
        if self._conexion:
            self._conexion.close()
            self._conexion = None
            BaseDatos._instancia = None

    # =====================================================
    # REPORTES DE RECAUDACION POR BUS
    # =====================================================

    # Consulta base de recaudación por bus: `expresion` es la columna de fecha
    # (alias dia/mes/anio), `filtro` el WHERE de fechas y `params` sus valores.
    def _recaudacion_por_bus(self, expresion: str, alias: str, filtro: str, params: list, bus_id: int = None) -> list:
        cursor = self._conexion.cursor()
        query = f"""
            SELECT {expresion} as {alias},
                   v.bus_id, b.patente,
                   COUNT(*) as viajes,
                   COALESCE(SUM(t.costo_tramo), 0) + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos
            FROM viajes v
            LEFT JOIN tarifa t ON t.id_viaje = v.id
            JOIN buses b ON b.id = v.bus_id
            WHERE v.estado = 'completado'
              AND {filtro}
              AND v.bus_id IS NOT NULL
        """
        if bus_id is not None:
            query += " AND v.bus_id = %s"
            params.append(bus_id)
        query += f" GROUP BY {alias}, v.bus_id, b.patente ORDER BY {alias}, v.bus_id"
        cursor.execute(query, params)
        return [dict(f) for f in cursor.fetchall()]

    # Recaudación diaria agrupada por bus. Si bus_id se provee, filtra solo ese bus.
    def recaudacion_diaria_por_bus(self, fecha_inicio: str, fecha_fin: str, bus_id: int = None) -> list:
        return self._recaudacion_por_bus(
            "DATE(v.fecha_hora_inicio)", "dia",
            "v.fecha_hora_inicio >= %s AND v.fecha_hora_inicio <= %s",
            [fecha_inicio, fecha_fin + "T23:59:59"], bus_id,
        )

    # Recaudación mensual agrupada por bus para un año dado.
    def recaudacion_mensual_por_bus(self, anio: str, bus_id: int = None) -> list:
        return self._recaudacion_por_bus(
            "TO_CHAR(v.fecha_hora_inicio::timestamp, 'YYYY-MM')", "mes",
            "TO_CHAR(v.fecha_hora_inicio::timestamp, 'YYYY') = %s",
            [anio], bus_id,
        )

    # Recaudación anual agrupada por bus en un rango de años.
    def recaudacion_anual_por_bus(self, anio_inicio: str, anio_fin: str, bus_id: int = None) -> list:
        return self._recaudacion_por_bus(
            "TO_CHAR(v.fecha_hora_inicio::timestamp, 'YYYY')", "anio",
            "TO_CHAR(v.fecha_hora_inicio::timestamp, 'YYYY') BETWEEN %s AND %s",
            [anio_inicio, anio_fin], bus_id,
        )

