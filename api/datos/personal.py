# Personal/choferes — catálogo, presencia y alta/baja.
from models import (
    Personal,
)
from config import ahora_cl
import psycopg
from typing import Optional


class PersonalMixin:
    # PERSONAL (MER 3.0)
    # =====================================================

    def crear_personal(self, personal: Personal) -> bool:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                """INSERT INTO personal
                   (rut, nombre, email, telefono, fecha_de_registro, sexo, password_hash, jornada, rol)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    personal.rut, personal.nombre, personal.email,
                    personal.telefono, ahora_cl().isoformat(),
                    personal.sexo, personal.password_hash,
                    personal.jornada, personal.rol,
                ),
            )
            self._conexion.commit()
            return True
        except psycopg.errors.IntegrityError:
            self._conexion.rollback()
            return False

    def obtener_personal(self, rut: str) -> Optional[Personal]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM personal WHERE rut = %s", (rut,))
        fila = cursor.fetchone()
        return Personal.from_dict(dict(fila)) if fila else None

    def listar_personal_por_rol(self, rol: str) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM personal WHERE rol = %s", (rol,))
        return [Personal.from_dict(dict(f)) for f in cursor.fetchall()]

    def listar_choferes(self) -> list:
        return [p.to_dict() for p in self.listar_personal_por_rol("chofer")]
    def listar_personal_con_jornada(self) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("""
            SELECT p.rut, p.user_id, p.nombre, p.email, p.telefono,
                   p.fecha_de_registro, p.sexo, p.jornada, p.rol,
                   p.ultima_presencia, p.activo,
                   b.patente AS bus_patente,
                   j.bus_id AS bus_id_activo,
                   j.ruta_id AS ruta_id_activa,
                   j.direccion AS direccion_jornada,
                   r.nombre AS ruta_nombre,
                   r.origen AS ruta_origen,
                   r.destino AS ruta_destino
            FROM personal p
            LEFT JOIN jornadas j
                ON p.rut = j.chofer_rut AND j.fecha_fin IS NULL
            LEFT JOIN buses b ON j.bus_id = b.id
            LEFT JOIN rutas r ON j.ruta_id = r.id
            ORDER BY p.rol, p.nombre
        """)
        return [dict(f) for f in cursor.fetchall()]

    # Actualiza la ultima vez que el chofer hizo heartbeat.
    def registrar_presencia(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE personal SET ultima_presencia = %s WHERE rut = %s",
            (ahora_cl().isoformat(), rut),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    def actualizar_personal(self, rut: str, datos: dict) -> bool:
        campos_permitidos = {"nombre", "email", "telefono", "sexo", "rol"}
        campos = {k: v for k, v in datos.items() if k in campos_permitidos and v is not None}
        if not campos:
            return False
        set_clause = ", ".join(f"{k} = %s" for k in campos)
        valores = list(campos.values()) + [rut]
        cursor = self._conexion.cursor()
        cursor.execute(f"UPDATE personal SET {set_clause} WHERE rut = %s", valores)
        self._conexion.commit()
        return cursor.rowcount > 0

    # Actualiza el nombre de un pasajero (tabla usuarios).
    def actualizar_usuario_nombre(self, rut: str, nombre: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE usuarios SET nombre = %s WHERE rut = %s", (nombre, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    def actualizar_password_personal(self, rut: str, password_hash: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE personal SET password_hash = %s WHERE rut = %s", (password_hash, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    def eliminar_personal(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("DELETE FROM personal WHERE rut = %s", (rut,))
        self._conexion.commit()
        return cursor.rowcount > 0

    # Soft-delete: habilita/deshabilita personal sin borrar datos.
    def setear_activo_personal(self, rut: str, activo: int) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE personal SET activo = %s WHERE rut = %s", (activo, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    # =====================================================

