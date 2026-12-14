# Tarifas y transacciones — cálculo por tramos y registro de cobros con control de duplicados.
import logging

logger = logging.getLogger("bipway.audit")
from models import (
    Tarifa,
    Transaccion,
)
from typing import Optional


class TarifasMixin:
    def crear_tarifa(self, id_viaje: int, tramos_recorridos: int, costo_tramo: float) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
             """INSERT INTO tarifa (id_viaje, tramos_recorridos, costo_tramo)
               VALUES (%s, %s, %s) RETURNING id""",
            (id_viaje, tramos_recorridos, costo_tramo),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id

    def obtener_tarifa_por_viaje(self, id_viaje: int) -> Optional[Tarifa]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM tarifa WHERE id_viaje = %s", (id_viaje,))
        fila = cursor.fetchone()
        return Tarifa.from_dict(dict(fila)) if fila else None

    # =====================================================
    # TRANSACCION (MER 3.0)
    # =====================================================

    def verificar_transaccion_duplicada(self, rut_usuario: str, id_viaje: int) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT COUNT(*) FROM transaccion t
               JOIN tarifa ta ON t.id_tarifa = ta.id
               WHERE t.rut_usuario = %s AND ta.id_viaje = %s""",
            (rut_usuario, id_viaje),
        )
        return cursor.fetchone()[0] > 0

    def verificar_transaccion_por_timestamp(self, rut_usuario: str, timestamp: str, ventana_segundos: int = 5) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT COUNT(*) FROM transaccion
               WHERE rut_usuario = %s
               AND ABS(EXTRACT(EPOCH FROM timestamp_dispositivo::timestamp) - EXTRACT(EPOCH FROM %s::timestamp)) < %s""",
            (rut_usuario, timestamp, ventana_segundos),
        )
        return cursor.fetchone()[0] > 0

    def crear_transaccion(self, transaccion: Transaccion) -> int:
        if transaccion.id_tarifa and transaccion.id_tarifa > 0:
            viaje_id = self._obtener_viaje_id_por_tarifa(transaccion.id_tarifa)
            if viaje_id and self.verificar_transaccion_duplicada(transaccion.rut_usuario, viaje_id):
                logger.warning(f"[DUPLICADO] Transaccion ya existe para usuario {transaccion.rut_usuario} viaje {viaje_id}")
                return -1

        if transaccion.timestamp_dispositivo:
            if self.verificar_transaccion_por_timestamp(transaccion.rut_usuario, transaccion.timestamp_dispositivo):
                logger.warning(f"[DUPLICADO] Transaccion con timestamp similar para usuario {transaccion.rut_usuario}")
                return -1

        cursor = self._conexion.cursor()
        cursor.execute(
             """INSERT INTO transaccion
               (id_tarifa, rut_usuario, monto, saldo_pendiente, tipo, datos,
                timestamp_dispositivo, fecha_pago, fecha_deuda, sincronizado, fecha_sincronizacion)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                transaccion.id_tarifa, transaccion.rut_usuario,
                transaccion.monto, transaccion.saldo_pendiente,
                transaccion.tipo, transaccion.datos,
                transaccion.timestamp_dispositivo, transaccion.fecha_pago or None,
                transaccion.fecha_deuda or None, transaccion.sincronizado,
                transaccion.fecha_sincronizacion or None,
            ),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id

    def _obtener_viaje_id_por_tarifa(self, tarifa_id: int) -> Optional[int]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT id_viaje FROM tarifa WHERE id = %s", (tarifa_id,))
        fila = cursor.fetchone()
        return fila[0] if fila else None

    # =====================================================
    # JORNADAS (auxiliar)
    # =====================================================

