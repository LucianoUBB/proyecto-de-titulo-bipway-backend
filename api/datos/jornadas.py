# Jornadas del chofer — inicio/cierre, estado y recaudación por jornada.
from config import ahora_cl
from datetime import datetime
from typing import Optional


class JornadasMixin:
    def iniciar_jornada(self, chofer_rut: str, bus_id: int, ruta_id: int = None,
                        direccion: str = "IDA") -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            "INSERT INTO jornadas (chofer_rut, bus_id, ruta_id, direccion, fecha_inicio) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (chofer_rut, bus_id, ruta_id, direccion, ahora_cl().isoformat()),
        )
        _nuevo_id = cursor.fetchone()[0]
        cursor.execute("UPDATE personal SET jornada = '1' WHERE rut = %s", (chofer_rut,))
        self._conexion.commit()
        return _nuevo_id

    def cerrar_jornada(self, jornada_id: int, recaudacion: float, viajes: int) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT chofer_rut FROM jornadas WHERE id = %s", (jornada_id,))
        fila = cursor.fetchone()
        cursor.execute(
            "UPDATE jornadas SET fecha_fin = %s, recaudacion_total = %s, viajes_totales = %s WHERE id = %s",
            (ahora_cl().isoformat(), recaudacion, viajes, jornada_id),
        )
        if fila:
            cursor.execute("UPDATE personal SET jornada = '0' WHERE rut = %s", (fila["chofer_rut"],))
        self._conexion.commit()
        return cursor.rowcount > 0

    def jornada_activa(self, chofer_rut: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM jornadas WHERE chofer_rut = %s AND fecha_fin IS NULL ORDER BY id DESC LIMIT 1",
            (chofer_rut,),
        )
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def contar_viajes_jornada(self, chofer_rut: str) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT COUNT(*) FROM viajes v
               JOIN jornadas j ON v.bus_id = j.bus_id
               WHERE j.chofer_rut = %s AND j.fecha_fin IS NULL AND v.estado = 'completado'
               AND v.fecha_hora_inicio >= j.fecha_inicio
               AND v.bus_id IS NOT NULL""",
            (chofer_rut,),
        )
        return cursor.fetchone()[0]

    def recaudacion_jornada(self, chofer_rut: str) -> float:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT COALESCE(SUM(t.costo_tramo), 0) + COALESCE(SUM(v.monto_cobrado_subida), 0)
               FROM viajes v
               LEFT JOIN tarifa t ON t.id_viaje = v.id
               JOIN jornadas j ON v.bus_id = j.bus_id
               WHERE j.chofer_rut = %s AND j.fecha_fin IS NULL AND v.estado = 'completado'
               AND v.fecha_hora_inicio >= j.fecha_inicio
               AND v.bus_id IS NOT NULL""",
            (chofer_rut,),
        )
        return cursor.fetchone()[0]

    def verificar_autocierre_jornadas(self):
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM jornadas WHERE fecha_fin IS NULL")
        jornadas_abiertas = cursor.fetchall()

        for jornada in jornadas_abiertas:
            inicio = datetime.fromisoformat(jornada['fecha_inicio'])
            horas_transcurridas = (ahora_cl() - inicio).total_seconds() / 3600

            if horas_transcurridas > 12:
                recaudacion = self.recaudacion_jornada(jornada['chofer_rut'])
                viajes = self.contar_viajes_jornada(jornada['chofer_rut'])
                self.cerrar_jornada(jornada['id'], recaudacion, viajes)
                self.registrar_auditoria(
                    accion="AUTO_CIERRE_JORNADA",
                    usuario_rut=jornada['chofer_rut'],
                    detalle=f"Auto-cierre por timeout ({horas_transcurridas:.1f} horas)"
                )

    # =====================================================

