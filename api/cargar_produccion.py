#!/usr/bin/env python3
"""
Cargador de Datos de Produccion - BipWay
Crea el admin inicial, carga la ruta real, buses y choferes.

Uso: python cargar_produccion.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from base_datos import bd
from models import Usuario, Personal
from simular_viajes import extraer_checkpoints_dart


def cargar():
    print("=" * 65)
    print("     CARGADOR DE DATOS DE PRODUCCION - BIPWAY")
    print("=" * 65)
    print()

    # 1. Crear admin (en tabla usuarios con tipo_usuario=admin)
    print("1. Creando administrador inicial...")
    admin = Usuario(
        rut="00.000.000-0",
        nombre="Admin BipWay",
        email="admin@bipway.com",
        tipo_usuario="admin",
    )
    if bd.crear_usuario(admin):
        bd.crear_billetera(admin.rut, 0.0)
        print(f"   + Admin creado: {admin.nombre} ({admin.rut})")
        print("   ! IMPORTANTE: Cambia la contrasena del admin despues del primer login")
    else:
        print(f"   - Admin ya existe: {admin.rut}")

    print()

    # 2. Cargar ruta
    print("2. Cargando ruta Chillan - Yungay...")
    dart_file = Path(__file__).parent.parent / "prototipo_dart" / "lib" / "nodos_data_chillan_yungay.dart"

    ruta_id = None
    if dart_file.exists():
        checkpoints = extraer_checkpoints_dart(str(dart_file))
        ruta_id = bd.crear_ruta(
            nombre="Chillan - Yungay",
            origen="Terminal Rural Chillan",
            destino="Yungay",
            tarifa_maxima=4800.0,
        )
        bd.cargar_checkpoints(checkpoints, ruta_id)
        print(f"   + Ruta ID: {ruta_id} ({len(checkpoints)} checkpoints)")
    else:
        print(f"   - Archivo no encontrado: {dart_file}")
        print("   - Saltando carga de checkpoints")

    print()

    # 3. Crear buses (MER: id integer, patente, activo, pasajeros)
    print("3. Creando buses...")
    buses = [
        (1, "AB-12-34", 40),
        (2, "CD-56-78", 40),
        (3, "EF-90-12", 40),
    ]

    for bus_id, patente, pasajeros in buses:
        if bd.crear_bus(bus_id, patente, pasajeros):
            print(f"   + Bus #{bus_id} (patente: {patente}, pasajeros: {pasajeros})")
        else:
            print(f"   - Bus #{bus_id} ya existe")

    print()

    # 4. Crear choferes (MER: tabla personal)
    print("4. Creando choferes (tabla personal)...")
    choferes = [
        ("99.999.999-9", "Pedro Chofer", "pedro@bipway.com", "+56911111111", "M"),
        ("88.888.888-8", "Maria Conductor", "maria@bipway.com", "+56922222222", "F"),
    ]

    for rut, nombre, email, telefono, sexo in choferes:
        chofer = Personal(
            rut=rut,
            nombre=nombre,
            email=email,
            telefono=telefono,
            sexo=sexo,
            rol="chofer",
        )
        if bd.crear_personal(chofer):
            print(f"   + {nombre} ({rut})")
        else:
            print(f"   - {rut} ya existe")

    print()

    # 5. Crear recorridos (asignar chofer-bus-ruta)
    if ruta_id:
        print("5. Creando recorridos...")
        for i, (rut, nombre, _, _, _) in enumerate(choferes, 1):
            recorrido_id = bd.crear_recorrido(id_ruta=ruta_id, id_bus=i, id_personal=rut)
            print(f"   + Recorrido #{recorrido_id}: {nombre} -> Bus #{i} -> Ruta #{ruta_id}")
        print()

    # 6. Resumen
    print("=" * 65)
    print("     RESUMEN")
    print("=" * 65)
    print()
    print("  Admin:  00.000.000-0 / admin123")
    print("  Choferes (tabla personal):")
    print("    99.999.999-9 / test123 (Pedro)")
    print("    88.888.888-8 / test123 (Maria)")
    print()
    print("  Buses:  #1, #2, #3")
    print()

    rutas = bd.listar_rutas()
    for r in rutas:
        cps = bd.obtener_checkpoints(r["id"])
        print(f"  Ruta: {r['nombre']} ({r['origen']} -> {r['destino']})")
        print(f"         {len(cps)} checkpoints")

    print()
    print("=" * 65)
    print("  Datos de produccion cargados exitosamente.")
    print("  Ejecuta 'python app.py' para iniciar la API.")
    print("=" * 65)


if __name__ == "__main__":
    cargar()
