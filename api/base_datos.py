import sqlite3
import logging
import time
from datetime import datetime
from typing import Optional

from config import DATABASE_PATH, ahora_cl, LIMITE_DEUDA, a_enteros
from models import (
    EstadoPago, Recarga, Usuario, Billetera, Personal,
    Bus, Ruta, Recorrido, ViajeUsuario, Tarifa, Transaccion,
)

logger = logging.getLogger("bipway.audit")


class BaseDatos:
    _instancia = None
    _conexion = None

    def __new__(cls):
        if cls._instancia is None:
            cls._instancia = super().__new__(cls)
        return cls._instancia

    def __init__(self):
        if self._conexion is None:
            self._conexion = sqlite3.connect(DATABASE_PATH, check_same_thread=False, timeout=30)
            self._conexion.row_factory = sqlite3.Row
            self._conexion.execute("PRAGMA journal_mode=WAL")
            self._crear_tablas()

    def _crear_tablas(self):
        cursor = self._conexion.cursor()

        # --- USUARIO (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS usuarios (
                rut TEXT PRIMARY KEY,
                user_id INTEGER,
                nombre TEXT NOT NULL,
                email TEXT,
                telefono TEXT,
                fecha_de_registro TEXT,
                fecha_nacimiento TEXT,
                sexo TEXT,
                password_hash TEXT,
                tipo_usuario TEXT NOT NULL DEFAULT 'pasajero',
                activo INTEGER DEFAULT 1
            )
        """)

        # Migracion: agregar user_id si la tabla ya existia sin esa columna
        cursor.execute("PRAGMA table_info(usuarios)")
        columnas_usuarios = [col["name"] for col in cursor.fetchall()]
        if "user_id" not in columnas_usuarios:
            cursor.execute("ALTER TABLE usuarios ADD COLUMN user_id INTEGER")
            cursor.execute("SELECT rut FROM usuarios ORDER BY rowid")
            for i, fila in enumerate(cursor.fetchall(), 1):
                cursor.execute("UPDATE usuarios SET user_id = ? WHERE rut = ?", (i, fila[0]))
        # Crear indice unico en user_id
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_usuarios_user_id ON usuarios(user_id)")

        # Migracion: campos de verificacion de email
        cursor.execute("PRAGMA table_info(usuarios)")
        columnas_usuarios = [col["name"] for col in cursor.fetchall()]
        if "verificado" not in columnas_usuarios:
            cursor.execute("ALTER TABLE usuarios ADD COLUMN verificado INTEGER DEFAULT 0")
        if "email_verificacion_token" not in columnas_usuarios:
            cursor.execute("ALTER TABLE usuarios ADD COLUMN email_verificacion_token TEXT")
        if "email_verificacion_expira" not in columnas_usuarios:
            cursor.execute("ALTER TABLE usuarios ADD COLUMN email_verificacion_expira TEXT")

        # Migracion: session_id multi-device (login nuevo echa al anterior)
        if "session_id" not in columnas_usuarios:
            cursor.execute("ALTER TABLE usuarios ADD COLUMN session_id TEXT")

        # --- BILLETERA (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS billetera (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rut_usuario TEXT NOT NULL UNIQUE,
                saldo REAL DEFAULT 0.0,
                FOREIGN KEY (rut_usuario) REFERENCES usuarios(rut)
            )
        """)

        # --- RECARGA (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recarga (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_billetera INTEGER NOT NULL,
                monto REAL NOT NULL,
                fintoc_payment_id TEXT,
                link_pago TEXT,
                estado TEXT DEFAULT 'pendiente',
                timestamp TEXT NOT NULL,
                fecha_confirmacion TEXT,
                FOREIGN KEY (id_billetera) REFERENCES billetera(id)
            )
        """)

        # --- PERSONAL (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS personal (
                rut TEXT PRIMARY KEY,
                user_id INTEGER,
                nombre TEXT NOT NULL,
                email TEXT,
                telefono TEXT,
                fecha_de_registro TEXT,
                sexo TEXT,
                password_hash TEXT,
                jornada TEXT,
                rol TEXT NOT NULL DEFAULT 'chofer',
                ultima_presencia TEXT,
                session_id TEXT,
                activo INTEGER DEFAULT 1
            )
        """)

        # Migracion: agregar user_id si la tabla ya existia sin esa columna
        cursor.execute("PRAGMA table_info(personal)")
        columnas_personal = [col["name"] for col in cursor.fetchall()]
        if "user_id" not in columnas_personal:
            cursor.execute("ALTER TABLE personal ADD COLUMN user_id INTEGER")
            cursor.execute("SELECT rut FROM personal ORDER BY rowid")
            for i, fila in enumerate(cursor.fetchall(), 1):
                cursor.execute("UPDATE personal SET user_id = ? WHERE rut = ?", (i, fila[0]))
        # Crear indice unico en user_id
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_personal_user_id ON personal(user_id)")
        # Migracion: presencia de choferes (heartbeat para panel admin)
        if "ultima_presencia" not in columnas_personal:
            cursor.execute("ALTER TABLE personal ADD COLUMN ultima_presencia TEXT")
        # Migracion: session_id multi-device (choferes)
        if "session_id" not in columnas_personal:
            cursor.execute("ALTER TABLE personal ADD COLUMN session_id TEXT")
        # Migracion: soft-delete de choferes (deshabilitar en vez de eliminar)
        if "activo" not in columnas_personal:
            cursor.execute("ALTER TABLE personal ADD COLUMN activo INTEGER DEFAULT 1")

        # --- BUS (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS buses (
                id INTEGER PRIMARY KEY,
                patente TEXT NOT NULL,
                activo INTEGER DEFAULT 1,
                pasajeros INTEGER DEFAULT 0
            )
        """)

        # --- RUTA (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS rutas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                origen TEXT,
                destino TEXT,
                tarifa_maxima REAL DEFAULT 0.0,
                km_total REAL DEFAULT 0.0,
                punto_medio INTEGER DEFAULT 0,
                version INTEGER DEFAULT 1,
                activa INTEGER DEFAULT 1
            )
        """)

        # --- RECORRIDO (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recorrido (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_ruta INTEGER NOT NULL,
                id_bus INTEGER NOT NULL,
                id_personal TEXT NOT NULL,
                fecha_recorrido TEXT NOT NULL,
                hora_recorrido TEXT NOT NULL,
                FOREIGN KEY (id_ruta) REFERENCES rutas(id),
                FOREIGN KEY (id_bus) REFERENCES buses(id),
                FOREIGN KEY (id_personal) REFERENCES personal(rut)
            )
        """)

        # --- VIAJE_USUARIO (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS viajes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rut_usuario TEXT NOT NULL,
                id_ruta INTEGER,
                fecha_hora_inicio TEXT NOT NULL,
                fecha_hora_fin TEXT,
                tramo_subida INTEGER NOT NULL,
                tramo_bajada INTEGER,
                token_qr TEXT,
                edad_usuario INTEGER DEFAULT 0,
                sexo_usuario TEXT DEFAULT '',
                estado TEXT DEFAULT 'en_curso',
                nodos_recorridos INTEGER DEFAULT 1,
                monto_cobrado_subida REAL DEFAULT 0.0,
                FOREIGN KEY (rut_usuario) REFERENCES usuarios(rut),
                FOREIGN KEY (id_ruta) REFERENCES rutas(id)
            )
        """)

        # Migracion: agregar nodos_recorridos si la tabla ya existia sin esa columna
        cursor.execute("PRAGMA table_info(viajes)")
        columnas = [col["name"] for col in cursor.fetchall()]
        if "nodos_recorridos" not in columnas:
            cursor.execute("ALTER TABLE viajes ADD COLUMN nodos_recorridos INTEGER DEFAULT 1")

        # Migracion: agregar bus_id para asociar viajes a buses especificos
        if "bus_id" not in columnas:
            cursor.execute("ALTER TABLE viajes ADD COLUMN bus_id INTEGER DEFAULT NULL")

        # Migracion: monto cobrado en subida (tarifa minima al abordar)
        if "monto_cobrado_subida" not in columnas:
            cursor.execute("ALTER TABLE viajes ADD COLUMN monto_cobrado_subida REAL DEFAULT 0.0")

        # --- MIGRACIÓN: contador_deudas en billetera (deprecated, columna histórica) ---
        try:
            cursor.execute("ALTER TABLE billetera ADD COLUMN contador_deudas INTEGER DEFAULT 0")
        except Exception:
            pass  # Columna ya existe

        # --- MIGRACIÓN: suspension_deuda (tope de deuda 12.000) ---
        try:
            cursor.execute("ALTER TABLE billetera ADD COLUMN suspension_deuda INTEGER DEFAULT 0")
        except Exception:
            pass  # Columna ya existe
        # Backfill: usuarios que ya exceden el tope quedan suspendidos
        cursor.execute(
            "UPDATE billetera SET suspension_deuda = 1 WHERE COALESCE(saldo, 0) < ? AND COALESCE(suspension_deuda, 0) = 0",
            (-LIMITE_DEUDA,),
        )

        # --- TARIFA (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tarifa (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_viaje INTEGER NOT NULL UNIQUE,
                tramos_recorridos INTEGER DEFAULT 0,
                costo_tramo REAL DEFAULT 0.0,
                FOREIGN KEY (id_viaje) REFERENCES viajes(id)
            )
        """)

        # --- TRANSACCION (MER 3.0) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transaccion (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                id_tarifa INTEGER,
                rut_usuario TEXT NOT NULL,
                monto REAL NOT NULL,
                saldo_pendiente REAL DEFAULT 0.0,
                tipo TEXT NOT NULL,
                datos TEXT,
                timestamp_dispositivo TEXT NOT NULL,
                fecha_pago TEXT,
                fecha_deuda TEXT,
                sincronizado INTEGER DEFAULT 0,
                fecha_sincronizacion TEXT,
                FOREIGN KEY (id_tarifa) REFERENCES tarifa(id),
                FOREIGN KEY (rut_usuario) REFERENCES usuarios(rut)
            )
        """)

        # --- CHECKPOINTS (auxiliar, no en MER) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                id INTEGER PRIMARY KEY,
                ruta_id INTEGER NOT NULL,
                nombre TEXT,
                latitud REAL NOT NULL,
                longitud REAL NOT NULL,
                orden INTEGER,
                tipo TEXT DEFAULT 'abierto',
                FOREIGN KEY (ruta_id) REFERENCES rutas(id)
            )
        """)

        # --- JORNADAS (auxiliar, no en MER) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS jornadas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chofer_rut TEXT NOT NULL,
                bus_id INTEGER NOT NULL,
                ruta_id INTEGER,
                direccion TEXT,
                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT,
                recaudacion_total REAL DEFAULT 0.0,
                viajes_totales INTEGER DEFAULT 0,
                FOREIGN KEY (chofer_rut) REFERENCES personal(rut),
                FOREIGN KEY (bus_id) REFERENCES buses(id),
                FOREIGN KEY (ruta_id) REFERENCES rutas(id)
            )
        """)
        # Migracion: sentido de la jornada (IDA/VUELTA) para panel admin
        cursor.execute("PRAGMA table_info(jornadas)")
        columnas_jornadas = [col["name"] for col in cursor.fetchall()]
        if "direccion" not in columnas_jornadas:
            cursor.execute("ALTER TABLE jornadas ADD COLUMN direccion TEXT")

        # --- AUDIT_LOG (auxiliar, no en MER) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                usuario_rut TEXT,
                accion TEXT NOT NULL,
                detalle TEXT,
                ip_address TEXT
            )
        """)

        # --- ESTADISTICAS_USUARIO (auxiliar, no en MER) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS estadisticas_usuario (
                usuario_rut TEXT PRIMARY KEY,
                viajes_totales INTEGER DEFAULT 0,
                tramos_totales INTEGER DEFAULT 0,
                viajes_mes INTEGER DEFAULT 0,
                tramos_mes INTEGER DEFAULT 0,
                viajes_anio INTEGER DEFAULT 0,
                tramos_anio INTEGER DEFAULT 0,
                ultimo_viaje_fecha TEXT,
                mes_actual INTEGER DEFAULT 0,
                anio_actual INTEGER DEFAULT 0,
                FOREIGN KEY (usuario_rut) REFERENCES usuarios(rut)
            )
        """)

        # --- LOGIN_ATTEMPTS (brute-force protection, persistente) ---
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                identifier TEXT PRIMARY KEY,
                attempts INTEGER DEFAULT 0,
                locked_until REAL DEFAULT NULL,
                last_attempt_at REAL DEFAULT NULL
            )
        """)
        # Limpiar registros expirados al iniciar
        cursor.execute("""
            DELETE FROM login_attempts
            WHERE locked_until IS NOT NULL AND locked_until < ?
        """, (time.time(),))
        self._conexion.commit()

    # =====================================================
    # USUARIOS
    # =====================================================

    def obtener_usuario(self, rut: str) -> Optional[Usuario]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE rut = ?", (rut,))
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
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    usuario.rut, usuario.nombre, usuario.email,
                    usuario.telefono, ahora_cl().isoformat(),
                    usuario.fecha_nacimiento, usuario.sexo,
                    usuario.password_hash, usuario.tipo_usuario, 1,
                    getattr(usuario, 'verificado', 0),
                    getattr(usuario, 'email_verificacion_token', None),
                    getattr(usuario, 'email_verificacion_expira', None),
                ),
            )
            self._conexion.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def obtener_usuario_por_rut(self, rut: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE rut = ?", (rut,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def actualizar_password(self, rut: str, nuevo_hash: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE usuarios SET password_hash = ? WHERE rut = ?", (nuevo_hash, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    # ---- Verificacion de email ----

    def setear_token_verificacion(self, rut: str, token: str, expira: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE usuarios SET email_verificacion_token = ?, email_verificacion_expira = ? WHERE rut = ?",
            (token, expira, rut),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    def verificar_usuario_por_token(self, token: str) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT rut FROM usuarios
               WHERE email_verificacion_token = ?
               AND email_verificacion_expira > datetime('now')""",
            (token,),
        )
        fila = cursor.fetchone()
        if not fila:
            return None
        rut = fila["rut"]
        cursor.execute(
            "UPDATE usuarios SET verificado = 1, email_verificacion_token = NULL, email_verificacion_expira = NULL WHERE rut = ?",
            (rut,),
        )
        self._conexion.commit()
        return rut

    def esta_verificado(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT verificado FROM usuarios WHERE rut = ?", (rut,))
        fila = cursor.fetchone()
        return bool(fila and fila["verificado"])

    def esta_verificado_por_email(self, email: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT verificado FROM usuarios WHERE email = ?", (email,))
        fila = cursor.fetchone()
        return bool(fila and fila["verificado"])

    def reactivar_por_token(self, token: str) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT rut FROM usuarios
               WHERE email_verificacion_token = ?
               AND email_verificacion_expira > datetime('now')""",
            (token,),
        )
        fila = cursor.fetchone()
        if not fila:
            return None
        rut = fila["rut"]
        cursor.execute(
            "UPDATE usuarios SET activo = 1, email_verificacion_token = NULL, email_verificacion_expira = NULL WHERE rut = ?",
            (rut,),
        )
        self._conexion.commit()
        return rut

    def suspender_cuenta(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE usuarios SET activo = 0 WHERE rut = ?", (rut,))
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

    def obtener_usuario_por_id(self, user_id: int) -> Optional[Usuario]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM usuarios WHERE user_id = ?", (user_id,))
        fila = cursor.fetchone()
        if fila:
            return Usuario.from_dict(dict(fila))
        cursor.execute("SELECT * FROM personal WHERE user_id = ?", (user_id,))
        fila = cursor.fetchone()
        if fila:
            return Usuario(
                user_id=fila["user_id"],
                rut=fila["rut"],
                nombre=fila["nombre"],
                email=fila["email"],
                telefono=fila["telefono"],
                sexo=fila["sexo"],
                password_hash=fila["password_hash"],
                tipo_usuario=fila["rol"],
                activo=1,
            )
        return None

    def obtener_rut_por_id(self, user_id: int) -> Optional[str]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT rut FROM usuarios WHERE user_id = ?", (user_id,))
        fila = cursor.fetchone()
        if fila:
            return fila["rut"]
        cursor.execute("SELECT rut FROM personal WHERE user_id = ?", (user_id,))
        fila = cursor.fetchone()
        return fila["rut"] if fila else None

    def obtener_id_por_rut(self, rut: str) -> Optional[int]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT user_id FROM usuarios WHERE rut = ?", (rut,))
        fila = cursor.fetchone()
        if fila:
            return fila["user_id"]
        cursor.execute("SELECT user_id FROM personal WHERE rut = ?", (rut,))
        fila = cursor.fetchone()
        return fila["user_id"] if fila else None

    def obtener_saldo_por_id(self, user_id: int) -> float:
        rut = self.obtener_rut_por_id(user_id)
        return self.obtener_saldo(rut) if rut else 0.0

    # =====================================================
    # LOGIN ATTEMPTS (brute-force protection, persistente)
    # =====================================================

    MAX_LOGIN_ATTEMPTS = 5
    LOCKOUT_SECONDS = 300  # 5 minutos

    def check_brute_force(self, identifier: str) -> bool:
        """Retorna True si el identificador (rut o IP) está bloqueado."""
        cursor = self._conexion.cursor()
        now = time.time()
        cursor.execute(
            "SELECT attempts, locked_until FROM login_attempts WHERE identifier = ?",
            (identifier,)
        )
        fila = cursor.fetchone()
        if not fila:
            return False
        if fila["locked_until"] and now < fila["locked_until"]:
            return True
        # Si ya pasó el tiempo de bloqueo, resetear
        if fila["locked_until"] and now >= fila["locked_until"]:
            cursor.execute(
                "UPDATE login_attempts SET attempts = 0, locked_until = NULL WHERE identifier = ?",
                (identifier,)
            )
            self._conexion.commit()
        return False

    def record_failed_attempt(self, identifier: str):
        """Registra un intento fallido. Bloquea tras MAX_LOGIN_ATTEMPTS."""
        cursor = self._conexion.cursor()
        now = time.time()
        cursor.execute(
            "SELECT attempts FROM login_attempts WHERE identifier = ?",
            (identifier,)
        )
        fila = cursor.fetchone()
        if fila:
            new_attempts = fila["attempts"] + 1
            locked_until = None
            if new_attempts >= self.MAX_LOGIN_ATTEMPTS:
                locked_until = now + self.LOCKOUT_SECONDS
            cursor.execute(
                "UPDATE login_attempts SET attempts = ?, locked_until = ?, last_attempt_at = ? WHERE identifier = ?",
                (new_attempts, locked_until, now, identifier)
            )
        else:
            cursor.execute(
                "INSERT INTO login_attempts (identifier, attempts, last_attempt_at) VALUES (?, 1, ?)",
                (identifier, now)
            )
        self._conexion.commit()

    def clear_login_attempts(self, identifier: str):
        """Limpia intentos fallidos tras login exitoso."""
        cursor = self._conexion.cursor()
        cursor.execute("DELETE FROM login_attempts WHERE identifier = ?", (identifier,))
        self._conexion.commit()

    # =====================================================
    # BILLETERA (MER 3.0)
    # =====================================================

    def crear_billetera(self, rut_usuario: str, saldo_inicial: float = 0.0) -> Optional[int]:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                "INSERT INTO billetera (rut_usuario, saldo) VALUES (?, ?)",
                (rut_usuario, saldo_inicial),
            )
            self._conexion.commit()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None

    def obtener_billetera(self, rut_usuario: str) -> Optional[Billetera]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM billetera WHERE rut_usuario = ?", (rut_usuario,))
        fila = cursor.fetchone()
        return Billetera.from_dict(dict(fila)) if fila else None

    def obtener_billetera_por_id(self, billetera_id: int) -> Optional[Billetera]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM billetera WHERE id = ?", (billetera_id,))
        fila = cursor.fetchone()
        return Billetera.from_dict(dict(fila)) if fila else None

    def actualizar_saldo(self, rut_usuario: str, nuevo_saldo: float) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE billetera SET saldo = ? WHERE rut_usuario = ?", (nuevo_saldo, rut_usuario))
        self._conexion.commit()
        return cursor.rowcount > 0

    def incrementar_saldo(self, rut_usuario: str, monto: float) -> bool:
        billetera = self.obtener_billetera(rut_usuario)
        if not billetera:
            return False
        return self.actualizar_saldo(rut_usuario, billetera.saldo + monto)

    def obtener_saldo(self, rut_usuario: str) -> float:
        billetera = self.obtener_billetera(rut_usuario)
        return billetera.saldo if billetera else 0.0

    def actualizar_session_id(self, rut: str, session_id: str | None, tabla: str = "usuarios") -> bool:
        """Actualiza el session_id activo de un usuario. Echa al dispositivo anterior."""
        if tabla not in ("usuarios", "personal"):
            raise ValueError(f"Tabla no permitida: {tabla}")
        cursor = self._conexion.cursor()
        cursor.execute(f"UPDATE {tabla} SET session_id = ? WHERE rut = ?", (session_id, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    def obtener_session_id(self, rut: str, tabla: str = "usuarios") -> str | None:
        if tabla not in ("usuarios", "personal"):
            raise ValueError(f"Tabla no permitida: {tabla}")
        cursor = self._conexion.cursor()
        cursor.execute(f"SELECT session_id FROM {tabla} WHERE rut = ?", (rut,))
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
        cursor.execute("SELECT suspension_deuda FROM billetera WHERE rut_usuario = ?", (rut_usuario,))
        fila = cursor.fetchone()
        return bool(fila and fila["suspension_deuda"])

    def evaluar_suspension_deuda(self, rut_usuario: str):
        """Actualiza el flag de suspensión según el saldo actual.

        - Si el saldo cae bajo -LIMITE_DEUDA → suspender.
        - Si el saldo llega a >= 0 (deuda pagada en su totalidad) → reactivar.
        - Bajar de 12.000 sin llegar a 0 NO reactiva.
        """
        saldo = self.obtener_saldo(rut_usuario)
        if saldo < -LIMITE_DEUDA:
            nuevo = 1
        elif saldo >= 0:
            nuevo = 0
        else:
            return  # entre -LIMITE y 0: no cambia el flag actual
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE billetera SET suspension_deuda = ? WHERE rut_usuario = ?",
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
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                recarga.id_billetera, recarga.monto, recarga.fintoc_payment_id,
                recarga.link_pago, recarga.estado.value, recarga.timestamp,
                recarga.fecha_confirmacion,
            ),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def actualizar_estado_recarga(self, fintoc_payment_id: str, estado: EstadoPago) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE recarga SET estado = ?, fecha_confirmacion = ? WHERE fintoc_payment_id = ?",
            (estado.value, str(ahora_cl()), fintoc_payment_id),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    def cambiar_estado_recarga_condicional(
        self,
        fintoc_payment_id: str,
        nuevo_estado: EstadoPago,
        estados_origen: tuple = ("pendiente", "procesando"),
    ) -> bool:
        """UPDATE condicional: solo transiciona desde estados_origen.
        Devuelve True solo si esta llamada cambió el estado (rowcount == 1);
        así dos webhooks concurrentes no pueden acreditar el mismo pago dos veces."""
        placeholders = ",".join("?" * len(estados_origen))
        cursor = self._conexion.cursor()
        cursor.execute(
            f"""UPDATE recarga
                SET estado = ?, fecha_confirmacion = ?
                WHERE fintoc_payment_id = ? AND estado IN ({placeholders})""",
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
        cursor.execute("SELECT * FROM recarga WHERE fintoc_payment_id = ?", (fintoc_payment_id,))
        fila = cursor.fetchone()
        return Recarga.from_dict(dict(fila)) if fila else None

    def historial_recargas(self, rut_usuario: str) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT r.* FROM recarga r
               JOIN billetera b ON r.id_billetera = b.id
               WHERE b.rut_usuario = ?
               ORDER BY r.timestamp DESC""",
            (rut_usuario,),
        )
        return [Recarga.from_dict(dict(f)).to_dict() for f in cursor.fetchall()]

    # =====================================================
    # PERSONAL (MER 3.0)
    # =====================================================

    def crear_personal(self, personal: Personal) -> bool:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                """INSERT INTO personal
                   (rut, nombre, email, telefono, fecha_de_registro, sexo, password_hash, jornada, rol)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    personal.rut, personal.nombre, personal.email,
                    personal.telefono, ahora_cl().isoformat(),
                    personal.sexo, personal.password_hash,
                    personal.jornada, personal.rol,
                ),
            )
            self._conexion.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def obtener_personal(self, rut: str) -> Optional[Personal]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM personal WHERE rut = ?", (rut,))
        fila = cursor.fetchone()
        return Personal.from_dict(dict(fila)) if fila else None

    def listar_personal_por_rol(self, rol: str) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM personal WHERE rol = ?", (rol,))
        return [Personal.from_dict(dict(f)) for f in cursor.fetchall()]

    def listar_choferes(self) -> list:
        return [p.to_dict() for p in self.listar_personal_por_rol("chofer")]

    def listar_todos_personal(self) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM personal ORDER BY rol, nombre")
        return [Personal.from_dict(dict(f)) for f in cursor.fetchall()]

    def listar_personal_con_jornada(self) -> list:
        """Personal + info de jornada activa (patente, ruta, sentido, presencia)."""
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

    def registrar_presencia(self, rut: str) -> bool:
        """Actualiza la ultima vez que el chofer hizo heartbeat."""
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE personal SET ultima_presencia = ? WHERE rut = ?",
            (ahora_cl().isoformat(), rut),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    def actualizar_personal(self, rut: str, datos: dict) -> bool:
        campos_permitidos = {"nombre", "email", "telefono", "sexo", "rol"}
        campos = {k: v for k, v in datos.items() if k in campos_permitidos and v is not None}
        if not campos:
            return False
        set_clause = ", ".join(f"{k} = ?" for k in campos)
        valores = list(campos.values()) + [rut]
        cursor = self._conexion.cursor()
        cursor.execute(f"UPDATE personal SET {set_clause} WHERE rut = ?", valores)
        self._conexion.commit()
        return cursor.rowcount > 0

    def actualizar_usuario_nombre(self, rut: str, nombre: str) -> bool:
        """Actualiza el nombre de un pasajero (tabla usuarios)."""
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE usuarios SET nombre = ? WHERE rut = ?", (nombre, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    def actualizar_password_personal(self, rut: str, password_hash: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE personal SET password_hash = ? WHERE rut = ?", (password_hash, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    def eliminar_personal(self, rut: str) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("DELETE FROM personal WHERE rut = ?", (rut,))
        self._conexion.commit()
        return cursor.rowcount > 0

    def setear_activo_personal(self, rut: str, activo: int) -> bool:
        """Soft-delete: habilita/deshabilita personal sin borrar datos."""
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE personal SET activo = ? WHERE rut = ?", (activo, rut))
        self._conexion.commit()
        return cursor.rowcount > 0

    # =====================================================
    # BUSES (MER 3.0)
    # =====================================================

    def crear_bus(self, bus_id: int, patente: str, pasajeros: int = 0) -> bool:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                "INSERT INTO buses (id, patente, pasajeros) VALUES (?, ?, ?)",
                (bus_id, patente, pasajeros),
            )
            self._conexion.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def obtener_bus(self, bus_id) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM buses WHERE id = ?", (bus_id,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def listar_buses_disponibles(self) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("""
            SELECT b.id, b.patente, b.activo, b.pasajeros,
                   CASE WHEN j.id IS NOT NULL THEN 1 ELSE 0 END as en_jornada,
                   j.chofer_rut as chofer_actual
            FROM buses b
            LEFT JOIN jornadas j ON b.id = j.bus_id AND j.fecha_fin IS NULL
            WHERE b.activo = 1
            ORDER BY b.id
        """)
        return [dict(f) for f in cursor.fetchall()]

    def crear_bus_auto(self, patente: str, pasajeros: int = 40) -> int:
        """Crea un bus con id autogenerado (rowid). Retorna el id."""
        cursor = self._conexion.cursor()
        cursor.execute(
            "INSERT INTO buses (patente, pasajeros) VALUES (?, ?)",
            (patente, pasajeros),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def listar_buses_todos(self) -> list:
        """Catalogo completo de buses (incluye inactivas), activos primero."""
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM buses ORDER BY activo DESC, id")
        return [dict(f) for f in cursor.fetchall()]

    def buscar_bus_por_patente(self, patente: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM buses WHERE patente = ?", (patente,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def actualizar_bus(self, bus_id: int, datos: dict) -> bool:
        campos_permitidos = {"patente", "pasajeros"}
        campos = {k: v for k, v in datos.items() if k in campos_permitidos and v is not None}
        if not campos:
            return False
        set_clause = ", ".join(f"{k} = ?" for k in campos)
        valores = list(campos.values()) + [bus_id]
        cursor = self._conexion.cursor()
        cursor.execute(f"UPDATE buses SET {set_clause} WHERE id = ?", valores)
        self._conexion.commit()
        return cursor.rowcount > 0

    def setear_activo_bus(self, bus_id: int, activo: int) -> bool:
        """Soft-delete: habilita/deshabilita bus sin borrar datos (FKs de viajes/jornadas)."""
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE buses SET activo = ? WHERE id = ?", (activo, bus_id))
        self._conexion.commit()
        return cursor.rowcount > 0

    # =====================================================
    # RUTAS (MER 3.0)
    # =====================================================

    def crear_ruta(self, nombre: str, origen: str, destino: str, tarifa_maxima: float = 0.0) -> int:
        cursor = self._conexion.cursor()
        # Defaults Chillán–Yungay: 82.5 km, nodo medio 90/180 (config KM_TOTALES_RUTA / PUNTO_MEDIO_RUTA)
        cursor.execute(
            """
            INSERT INTO rutas (nombre, origen, destino, tarifa_maxima, km_total, punto_medio, version)
            VALUES (?, ?, ?, ?, 82.5, 90, 1)
            """,
            (nombre, origen, destino, tarifa_maxima),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def obtener_ruta(self, ruta_id: int) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM rutas WHERE id = ?", (ruta_id,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def listar_rutas(self) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM rutas WHERE activa = 1")
        return [dict(f) for f in cursor.fetchall()]

    # =====================================================
    # RECORRIDO (MER 3.0)
    # =====================================================

    def crear_recorrido(self, id_ruta: int, id_bus: int, id_personal: str) -> int:
        ahora = ahora_cl()
        cursor = self._conexion.cursor()
        cursor.execute(
            """INSERT INTO recorrido (id_ruta, id_bus, id_personal, fecha_recorrido, hora_recorrido)
               VALUES (?, ?, ?, ?, ?)""",
            (id_ruta, id_bus, id_personal, ahora.strftime("%Y-%m-%d"), ahora.strftime("%H:%M:%S")),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def obtener_recorrido(self, recorrido_id: int) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM recorrido WHERE id = ?", (recorrido_id,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def listar_recorridos_por_personal(self, id_personal: str) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM recorrido WHERE id_personal = ? ORDER BY fecha_recorrido DESC, hora_recorrido DESC",
            (id_personal,),
        )
        return [dict(f) for f in cursor.fetchall()]

    # =====================================================
    # CHECKPOINTS (auxiliar)
    # =====================================================

    def cargar_checkpoints(self, checkpoints: list, ruta_id: int) -> int:
        cursor = self._conexion.cursor()
        cursor.executemany(
            """INSERT OR REPLACE INTO checkpoints (id, ruta_id, nombre, latitud, longitud, orden, tipo)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            [(c["id"], ruta_id, c.get("nombre", ""), c["latitud"], c["longitud"], c["id"], c.get("tipo", "abierto")) for c in checkpoints],
        )
        self._conexion.commit()
        return len(checkpoints)

    def obtener_checkpoints(self, ruta_id: int) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM checkpoints WHERE ruta_id = ? ORDER BY orden", (ruta_id,))
        return [dict(f) for f in cursor.fetchall()]

    def buscar_tramo_cercano(self, lat: float, lng: float, ruta_id: int) -> int:
        checkpoints = self.obtener_checkpoints(ruta_id)
        if not checkpoints:
            return 1
        mejor_tramo = 1
        menor_distancia = float("inf")
        for cp in checkpoints:
            diff = abs(cp["latitud"] - lat) + abs(cp["longitud"] - lng)
            if diff < menor_distancia:
                menor_distancia = diff
                mejor_tramo = cp["id"]
        return mejor_tramo

    def buscar_tramo_anterior(self, lat: float, lng: float, ruta_id: int, direccion: str = "IDA") -> int:
        """Encuentra el checkpoint que el bus YA PASO antes del punto dado.
        Si el usuario se sube entre nodo A y B, retorna A (no B).
        Asi no se pierde cobro."""
        checkpoints = self.obtener_checkpoints(ruta_id)
        if not checkpoints:
            return 1

        # Encontrar el checkpoint mas cercano
        mejor_cp = None
        menor_distancia = float("inf")
        for cp in checkpoints:
            diff = abs(cp["latitud"] - lat) + abs(cp["longitud"] - lng)
            if diff < menor_distancia:
                menor_distancia = diff
                mejor_cp = cp

        if not mejor_cp:
            return 1

        orden_actual = mejor_cp["orden"]

        if direccion == "IDA":
            # Bus avanza en orden ascendente: buscar el checkpoint con orden <= actual
            anterior = None
            for cp in checkpoints:
                if cp["orden"] <= orden_actual:
                    anterior = cp
            return anterior["id"] if anterior else checkpoints[0]["id"]
        else:
            # Bus avanza en orden descendente: buscar el checkpoint con orden >= actual
            anterior = None
            for cp in reversed(checkpoints):
                if cp["orden"] >= orden_actual:
                    anterior = cp
            return anterior["id"] if anterior else checkpoints[-1]["id"]

    # =====================================================
    # VIAJES (MER 3.0 - Viaje_Usuario)
    # =====================================================

    def insertar_viaje(self, rut_usuario: str, id_ruta: int,
                       token_qr: str, tramo_subida: int,
                       edad_usuario: int = 0, sexo_usuario: str = '',
                       bus_id: int = None,
                       monto_cobrado_subida: float = 0.0) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            """INSERT INTO viajes
               (rut_usuario, id_ruta, token_qr, tramo_subida,
                fecha_hora_inicio, edad_usuario, sexo_usuario, estado, nodos_recorridos, bus_id,
                monto_cobrado_subida)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'en_curso', 1, ?, ?)""",
            (rut_usuario, id_ruta, token_qr, tramo_subida,
             ahora_cl().isoformat(), edad_usuario, sexo_usuario, bus_id,
             monto_cobrado_subida or 0.0),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def finalizar_viaje(self, viaje_id: int, tramo_bajada: int, nodos_recorridos: int = None) -> bool:
        cursor = self._conexion.cursor()
        if nodos_recorridos is not None:
            cursor.execute(
                """UPDATE viajes SET
                   tramo_bajada = ?, fecha_hora_fin = ?, estado = 'completado',
                   nodos_recorridos = ?
                   WHERE id = ?""",
                (tramo_bajada, ahora_cl().isoformat(), nodos_recorridos, viaje_id),
            )
        else:
            cursor.execute(
                """UPDATE viajes SET
                   tramo_bajada = ?, fecha_hora_fin = ?, estado = 'completado'
                   WHERE id = ?""",
                (tramo_bajada, ahora_cl().isoformat(), viaje_id),
            )
        self._conexion.commit()
        return cursor.rowcount > 0

    def obtener_viaje_activo(self, rut_usuario: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM viajes WHERE rut_usuario = ? AND estado = 'en_curso' ORDER BY id DESC LIMIT 1",
            (rut_usuario,),
        )
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def extraer_direccion_del_token(self, token_qr: str) -> Optional[str]:
        """Extrae dirección (IDA/VUELTA) del token_qr embebido en un viaje (formato B{bus}|{ruta}|{I/V}|...)."""
        if not token_qr:
            return None
        try:
            partes = token_qr.split("|")
            if len(partes) >= 3:
                dir_char = partes[2]
                return "IDA" if dir_char == "I" else "VUELTA" if dir_char == "V" else None
        except (ValueError, IndexError):
            pass
        return None

    def validar_direccion_y_nodo(self, rut_usuario: str, direccion_reportada: str, nodo_actual: int):
        """
        Doble barrera de validación contra fraude de dirección:
        1. Dirección del scan debe coincidir con la del viaje activo
        2. Nodo de bajada debe ser 'adelante' del nodo de subida en la dirección del viaje
        Retorna: (permitido: bool, mensaje: str|None, viaje: dict|None)
        """
        viaje = self.obtener_viaje_activo(rut_usuario)
        if not viaje:
            return True, None, None  # Sin viaje activo → subida permitida

        # Obtener dirección del viaje activo
        direccion_viaje = self.extraer_direccion_del_token(viaje.get("token_qr", ""))
        if not direccion_viaje:
            return True, None, viaje  # Sin dirección en token → no validar

        # Barrera 1: dirección debe coincidir
        if direccion_viaje != direccion_reportada:
            return False, f"Dirección {direccion_reportada} no coincide con viaje activo ({direccion_viaje})", viaje

        # Barrera 2: progresión de nodos según dirección
        tramo_subida = viaje.get("tramo_subida", 0)
        if direccion_reportada == "IDA":
            if nodo_actual <= tramo_subida:
                return False, f"Nodo {nodo_actual} antes del punto de subida ({tramo_subida}) en IDA", viaje
        elif direccion_reportada == "VUELTA":
            if nodo_actual >= tramo_subida:
                return False, f"Nodo {nodo_actual} antes del punto de subida ({tramo_subida}) en VUELTA", viaje

        return True, None, viaje

    def obtener_viaje_por_id(self, viaje_id: int) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM viajes WHERE id = ?", (viaje_id,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def extraer_bus_id_del_token(self, token_qr: str) -> Optional[int]:
        """Extrae bus_id del token_qr embebido en un viaje (formato B{bus}|...)."""
        if not token_qr:
            return None
        try:
            partes = token_qr.split("|")
            return int(partes[0].replace("B", ""))
        except (ValueError, IndexError):
            return None

    def historial_viajes(self, rut_usuario: str, limite: int = 20) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM viajes WHERE rut_usuario = ? ORDER BY fecha_hora_inicio DESC LIMIT ?",
            (rut_usuario, limite),
        )
        return [dict(f) for f in cursor.fetchall()]

    # =====================================================
    # CONTADOR DE NODOS (contador en tiempo real)
    # =====================================================

    def registrar_paso_nodo(self, viaje_id: int) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE viajes SET nodos_recorridos = nodos_recorridos + 1 WHERE id = ? AND estado = 'en_curso'",
            (viaje_id,),
        )
        self._conexion.commit()
        if cursor.rowcount > 0:
            cursor.execute("SELECT nodos_recorridos FROM viajes WHERE id = ?", (viaje_id,))
            fila = cursor.fetchone()
            return fila["nodos_recorridos"] if fila else 0
        return 0

    def obtener_nodos_recorridos(self, viaje_id: int) -> int:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT nodos_recorridos FROM viajes WHERE id = ?", (viaje_id,))
        fila = cursor.fetchone()
        return fila["nodos_recorridos"] if fila else 0

    # =====================================================
    # AUTO-CIERRE DE VIAJES (llegada a terminal)
    # =====================================================

    def obtener_ultimo_checkpoint_ruta(self, ruta_id: int) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM checkpoints WHERE ruta_id = ? ORDER BY orden DESC LIMIT 1",
            (ruta_id,),
        )
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def obtener_viajes_activos_por_ruta(self, ruta_id: int) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM viajes WHERE id_ruta = ? AND estado = 'en_curso'",
            (ruta_id,),
        )
        return [dict(f) for f in cursor.fetchall()]

    def cerrar_viajes_llegada_terminal(self, ruta_id: int, config_precio_tramo: float, tarifas_precalculadas: dict = None) -> dict:
        """Cierra viajes activos al llegar al terminal.
        Si se provee tarifas_precalculadas {viaje_id: tarifa}, usa esos valores.
        Si no, usa config_precio_tramo como fallback (precio plano)."""
        viajes_activos = self.obtener_viajes_activos_por_ruta(ruta_id)
        if not viajes_activos:
            return {"cerrados": 0, "mensaje": "No hay viajes activos en esta ruta"}

        terminal = self.obtener_ultimo_checkpoint_ruta(ruta_id)
        if not terminal:
            return {"cerrados": 0, "mensaje": "No se encontro el terminal de destino"}

        tramo_terminal = terminal["id"]
        cerrados = 0
        detalles = []

        for viaje in viajes_activos:
            nodos_recorridos = viaje.get("nodos_recorridos", 1)
            if nodos_recorridos < 1:
                nodos_recorridos = 1

            # Usar tarifa precalculada si existe (esperada ya como DIFERENCIA),
            # sino fallback a precio plano menos lo cobrado en subida
            if tarifas_precalculadas and viaje["id"] in tarifas_precalculadas:
                tarifa = a_enteros(tarifas_precalculadas[viaje["id"]])
            else:
                tarifa_completa = nodos_recorridos * config_precio_tramo
                ya_cobrado = viaje.get("monto_cobrado_subida") or 0.0
                tarifa = a_enteros(max(0.0, tarifa_completa - ya_cobrado))

            # Cerrar viaje
            self.finalizar_viaje(viaje["id"], tramo_terminal)

            # Crear tarifa
            tarifa_id = self.crear_tarifa(viaje["id"], nodos_recorridos, tarifa)

            # Crear transaccion de castigo solo por lo que falta cobrar
            transaccion = Transaccion(
                id_tarifa=tarifa_id,
                rut_usuario=viaje["rut_usuario"],
                monto=tarifa,
                saldo_pendiente=0.0,
                tipo="castigo_terminal",
                datos=f"Auto-cierre por llegada a terminal. Nodos: {nodos_recorridos}. Cobrado en subida: {viaje.get('monto_cobrado_subida') or 0.0}",
                timestamp_dispositivo=ahora_cl().isoformat(),
                fecha_pago=ahora_cl().isoformat(),
            )
            self.crear_transaccion(transaccion)

            # Descontar saldo
            saldo_actual = self.obtener_saldo(viaje["rut_usuario"])
            nuevo_saldo = saldo_actual - tarifa
            self.actualizar_saldo(viaje["rut_usuario"], nuevo_saldo)

            # Actualizar estadisticas
            self.actualizar_estadisticas(viaje["rut_usuario"], nodos_recorridos)

            cerrados += 1
            detalles.append({
                "viaje_id": viaje["id"],
                "rut_usuario": viaje["rut_usuario"],
                "tramo_subida": viaje["tramo_subida"],
                "tramo_bajada": tramo_terminal,
                "nodos_recorridos": nodos_recorridos,
                "tarifa": tarifa,
                "saldo_anterior": saldo_actual,
                "saldo_nuevo": nuevo_saldo,
            })

        self.registrar_auditoria(
            accion="AUTO_CIERRE_TERMINAL",
            detalle=f"Ruta {ruta_id}: {cerrados} viajes cerrados al llegar al terminal"
        )

        return {
            "cerrados": cerrados,
            "terminal": terminal["nombre"],
            "detalles": detalles,
        }

    def verificar_autocierre_viajes(self, horas_limite: int = 4) -> dict:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM viajes WHERE estado = 'en_curso'"
        )
        viajes_abiertos = cursor.fetchall()

        cerrados = 0
        for viaje in viajes_abiertos:
            inicio = datetime.fromisoformat(viaje["fecha_hora_inicio"])
            horas_transcurridas = (ahora_cl() - inicio).total_seconds() / 3600

            if horas_transcurridas >= horas_limite:
                # Cerrar con tramo de subida como castigo minimo
                self.finalizar_viaje(viaje["id"], viaje["tramo_subida"])
                self.crear_tarifa(viaje["id"], 0, 0.0)

                self.registrar_auditoria(
                    accion="AUTO_CIERRE_TIMEOUT",
                    usuario_rut=viaje["rut_usuario"],
                    detalle=f"Viaje {viaje['id']} cerrado por timeout ({horas_transcurridas:.1f} horas)"
                )
                cerrados += 1

        return {"cerrados": cerrados}

    # =====================================================
    # TARIFA (MER 3.0)
    # =====================================================

    def crear_tarifa(self, id_viaje: int, tramos_recorridos: int, costo_tramo: float) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            """INSERT INTO tarifa (id_viaje, tramos_recorridos, costo_tramo)
               VALUES (?, ?, ?)""",
            (id_viaje, tramos_recorridos, costo_tramo),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def obtener_tarifa_por_viaje(self, id_viaje: int) -> Optional[Tarifa]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM tarifa WHERE id_viaje = ?", (id_viaje,))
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
               WHERE t.rut_usuario = ? AND ta.id_viaje = ?""",
            (rut_usuario, id_viaje),
        )
        return cursor.fetchone()[0] > 0

    def verificar_transaccion_por_timestamp(self, rut_usuario: str, timestamp: str, ventana_segundos: int = 5) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT COUNT(*) FROM transaccion
               WHERE rut_usuario = ?
               AND ABS(strftime('%s', timestamp_dispositivo) - strftime('%s', ?)) < ?""",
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
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                transaccion.id_tarifa, transaccion.rut_usuario,
                transaccion.monto, transaccion.saldo_pendiente,
                transaccion.tipo, transaccion.datos,
                transaccion.timestamp_dispositivo, transaccion.fecha_pago,
                transaccion.fecha_deuda, transaccion.sincronizado,
                transaccion.fecha_sincronizacion,
            ),
        )
        self._conexion.commit()
        return cursor.lastrowid

    def _obtener_viaje_id_por_tarifa(self, tarifa_id: int) -> Optional[int]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT id_viaje FROM tarifa WHERE id = ?", (tarifa_id,))
        fila = cursor.fetchone()
        return fila[0] if fila else None

    def obtener_transacciones_pendientes(self, rut_usuario: str = None) -> list:
        cursor = self._conexion.cursor()
        if rut_usuario:
            cursor.execute(
                "SELECT * FROM transaccion WHERE sincronizado = 0 AND rut_usuario = ? ORDER BY id",
                (rut_usuario,),
            )
        else:
            cursor.execute(
                "SELECT * FROM transaccion WHERE sincronizado = 0 ORDER BY id"
            )
        return [dict(f) for f in cursor.fetchall()]

    def marcar_transaccion_sincronizada(self, transaccion_id: int) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE transaccion SET sincronizado = 1, fecha_sincronizacion = ? WHERE id = ?",
            (ahora_cl().isoformat(), transaccion_id),
        )
        self._conexion.commit()
        return cursor.rowcount > 0

    # =====================================================
    # JORNADAS (auxiliar)
    # =====================================================

    def iniciar_jornada(self, chofer_rut: str, bus_id: int, ruta_id: int = None,
                        direccion: str = "IDA") -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            "INSERT INTO jornadas (chofer_rut, bus_id, ruta_id, direccion, fecha_inicio) "
            "VALUES (?, ?, ?, ?, ?)",
            (chofer_rut, bus_id, ruta_id, direccion, ahora_cl().isoformat()),
        )
        cursor.execute("UPDATE personal SET jornada = '1' WHERE rut = ?", (chofer_rut,))
        self._conexion.commit()
        return cursor.lastrowid

    def cerrar_jornada(self, jornada_id: int, recaudacion: float, viajes: int) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT chofer_rut FROM jornadas WHERE id = ?", (jornada_id,))
        fila = cursor.fetchone()
        cursor.execute(
            "UPDATE jornadas SET fecha_fin = ?, recaudacion_total = ?, viajes_totales = ? WHERE id = ?",
            (ahora_cl().isoformat(), recaudacion, viajes, jornada_id),
        )
        if fila:
            cursor.execute("UPDATE personal SET jornada = '0' WHERE rut = ?", (fila["chofer_rut"],))
        self._conexion.commit()
        return cursor.rowcount > 0

    def jornada_activa(self, chofer_rut: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM jornadas WHERE chofer_rut = ? AND fecha_fin IS NULL ORDER BY id DESC LIMIT 1",
            (chofer_rut,),
        )
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def contar_viajes_jornada(self, chofer_rut: str) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            """SELECT COUNT(*) FROM viajes v
               JOIN jornadas j ON v.bus_id = j.bus_id
               WHERE j.chofer_rut = ? AND j.fecha_fin IS NULL AND v.estado = 'completado'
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
               WHERE j.chofer_rut = ? AND j.fecha_fin IS NULL AND v.estado = 'completado'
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
    # AUDITORIA (auxiliar)
    # =====================================================

    def registrar_auditoria(self, accion: str, usuario_rut: str = None,
                            detalle: str = None, ip_address: str = None):
        cursor = self._conexion.cursor()
        cursor.execute(
            """INSERT INTO audit_log (timestamp, usuario_rut, accion, detalle, ip_address)
               VALUES (?, ?, ?, ?, ?)""",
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
        cursor.execute("SELECT * FROM estadisticas_usuario WHERE usuario_rut = ?", (usuario_rut,))
        fila = cursor.fetchone()

        if fila:
            stats = dict(fila)
            if stats['mes_actual'] != mes_actual or stats['anio_actual'] != anio_actual:
                cursor.execute(
                    """UPDATE estadisticas_usuario SET
                       viajes_totales = viajes_totales + 1,
                       tramos_totales = tramos_totales + ?,
                       viajes_mes = 1,
                       tramos_mes = ?,
                       viajes_anio = viajes_anio + 1,
                       tramos_anio = tramos_anio + ?,
                       ultimo_viaje_fecha = ?,
                       mes_actual = ?,
                       anio_actual = ?
                       WHERE usuario_rut = ?""",
                    (tramos, tramos, tramos, ahora.isoformat(), mes_actual, anio_actual, usuario_rut)
                )
            else:
                cursor.execute(
                    """UPDATE estadisticas_usuario SET
                       viajes_totales = viajes_totales + 1,
                       tramos_totales = tramos_totales + ?,
                       viajes_mes = viajes_mes + 1,
                       tramos_mes = tramos_mes + ?,
                       ultimo_viaje_fecha = ?
                       WHERE usuario_rut = ?""",
                    (tramos, tramos, ahora.isoformat(), usuario_rut)
                )
        else:
            cursor.execute(
                """INSERT INTO estadisticas_usuario
                   (usuario_rut, viajes_totales, tramos_totales, viajes_mes, tramos_mes,
                    viajes_anio, tramos_anio, ultimo_viaje_fecha, mes_actual, anio_actual)
                   VALUES (?, 1, ?, 1, ?, 1, ?, ?, ?, ?)""",
                (usuario_rut, tramos, tramos, tramos, ahora.isoformat(), mes_actual, anio_actual)
            )
        self._conexion.commit()

    def obtener_estadisticas(self, usuario_rut: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM estadisticas_usuario WHERE usuario_rut = ?", (usuario_rut,))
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
                 AND fecha_hora_inicio >= ?
                 AND fecha_hora_inicio <= ?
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
                 AND fecha_hora_inicio >= ?
                 AND fecha_hora_inicio <= ?
               GROUP BY tramo_subida, tramo_bajada
               ORDER BY viajes DESC
               LIMIT ?""",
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
            "DELETE FROM audit_log WHERE timestamp < datetime('now', ?)",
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
            "DELETE FROM transaccion WHERE timestamp_dispositivo < datetime('now', ?)",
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

    def recaudacion_diaria_por_bus(self, fecha_inicio: str, fecha_fin: str, bus_id: int = None) -> list:
        """Recaudación diaria agrupada por bus. Si bus_id se provee, filtra solo ese bus."""
        cursor = self._conexion.cursor()
        query = """
            SELECT DATE(v.fecha_hora_inicio) as dia,
                   v.bus_id, b.patente,
                   COUNT(*) as viajes,
                   COALESCE(SUM(t.costo_tramo), 0) + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos
            FROM viajes v
            LEFT JOIN tarifa t ON t.id_viaje = v.id
            JOIN buses b ON b.id = v.bus_id
            WHERE v.estado = 'completado'
              AND v.fecha_hora_inicio >= ?
              AND v.fecha_hora_inicio <= ?
              AND v.bus_id IS NOT NULL
        """
        params = [fecha_inicio, fecha_fin + "T23:59:59"]
        if bus_id is not None:
            query += " AND v.bus_id = ?"
            params.append(bus_id)
        query += " GROUP BY dia, v.bus_id ORDER BY dia, v.bus_id"
        cursor.execute(query, params)
        return [dict(f) for f in cursor.fetchall()]

    def recaudacion_mensual_por_bus(self, anio: str, bus_id: int = None) -> list:
        """Recaudación mensual agrupada por bus para un año dado."""
        cursor = self._conexion.cursor()
        query = """
            SELECT strftime('%Y-%m', v.fecha_hora_inicio) as mes,
                   v.bus_id, b.patente,
                   COUNT(*) as viajes,
                   COALESCE(SUM(t.costo_tramo), 0) + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos
            FROM viajes v
            LEFT JOIN tarifa t ON t.id_viaje = v.id
            JOIN buses b ON b.id = v.bus_id
            WHERE v.estado = 'completado'
              AND strftime('%Y', v.fecha_hora_inicio) = ?
              AND v.bus_id IS NOT NULL
        """
        params = [anio]
        if bus_id is not None:
            query += " AND v.bus_id = ?"
            params.append(bus_id)
        query += " GROUP BY mes, v.bus_id ORDER BY mes, v.bus_id"
        cursor.execute(query, params)
        return [dict(f) for f in cursor.fetchall()]

    def recaudacion_anual_por_bus(self, anio_inicio: str, anio_fin: str, bus_id: int = None) -> list:
        """Recaudación anual agrupada por bus en un rango de años."""
        cursor = self._conexion.cursor()
        query = """
            SELECT strftime('%Y', v.fecha_hora_inicio) as anio,
                   v.bus_id, b.patente,
                   COUNT(*) as viajes,
                   COALESCE(SUM(t.costo_tramo), 0) + COALESCE(SUM(v.monto_cobrado_subida), 0) as ingresos
            FROM viajes v
            LEFT JOIN tarifa t ON t.id_viaje = v.id
            JOIN buses b ON b.id = v.bus_id
            WHERE v.estado = 'completado'
              AND strftime('%Y', v.fecha_hora_inicio) BETWEEN ? AND ?
              AND v.bus_id IS NOT NULL
        """
        params = [anio_inicio, anio_fin]
        if bus_id is not None:
            query += " AND v.bus_id = ?"
            params.append(bus_id)
        query += " GROUP BY anio, v.bus_id ORDER BY anio, v.bus_id"
        cursor.execute(query, params)
        return [dict(f) for f in cursor.fetchall()]


bd = BaseDatos()
