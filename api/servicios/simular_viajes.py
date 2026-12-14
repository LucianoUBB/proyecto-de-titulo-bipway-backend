#!/usr/bin/env python3
# Simulador de Viajes - BipWay
# Carga los checkpoints de la ruta Chillán-Yungay, crea usuarios de prueba y simula viajes.

import re
import random
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from datos.base_datos import bd
from models import Usuario, Personal
from config import TARIFA_MINIMA


# Extrae checkpoints del archivo Dart incluyendo el campo tipo.
def extraer_checkpoints_dart(ruta_archivo: str) -> list:
    texto = Path(ruta_archivo).read_text(encoding="utf-8")
    checkpoints = []
    patron = re.compile(
        r'"id"\s*:\s*(\d+)\s*,\s*'
        r'(?:.*?\n)*?'
        r'\s*"latitud"\s*:\s*(-?[\d.]+)\s*,\s*'
        r'"longitud"\s*:\s*(-?[\d.]+)'
        r'(?:.*?\n)*?'
        r'\s*"tipo"\s*:\s*"(\w+)"',
        re.MULTILINE,
    )
    for m in patron.finditer(texto):
        checkpoints.append({
            "id": int(m.group(1)),
            "nombre": f"Punto {m.group(1)}",
            "latitud": float(m.group(2)),
            "longitud": float(m.group(3)),
            "tipo": m.group(4),
        })
    return checkpoints


# Escribe en stdout y en un archivo simultáneamente.
class Tee:
    def __init__(self, archivo):
        self.terminal = sys.stdout
        self.archivo = archivo

    def write(self, mensaje):
        self.terminal.write(mensaje)
        self.archivo.write(mensaje)

    def flush(self):
        self.terminal.flush()
        self.archivo.flush()


def calcular_edad(fecha_nacimiento) -> int:
    if not fecha_nacimiento:
        return 0
    try:
        if isinstance(fecha_nacimiento, str):
            nacimiento = datetime.fromisoformat(fecha_nacimiento)
        else:  # objeto date devuelto por PostgreSQL
            nacimiento = datetime(fecha_nacimiento.year, fecha_nacimiento.month, fecha_nacimiento.day)
        hoy = datetime.now()
        edad = hoy.year - nacimiento.year
        if (hoy.month, hoy.day) < (nacimiento.month, nacimiento.day):
            edad -= 1
        return max(edad, 0)
    except (ValueError, TypeError):
        return 0


# Calcula tarifa con precio plano por nodo (simulación CLI) — enteros.
def calcular_tarifa(tramos: int) -> int:
    from config import PRECIO_NODO_ABIERTO, a_enteros
    calculada = tramos * PRECIO_NODO_ABIERTO
    return a_enteros(max(calculada, TARIFA_MINIMA))


# Calcula la tarifa contando nodos por tipo — misma regla que producción (enteros).
def calcular_tarifa_diferenciada(checkpoints: list, nodo_subida: int, nodo_bajada: int) -> int:
    from config import (
        es_terminal, a_enteros, TARIFA_MINIMA, TARIFA_KM_INICIAL,
        TARIFA_KM_POSTERIOR, ESCALA,
    )

    cp_dict = {cp["id"]: cp for cp in checkpoints}

    # Misma regla que producción: cada extremo en nodo suelto suma 1 nodo extra
    lo = min(nodo_subida, nodo_bajada)
    hi = max(nodo_subida, nodo_bajada)
    inicio = lo if es_terminal(lo) else lo - 1
    fin = hi if es_terminal(hi) else hi + 1
    nodos_a_recorrer = range(inicio, fin)

    nodos_ciudad = 0
    nodos_abierto = 0
    for nodo_id in nodos_a_recorrer:
        cp = cp_dict.get(nodo_id)
        tipo = cp.get("tipo", "abierto") if cp else "abierto"
        if tipo == "ciudad":
            nodos_ciudad += 1
        else:
            nodos_abierto += 1

    d_km = (nodos_ciudad * 0.125 + nodos_abierto * 1.0) * ESCALA
    if d_km <= TARIFA_KM_INICIAL:
        return a_enteros(TARIFA_MINIMA)
    return a_enteros(TARIFA_MINIMA + (d_km - TARIFA_KM_INICIAL) * TARIFA_KM_POSTERIOR)


def simular():
    dart_file = Path(__file__).parent.parent.parent / "prototipo_dart" / "lib" / "nodos_data_chillan_yungay.dart"
    if not dart_file.exists():
        print(f"ERROR: No se encontró {dart_file}")
        return

    print("=" * 65)
    print("     SIMULADOR DE VIAJES - BIPWAY")
    print("=" * 65)
    print()

    # 1. Cargar checkpoints
    print("1. Cargando checkpoints de la ruta...")
    checkpoints = extraer_checkpoints_dart(str(dart_file))
    print(f"   -> {len(checkpoints)} checkpoints cargados desde Dart")

    # 2. Crear ruta
    print()
    print("2. Creando ruta Chillán - Yungay...")
    ruta_id = bd.crear_ruta(
        nombre="Chillán - Yungay",
        origen="Terminal Rural Chillán",
        destino="Yungay",
        tarifa_maxima=4800.0,
    )
    print(f"   -> Ruta ID: {ruta_id}")

    # 3. Cargar checkpoints en BD
    print()
    print("3. Guardando checkpoints en BD...")
    bd.cargar_checkpoints(checkpoints, ruta_id)
    print(f"   -> {len(checkpoints)} checkpoints guardados en ruta #{ruta_id}")

    # 4. Crear bus (MER: id integer, patente, activo, pasajeros)
    print()
    print("4. Creando bus de prueba...")
    bd.crear_bus(1, "AB-12-34", 40)
    print(f"   -> Bus #1 (patente: AB-12-34, pasajeros: 40)")

    # 5. Crear personal (chofer) - MER 3.0
    print()
    print("5. Creando personal de prueba...")

    chofer = Personal(
        rut="99.999.999-9",
        nombre="Pedro Chofer",
        email="pedro@bipway.com",
        telefono="+56911111111",
        sexo="M",
        rol="chofer",
    )
    if bd.crear_personal(chofer):
        print(f"   + [CHOFER] {chofer.nombre} ({chofer.rut})")

    # 6. Crear usuarios (pasajeros) con billeteras
    print()
    print("6. Creando usuarios de prueba...")

    admin = Usuario(
        rut="00.000.000-0",
        nombre="Admin BipWay",
        email="admin@bipway.com",
        tipo_usuario="admin",
    )
    bd.crear_usuario(admin)
    bd.crear_billetera(admin.rut, 0.0)
    print(f"   + [ADMIN]  {admin.nombre} ({admin.rut})")

    pasajeros = [
        ("11.111.111-1", "Juan Pérez", 5000.0, "M", "2001-06-10"),
        ("22.222.222-2", "María González", 3000.0, "F", "1996-09-22"),
        ("33.333.333-3", "Carlos Soto", 50000.0, "M", "1981-01-05"),
        ("44.444.444-4", "Ana Rojas", 2000.0, "F", "2004-11-30"),
        ("55.555.555-5", "Luis Díaz", 8000.0, "M", "1976-04-18"),
    ]

    for rut, nombre, saldo, sexo, fn in pasajeros:
        u = Usuario(rut=rut, nombre=nombre, sexo=sexo, fecha_nacimiento=fn, tipo_usuario="pasajero")
        if bd.crear_usuario(u):
            bd.crear_billetera(rut, saldo)
            print(f"   + [PASAJERO] {nombre} ({rut}) - Saldo: ${saldo}")

    # Crear recorrido para el chofer
    bd.crear_recorrido(id_ruta=ruta_id, id_bus=1, id_personal=chofer.rut)

    # 7. Simular viajes
    print()
    print("7. Simulando 15 viajes aleatorios...")
    print("-" * 65)

    num_viajes = 15
    for i in range(num_viajes):
        p = random.choice(pasajeros)
        rut, nombre = p[0], p[1]

        idx_subida = random.randint(0, len(checkpoints) - 10)
        idx_bajada = random.randint(idx_subida + 1, min(idx_subida + 50, len(checkpoints) - 1))

        cp_subida = checkpoints[idx_subida]
        cp_bajada = checkpoints[idx_bajada]

        tramo_subida = cp_subida["id"]
        tramo_bajada = cp_bajada["id"]
        tramos = tramo_bajada - tramo_subida
        if tramos == 0:
            tramos = 1

        tarifa = calcular_tarifa(tramos)

        usuario_obj = bd.obtener_usuario(rut)
        saldo_antes = bd.obtener_saldo(rut)
        edad_usuario = calcular_edad(usuario_obj.fecha_nacimiento) if usuario_obj else 0
        sexo_usuario = usuario_obj.sexo if usuario_obj else ''

        viaje_id = bd.insertar_viaje(
            rut_usuario=rut,
            id_ruta=ruta_id,
            token_qr=f"1|{tramo_subida}|{int(datetime.now().timestamp())}",
            tramo_subida=tramo_subida,
            edad_usuario=edad_usuario,
            sexo_usuario=sexo_usuario,
            bus_id=1,
        )

        # Simular paso por nodos (el contador empieza en 1, sumamos el resto)
        for _ in range(tramos - 1):
            bd.registrar_paso_nodo(viaje_id)

        if saldo_antes >= tarifa:
            bd.actualizar_saldo(rut, saldo_antes - tarifa)
            bd.finalizar_viaje(
                viaje_id=viaje_id,
                tramo_bajada=tramo_bajada,
            )
            bd.crear_tarifa(viaje_id, tramos, tarifa)
            estado = "OK"
        else:
            estado = "SALDO INSUFICIENTE"
            bd.actualizar_saldo(rut, 0)

        saldo_despues = bd.obtener_saldo(rut)

        # Determinar tipo de nodo predominante
        tipos = [cp.get("tipo", "abierto") for cp in [cp_subida, cp_bajada]]
        tipo_viaje = "ciudad" if "ciudad" in tipos else "abierto"

        print(f"""
  VIAJE #{i + 1:02d} [{estado}]
  -----------------------------------------------
  Pasajero:    {nombre} ({rut})
  Bus: #1 | Ruta: #{ruta_id}
  Subida:      Tramo {tramo_subida:4d} - {cp_subida['nombre'][:40]}
               GPS: ({cp_subida['latitud']:.6f}, {cp_subida['longitud']:.6f})
  Bajada:      Tramo {tramo_bajada:4d} - {cp_bajada['nombre'][:40]}
               GPS: ({cp_bajada['latitud']:.6f}, {cp_bajada['longitud']:.6f})
  -----------------------------------------------
  Tramos:      {tramos} nodos ({tipo_viaje})
  Tarifa:      ${tarifa:.0f}
  Saldo:       ${saldo_antes} -> ${saldo_despues}
  -----------------------------------------------""")

    # 8. Viajes de prueba controlados (tarifa dinámica)
    print()
    print("8. Viajes de prueba controlados (tarifa diferenciada)...")
    print("-" * 65)

    viajes_controlados = [
        ("33.333.333-3", "Carlos Soto",   1,   36,  "Corto (solo Chillán, tarifa mínima)"),
        ("33.333.333-3", "Carlos Soto",   1,  100,  "Medio (Chillán + ruta abierta)"),
        ("33.333.333-3", "Carlos Soto",   1,  164,  "Largo (hasta Pemuco)"),
        ("33.333.333-3", "Carlos Soto",   1,  180,  "Completo (viaje total Chillán→Yungay)"),
    ]

    for idx, (rut, nombre, tramo_sub, tramo_baj, desc) in enumerate(viajes_controlados, 1):
        tramos = tramo_baj - tramo_sub
        if tramos <= 0:
            tramos = 1
        
        # Usar cálculo diferenciado por tipo de nodo
        tarifa = calcular_tarifa_diferenciada(checkpoints, tramo_sub, tramo_baj)

        usuario_obj = bd.obtener_usuario(rut)
        saldo_antes = bd.obtener_saldo(rut)
        edad_usuario = calcular_edad(usuario_obj.fecha_nacimiento) if usuario_obj else 0
        sexo_usuario = usuario_obj.sexo if usuario_obj else ''

        viaje_id = bd.insertar_viaje(
            rut_usuario=rut,
            id_ruta=ruta_id,
            token_qr=f"1|{tramo_sub}|{int(datetime.now().timestamp())}",
            tramo_subida=tramo_sub,
            edad_usuario=edad_usuario,
            sexo_usuario=sexo_usuario,
            bus_id=1,
        )

        # Simular paso por nodos
        for _ in range(tramos - 1):
            bd.registrar_paso_nodo(viaje_id)

        if saldo_antes >= tarifa:
            bd.actualizar_saldo(rut, saldo_antes - tarifa)
            bd.finalizar_viaje(
                viaje_id=viaje_id,
                tramo_bajada=tramo_baj,
            )
            bd.crear_tarifa(viaje_id, tramos, tarifa)
            estado = "OK"
        else:
            estado = "SALDO INSUFICIENTE"
            bd.actualizar_saldo(rut, 0)

        saldo_despues = bd.obtener_saldo(rut)

        print(f"""
  VIAJE CONTROLADO #{idx}: {desc}
  -----------------------------------------------
  Pasajero:    {nombre} ({rut})
  Tramos:      {tramo_sub} -> {tramo_baj} = {tramos} nodos
  Tarifa:      ${tarifa:.0f}
  Estado:      [{estado}]
  Saldo:       ${saldo_antes} -> ${saldo_despues}
  -----------------------------------------------""")

    # 9. Resumen
    print()
    print("=" * 65)
    print("     RESUMEN FINAL")
    print("=" * 65)
    print("=" * 65)

    print()
    print("RUTAS:")
    for r in bd.listar_rutas():
        cps = bd.obtener_checkpoints(r["id"])
        print(f"  #{r['id']} {r['nombre']} ({r['origen']} -> {r['destino']}) - {len(cps)} checkpoints")

    print()
    print("BUSES:")
    bus = bd.obtener_bus(1)
    if bus:
        print(f"  #{bus['id']} - Patente: {bus['patente']} - Pasajeros: {bus['pasajeros']}")

    print()
    print("PERSONAL:")
    personal_list = bd.listar_personal_por_rol("chofer")
    for p in personal_list:
        print(f"  [CHOFER] {p.nombre} ({p.rut}) - Rol: {p.rol}")

    print()
    print("USUARIOS:")
    for rut, nombre, saldo, sexo, fn in pasajeros:
        obj = bd.obtener_usuario(rut)
        if obj:
            saldo_actual = bd.obtener_saldo(rut)
            viajes_u = bd.historial_viajes(rut, 100)
            total = 0
            for v in viajes_u:
                tarifa_obj = bd.obtener_tarifa_por_viaje(v["id"])
                if tarifa_obj:
                    total += tarifa_obj.costo_tramo
            print(f"  [PASAJERO] {obj.nombre:20s} ({obj.rut}) - Saldo: ${saldo_actual:>8.0f} | Viajes: {len(viajes_u)} | Gastado: ${total:.0f}")

    print()
    print("CHECKPOINTS EN BD:")
    cps_bd = bd.obtener_checkpoints(ruta_id)
    print(f"  {len(cps_bd)} checkpoints en ruta #{ruta_id}")
    if cps_bd:
          print("  PRIMERO: #{} - {}".format(cps_bd[0]['id'], cps_bd[0]['nombre']))
    print("  ULTIMO:  #{} - {}".format(cps_bd[-1]['id'], cps_bd[-1]['nombre']))

    print()
    print("=" * 65)
    print("  Simulación completada.")
    print("  La BD bipway.db tiene datos reales listos para usar.")
    print("=" * 65)


if __name__ == "__main__":
    pruebas_dir = Path(__file__).parent.parent / "pruebas"
    pruebas_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = pruebas_dir / f"simulacion_{timestamp}.txt"

    with open(log_file, "w", encoding="utf-8") as f:
        sys.stdout = Tee(f)
        try:
            simular()
        finally:
            sys.stdout = sys.__stdout__

    print(f"\nResultado guardado en: {log_file}")
