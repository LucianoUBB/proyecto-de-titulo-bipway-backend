# Buses, rutas, recorridos y checkpoints de la ruta Chillán–Yungay.
from models import (
    Bus,
)
from config import ahora_cl, PUNTO_MEDIO_RUTA, KM_TOTALES_RUTA
import psycopg
from typing import Optional


class BusesRutasMixin:
    # BUSES (MER 3.0)
    # =====================================================

    def crear_bus(self, bus_id: int, patente: str, pasajeros: int = 0) -> bool:
        try:
            cursor = self._conexion.cursor()
            cursor.execute(
                "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s)",
                (bus_id, patente, pasajeros),
            )
            self._conexion.commit()
            return True
        except psycopg.errors.IntegrityError:
            self._conexion.rollback()
            return False

    def obtener_bus(self, bus_id) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM buses WHERE id = %s", (bus_id,))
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

    # Crea un bus con id autogenerado. Retorna el id.
    def crear_bus_auto(self, patente: str, pasajeros: int = 40) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            "INSERT INTO buses (patente, pasajeros) VALUES (%s, %s) RETURNING id",
            (patente, pasajeros),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id

    # Catalogo completo de buses (incluye inactivas), activos primero.
    def listar_buses_todos(self) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM buses ORDER BY activo DESC, id")
        return [dict(f) for f in cursor.fetchall()]

    def buscar_bus_por_patente(self, patente: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM buses WHERE patente = %s", (patente,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def actualizar_bus(self, bus_id: int, datos: dict) -> bool:
        campos_permitidos = {"patente", "pasajeros"}
        campos = {k: v for k, v in datos.items() if k in campos_permitidos and v is not None}
        if not campos:
            return False
        set_clause = ", ".join(f"{k} = %s" for k in campos)
        valores = list(campos.values()) + [bus_id]
        cursor = self._conexion.cursor()
        cursor.execute(f"UPDATE buses SET {set_clause} WHERE id = %s", valores)
        self._conexion.commit()
        return cursor.rowcount > 0

    # Soft-delete: habilita/deshabilita bus sin borrar datos (FKs de viajes/jornadas).
    def setear_activo_bus(self, bus_id: int, activo: int) -> bool:
        cursor = self._conexion.cursor()
        cursor.execute("UPDATE buses SET activo = %s WHERE id = %s", (activo, bus_id))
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
            VALUES (%s, %s, %s, %s, 82.5, 90, 1)
            RETURNING id
            """,
            (nombre, origen, destino, tarifa_maxima),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id

    def obtener_ruta(self, ruta_id: int) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM rutas WHERE id = %s", (ruta_id,))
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
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (id_ruta, id_bus, id_personal, ahora.strftime("%Y-%m-%d"), ahora.strftime("%H:%M:%S")),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id

    # =====================================================
    # CHECKPOINTS (auxiliar)
    # =====================================================

    def cargar_checkpoints(self, checkpoints: list, ruta_id: int) -> int:
        cursor = self._conexion.cursor()
        cursor.executemany(
            """INSERT INTO checkpoints (id, ruta_id, nombre, latitud, longitud, orden, tipo)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (id) DO UPDATE SET
                 ruta_id = EXCLUDED.ruta_id, nombre = EXCLUDED.nombre,
                 latitud = EXCLUDED.latitud, longitud = EXCLUDED.longitud,
                 orden = EXCLUDED.orden, tipo = EXCLUDED.tipo""",
            [(c["id"], ruta_id, c.get("nombre", ""), c["latitud"], c["longitud"], c["id"], c.get("tipo", "abierto")) for c in checkpoints],
        )
        self._conexion.commit()
        return len(checkpoints)

    def obtener_checkpoints(self, ruta_id: int) -> list:
        cursor = self._conexion.cursor()
        cursor.execute("SELECT * FROM checkpoints WHERE ruta_id = %s ORDER BY orden", (ruta_id,))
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

    # Encuentra el checkpoint que el bus YA PASO antes del punto dado.
    # Si el usuario se sube entre nodo A y B, retorna A (no B).
    def buscar_tramo_anterior(self, lat: float, lng: float, ruta_id: int, direccion: str = "IDA") -> int:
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

