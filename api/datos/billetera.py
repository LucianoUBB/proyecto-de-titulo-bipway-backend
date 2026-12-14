# Billetera y recargas — saldo atómico, deuda/suspensión, sesiones multi-device.
from models import (
    EstadoPago,
    Recarga,
    Billetera,
)
from config import ahora_cl, LIMITE_DEUDA
import psycopg
from typing import Optional


class BilleteraMixin:
    # BILLETERA (MER 3.0)
    # =====================================================

    def crear_billetera(self, rut_usuario: str, saldo_inicial: float = 0.0) -> Optional[int]:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) RETURNING id",
                (rut_usuario, saldo_inicial),
            )
            _nuevo_id = cursor.fetchone()[0]
            self._conexion.commit()
            return _nuevo_id
        except psycopg.errors.IntegrityError:
            self._conexion.rollback()
            return None

    def obtener_billetera(self, rut_usuario: str) -> Optional[Billetera]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM billetera WHERE rut_usuario = %s", (rut_usuario,))
        fila = cursor.fetchone()
        return Billetera.from_dict(dict(fila)) if fila else None

    def obtener_billetera_por_id(self, billetera_id: int) -> Optional[Billetera]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM billetera WHERE id = %s", (billetera_id,))
        fila = cursor.fetchone()
        return Billetera.from_dict(dict(fila)) if fila else None

    def actualizar_saldo(self, rut_usuario: str, nuevo_saldo: float) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE billetera SET saldo = %s WHERE rut_usuario = %s", (nuevo_saldo, rut_usuario))
        self._conexion.commit()
        return cursor.rowcount > 0

    # Acredita/debita saldo de forma ATÓMICA (auditoría A3):
    # un solo UPDATE evita lost updates entre hilos (webhook + retry + auto-cierre).
    def incrementar_saldo(self, rut_usuario: str, monto: float) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE billetera SET saldo = saldo + %s WHERE rut_usuario = %s",
            (monto, rut_usuario),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    def obtener_saldo(self, rut_usuario: str) -> float:
        billetera = self.obtener_billetera(rut_usuario)
        return billetera.saldo if billetera else 0.0

    # Crea la billetera si falta (usuarios antiguos o creados sin pasar
    # por el registro normal). Auto-sanación antes de cobrar.
    def asegurar_billetera(self, rut_usuario: str) -> None:
        if not self.obtener_billetera(rut_usuario):
            self.crear_billetera(rut_usuario, 0.0)

    # Actualiza el session_id activo de un usuario. Echa al dispositivo anterior.
    def actualizar_session_id(self, rut: str, session_id: str | None, tabla: str = "usuarios") -> bool:
        if tabla not in ("usuarios", "personal"):
            raise ValueError(f"Tabla no permitida: {tabla}")
        cursor = self._conexion.cursor()
        cursor.execute(f"UPDATE {tabla} SET session_id = %s WHERE rut = %s", (session_id, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    def obtener_session_id(self, rut: str, tabla: str = "usuarios") -> str | None:
        if tabla not in ("usuarios", "personal"):
            raise ValueError(f"Tabla no permitida: {tabla}")
        cursor = self._conexion.cursor()
        cursor.execute(f"SELECT session_id FROM {tabla} WHERE rut = %s", (rut,))
        fila = cursor.fetchone()
        return fila["session_id"] if fila else None

    def verificar_deuda(self, rut_usuario: str) -> dict:
        saldo = self.obtener_saldo(rut_usuario)
        tiene_deuda = saldo < 0
        return {
            "tiene_deuda": tiene_deuda,
            "saldo_actual": saldo,
            "monto_deuda": abs(saldo) if tiene_deuda else 0.0,
            "suspension_deuda": self._obtener_suspension_deuda(rut_usuario),
        }

    def _obtener_suspension_deuda(self, rut_usuario: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT suspension_deuda FROM billetera WHERE rut_usuario = %s", (rut_usuario,))
        fila = cursor.fetchone()
        return bool(fila and fila["suspension_deuda"])

    # Actualiza el flag de suspensión según el saldo actual.
    # - Si el saldo cae bajo -LIMITE_DEUDA → suspender.
    def evaluar_suspension_deuda(self, rut_usuario: str):
        saldo = self.obtener_saldo(rut_usuario)
        if saldo < -LIMITE_DEUDA:
            nuevo = 1
        elif saldo >= 0:
            nuevo = 0
        else:
            return  # entre -LIMITE y 0: no cambia el flag actual
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE billetera SET suspension_deuda = %s WHERE rut_usuario = %s",
            (nuevo, rut_usuario),
        )
        self._conexion.commit()

    def obtener_usuarios_baneados(self) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("""
            SELECT u.user_id FROM billetera b
            JOIN usuarios u ON b.rut_usuario = u.rut
            WHERE b.suspension_deuda = 1 AND u.user_id IS NOT NULL
        """)
        return [{"id": row["user_id"]} for row in cursor.fetchall()]

    # =====================================================
    # RECARGA (MER 3.0)
    # =====================================================

    def insertar_recarga(self, recarga: Recarga) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
             """INSERT INTO recarga
               (id_billetera, monto, fintoc_payment_id, link_pago, estado, timestamp, fecha_confirmacion)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                recarga.id_billetera, recarga.monto, recarga.fintoc_payment_id,
                recarga.link_pago, recarga.estado.value, recarga.timestamp,
                recarga.fecha_confirmacion or None,
            ),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id
    def cambiar_estado_recarga_condicional(
        self,
        fintoc_payment_id: str,
        nuevo_estado: EstadoPago,
        estados_origen: tuple = ("pendiente", "procesando"),
    ) -> bool:
        placeholders = ", ".join(["%s"] * len(estados_origen))
        cursor = self._conexion.cursor()
        cursor.execute(
            f"""UPDATE recarga
                SET estado = %s, fecha_confirmacion = %s
                WHERE fintoc_payment_id = %s AND estado IN ({placeholders})""",
            (
                nuevo_estado.value,
                str(ahora_cl()),
                fintoc_payment_id,
                *[e.value if isinstance(e, EstadoPago) else e for e in estados_origen],
            ),
        )
        self._conexion.commit()
        return cursor.rowcount == 1

    def obtener_recarga_por_fintoc_id(self, fintoc_payment_id: str) -> Optional[Recarga]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM recarga WHERE fintoc_payment_id = %s", (fintoc_payment_id,))
        fila = cursor.fetchone()
        return Recarga.from_dict(dict(fila)) if fila else None

    def historial_recargas(self, rut_usuario: str) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT r.* FROM recarga r
               JOIN billetera b ON r.id_billetera = b.id
               WHERE b.rut_usuario = %s
               ORDER BY r.timestamp DESC""",
            (rut_usuario,),
        )
        return [Recarga.from_dict(dict(f)).to_dict() for f in cursor.fetchall()]

    # =====================================================

