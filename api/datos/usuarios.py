# Usuarios — cuentas, verificación por email, resolución de user_id y bloqueo brute-force.
from models import (
    Usuario,
)
from config import ahora_cl
import psycopg
import time
from typing import Optional


class UsuariosMixin:
    # USUARIOS
    # =====================================================

    def obtener_usuario(self, rut: str) -> Optional[Usuario]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE rut = %s", (rut,))
        fila = cursor.fetchone()
        return Usuario.from_dict(dict(fila)) if fila else None

    def crear_usuario(self, usuario: Usuario) -> bool:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                """INSERT INTO usuarios
                   (rut, nombre, email, telefono, fecha_de_registro,
                    fecha_nacimiento, sexo, password_hash, tipo_usuario, activo, verificado,
                    email_verificacion_token, email_verificacion_expira)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    usuario.rut, usuario.nombre, usuario.email,
                    usuario.telefono, ahora_cl().isoformat(),
                    usuario.fecha_nacimiento or None, usuario.sexo,
                    usuario.password_hash, usuario.tipo_usuario, 1,
                    getattr(usuario, 'verificado', 0),
                    getattr(usuario, 'email_verificacion_token', None),
                    getattr(usuario, 'email_verificacion_expira', None),
                ),
            )
            self._conexion.commit()
            return True
        except psycopg.errors.IntegrityError:
            self._conexion.rollback()
            return False

    def obtener_usuario_por_rut(self, rut: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE rut = %s", (rut,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def actualizar_password(self, rut: str, nuevo_hash: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE usuarios SET password_hash = %s WHERE rut = %s", (nuevo_hash, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    # ---- Verificacion de email ----

    def setear_token_verificacion(self, rut: str, token: str, expira: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE usuarios SET email_verificacion_token = %s, email_verificacion_expira = %s WHERE rut = %s",
            (token, expira, rut),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    def verificar_usuario_por_token(self, token: str) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT rut FROM usuarios
               WHERE email_verificacion_token = %s
               AND email_verificacion_expira > TO_CHAR(NOW() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')""",
            (token,),
        )
        fila = cursor.fetchone()
        if not fila:
            return None
        rut = fila["rut"]
        cursor.execute(
            "UPDATE usuarios SET verificado = 1, email_verificacion_token = NULL, email_verificacion_expira = NULL WHERE rut = %s",
            (rut,),
        )
        self._conexion.commit()
        return rut

    def esta_verificado(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT verificado FROM usuarios WHERE rut = %s", (rut,))
        fila = cursor.fetchone()
        return bool(fila and fila["verificado"])

    def esta_verificado_por_email(self, email: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT verificado FROM usuarios WHERE email = %s", (email,))
        fila = cursor.fetchone()
        return bool(fila and fila["verificado"])

    def reactivar_por_token(self, token: str) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT rut FROM usuarios
               WHERE email_verificacion_token = %s
               AND email_verificacion_expira > TO_CHAR(NOW() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')""",
            (token,),
        )
        fila = cursor.fetchone()
        if not fila:
            return None
        rut = fila["rut"]
        cursor.execute(
            "UPDATE usuarios SET activo = 1, email_verificacion_token = NULL, email_verificacion_expira = NULL WHERE rut = %s",
            (rut,),
        )
        self._conexion.commit()
        return rut

    # ---- Recuperación de contraseña ----

    # Guarda el token de recuperación con expiración (mismo formato UTC que verificación).
    def setear_token_recuperacion(self, rut: str, token: str, expira: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE usuarios SET password_reset_token = %s, password_reset_expira = %s WHERE rut = %s",
            (token, expira, rut),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    # Rut y nombre por correo (flujo de recuperación; la ruta responde genérico).
    def obtener_rut_nombre_por_email(self, email: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT rut, nombre FROM usuarios WHERE email = %s", (email,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    # Restablece la contraseña si el token es válido y no venció; limpia el token.
    # Devuelve el rut o None (token inválido o expirado).
    def restablecer_password_con_token(self, token: str, password_hash: str) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute(
            """UPDATE usuarios
               SET password_hash = %s,
                   password_reset_token = NULL,
                   password_reset_expira = NULL
               WHERE password_reset_token = %s
               AND password_reset_expira > TO_CHAR(NOW() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')
               RETURNING rut""",
            (password_hash, token),
        )
        fila = cursor.fetchone()
        self._conexion.commit()
        return fila["rut"] if fila else None

    def suspender_cuenta(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE usuarios SET activo = 0 WHERE rut = %s", (rut,))
        self._conexion.commit()
        return cursor.rowcount > 0

    def es_chofer(self, rut: str) -> bool:
        u = self.obtener_usuario_por_rut(rut)
        if u and u.get("tipo_usuario") == "chofer":
            return True
        p = self.obtener_personal(rut)
        return p is not None and p.rol == "chofer"

    def es_admin(self, rut: str) -> bool:
        u = self.obtener_usuario_por_rut(rut)
        if u and u.get("tipo_usuario") == "admin":
            return True
        p = self.obtener_personal(rut)
        return p is not None and p.rol == "admin"

    # =====================================================
    # USER ID RESOLUTION
    # =====================================================

    def obtener_rut_por_id(self, user_id: int, incluir_personal: bool = True) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT rut FROM usuarios WHERE user_id = %s", (user_id,))
        fila = cursor.fetchone()
        if fila:
            return fila["rut"]
        if not incluir_personal:
            return None
        cursor.execute("SELECT rut FROM personal WHERE user_id = %s", (user_id,))
        fila = cursor.fetchone()
        return fila["rut"] if fila else None

    # =====================================================
    # LOGIN ATTEMPTS (brute-force protection, persistente)
    # =====================================================

    MAX_LOGIN_ATTEMPTS = 5
    LOCKOUT_SECONDS = 300  # 5 minutos

    # Ejecuta una consulta tolerando transacciones abortadas: si la conexión
    # quedó envenenada por un fallo previo (la comparten los hilos de Flask y
    # los threads de fondo), hace rollback y reintenta una vez. Si el reintento
    # falla, limpia de nuevo y propaga el error original.
    def _ejecutar_recuperando(self, sql, params=None):
        try:
            cursor = self._conexion.cursor()
            cursor.execute(sql, params)
            return cursor
        except psycopg.Error:
            self._conexion.rollback()
        try:
            cursor = self._conexion.cursor()
            cursor.execute(sql, params)
            return cursor
        except psycopg.Error:
            self._conexion.rollback()
            raise

    # Retorna True si el identificador (rut o IP) está bloqueado.
    def check_brute_force(self, identifier: str) -> bool:
        now = time.time()
        cursor = self._ejecutar_recuperando(
            "SELECT attempts, locked_until FROM login_attempts WHERE identifier = %s",
            (identifier,),
        )
        fila = cursor.fetchone()
        if not fila:
            return False
        if fila["locked_until"] and now < fila["locked_until"]:
            return True
        # Si ya pasó el tiempo de bloqueo, resetear
        if fila["locked_until"] and now >= fila["locked_until"]:
            self._ejecutar_recuperando(
                "UPDATE login_attempts SET attempts = 0, locked_until = NULL WHERE identifier = %s",
                (identifier,),
            )
            self._conexion.commit()
        return False

    # Registra un intento fallido. Bloquea tras MAX_LOGIN_ATTEMPTS.
    # Usa un upsert atómico: dos hilos a la vez no pueden generar una
    # clave duplicada que aborte la transacción compartida.
    def record_failed_attempt(self, identifier: str):
        now = time.time()
        self._ejecutar_recuperando(
            """INSERT INTO login_attempts (identifier, attempts, last_attempt_at)
               VALUES (%s, 1, %s)
               ON CONFLICT (identifier) DO UPDATE
               SET attempts = login_attempts.attempts + 1,
                   last_attempt_at = EXCLUDED.last_attempt_at""",
            (identifier, now),
        )
        fila = self._ejecutar_recuperando(
            "SELECT attempts FROM login_attempts WHERE identifier = %s",
            (identifier,),
        ).fetchone()
        self._conexion.commit()
        if fila and fila["attempts"] >= self.MAX_LOGIN_ATTEMPTS:
            self._ejecutar_recuperando(
                "UPDATE login_attempts SET locked_until = %s WHERE identifier = %s",
                (now + self.LOCKOUT_SECONDS, identifier),
            )
            self._conexion.commit()

    # Limpia intentos fallidos tras login exitoso.
    def clear_login_attempts(self, identifier: str):
        self._ejecutar_recuperando(
            "DELETE FROM login_attempts WHERE identifier = %s",
            (identifier,),
        )
        self._conexion.commit()

    # =====================================================

