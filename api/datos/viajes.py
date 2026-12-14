# Viajes — ciclo de vida (subida/bajada), lectura de QR, anti-fraude y paso de nodos.
from config import ahora_cl
from typing import Optional


class ViajesMixin:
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
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'en_curso', 1, %s, %s) RETURNING id""",
            (rut_usuario, id_ruta, token_qr, tramo_subida,
             ahora_cl().isoformat(), edad_usuario, sexo_usuario, bus_id,
             monto_cobrado_subida or 0.0),
        )
        _nuevo_id = cursor.fetchone()[0]
        self._conexion.commit()
        return _nuevo_id

    def finalizar_viaje(self, viaje_id: int, tramo_bajada: int, nodos_recorridos: int = None) -> bool:
        cursor = self._conexion.cursor()
        if nodos_recorridos is not None:
            cursor.execute(
                """UPDATE viajes SET
                   tramo_bajada = %s, fecha_hora_fin = %s, estado = 'completado',
                   nodos_recorridos = %s
                   WHERE id = %s""",
                (tramo_bajada, ahora_cl().isoformat(), nodos_recorridos, viaje_id),
            )
        else:
            cursor.execute(
                """UPDATE viajes SET
                   tramo_bajada = %s, fecha_hora_fin = %s, estado = 'completado'
                   WHERE id = %s""",
                (tramo_bajada, ahora_cl().isoformat(), viaje_id),
            )
        self._conexion.commit()
        return cursor.rowcount > 0

    def obtener_viaje_activo(self, rut_usuario: str) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM viajes WHERE rut_usuario = %s AND estado = 'en_curso' ORDER BY id DESC LIMIT 1",
            (rut_usuario,),
        )
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    # Extrae dirección (IDA/VUELTA) del token_qr embebido en un viaje (formato B{bus}|{ruta}|{I/V}|...).
    def extraer_direccion_del_token(self, token_qr: str) -> Optional[str]:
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

    # Doble barrera: la dirección del scan debe coincidir con la del viaje activo y el
    # nodo de bajada debe ser 'adelante' del de subida. Retorna (permitido, mensaje, viaje).
    def validar_direccion_y_nodo(self, rut_usuario: str, direccion_reportada: str, nodo_actual: int):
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
        cursor.execute("SELECT * FROM viajes WHERE id = %s", (viaje_id,))
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    # Extrae bus_id del token_qr embebido en un viaje (formato B{bus}|...).
    def extraer_bus_id_del_token(self, token_qr: str) -> Optional[int]:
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
            "SELECT * FROM viajes WHERE rut_usuario = %s ORDER BY fecha_hora_inicio DESC LIMIT %s",
            (rut_usuario, limite),
        )
        return [dict(f) for f in cursor.fetchall()]

    # =====================================================
    # CONTADOR DE NODOS (contador en tiempo real)
    # =====================================================

    def registrar_paso_nodo(self, viaje_id: int) -> int:
        cursor = self._conexion.cursor()
        cursor.execute(
            "UPDATE viajes SET nodos_recorridos = nodos_recorridos + 1 WHERE id = %s AND estado = 'en_curso'",
            (viaje_id,),
        )
        self._conexion.commit()
        if cursor.rowcount > 0:
            cursor.execute("SELECT nodos_recorridos FROM viajes WHERE id = %s", (viaje_id,))
            fila = cursor.fetchone()
            return fila["nodos_recorridos"] if fila else 0
        return 0

    # =====================================================
    # AUTO-CIERRE DE VIAJES (llegada a terminal)
    # =====================================================

