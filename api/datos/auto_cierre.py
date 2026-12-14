# Auto-cierre — checkpoints de ruta, cierre masivo al terminal y cierre automático de viajes/jornadas olvidados.
from models import (
    Ruta,
    Transaccion,
)
from config import ahora_cl, a_enteros
from datetime import datetime
from typing import Optional


class AutoCierreMixin:
    def obtener_ultimo_checkpoint_ruta(self, ruta_id: int) -> Optional[dict]:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM checkpoints WHERE ruta_id = %s ORDER BY orden DESC LIMIT 1",
            (ruta_id,),
        )
        fila = cursor.fetchone()
        return dict(fila) if fila else None

    def obtener_viajes_activos_por_ruta(self, ruta_id: int) -> list:
        cursor = self._conexion.cursor()
        cursor.execute(
            "SELECT * FROM viajes WHERE id_ruta = %s AND estado = 'en_curso'",
            (ruta_id,),
        )
        return [dict(f) for f in cursor.fetchall()]

    # Cierra viajes activos al llegar al terminal.
    # Si se provee tarifas_precalculadas {viaje_id: tarifa}, usa esos valores.
    def cerrar_viajes_llegada_terminal(self, ruta_id: int, config_precio_tramo: float, tarifas_precalculadas: dict = None) -> dict:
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

