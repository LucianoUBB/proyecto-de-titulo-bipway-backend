#!/usr/bin/env python3
# Cargador de Datos de Produccion - BipWay
# Crea el admin inicial, carga la ruta real, buses y choferes.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from datos.base_datos import bd
from models import Usuario, Personal
from servicios.simular_viajes import extraer_checkpoints_dart

import bcrypt


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def cargar():
    print("=" * 65)
    print("     CARGADOR DE DATOS DE PRODUCCION - BIPWAY")
    print("=" * 65)
    print()

    # 1. Crear admin (en tabla personal con rol=admin, NO en usuarios)
    print("1. Creando administrador inicial (tabla personal)...")
    admin_password = _hash_password("admin123")
    admin = Personal(
        rut="00.000.000-0",
        nombre="Admin BipWay",
        email="admin@bipway.com",
        password_hash=admin_password,
        jornada="0",
        rol="admin",
    )
    if bd.crear_personal(admin):
        cursor = bd._conexion.cursor()
        cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
        max_u = cursor.fetchone()["max_id"] or 0
        cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
        max_p = cursor.fetchone()["max_id"] or 0
        nuevo_id = max(max_u, max_p) + 1
        cursor.execute("UPDATE personal SET user_id = %s WHERE rut = %s", (nuevo_id, admin.rut))
        bd._conexion.commit()
        print(f"   + Admin creado: {admin.nombre} ({admin.rut}) — password: (no se muestra; ROTAR tras el seed)")
        print("   ! IMPORTANTE: Cambia la contrasena del admin despues del primer login")
    else:
        print(f"   - Admin ya existe: {admin.rut}")

    print()

    # 2. Cargar ruta
    print("2. Cargando ruta Chillan - Yungay...")
    dart_file = Path(__file__).parent.parent.parent / "prototipo_dart" / "lib" / "nodos_data_chillan_yungay.dart"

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
        (1, "JB-4521", 40),
        (2, "JB-7893", 40),
        (3, "JB-1256", 40),
        (4, "JB-3087", 40),
    ]

    for bus_id, patente, pasajeros in buses:
        if bd.crear_bus(bus_id, patente, pasajeros):
            print(f"   + Bus #{bus_id} (patente: {patente}, pasajeros: {pasajeros})")
        else:
            print(f"   - Bus #{bus_id} ya existe")

    print()

    # 4. Crear choferes (MER: tabla personal)
    print("4. Creando choferes (tabla personal)...")
    choferes_password = _hash_password("test123")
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
            password_hash=choferes_password,
            jornada="0",
            rol="chofer",
        )
        if bd.crear_personal(chofer):
            cursor = bd._conexion.cursor()
            cursor.execute("SELECT MAX(user_id) as max_id FROM usuarios")
            max_u = cursor.fetchone()["max_id"] or 0
            cursor.execute("SELECT MAX(user_id) as max_id FROM personal")
            max_p = cursor.fetchone()["max_id"] or 0
            nuevo_id = max(max_u, max_p) + 1
            cursor.execute("UPDATE personal SET user_id = %s WHERE rut = %s", (nuevo_id, rut))
            bd._conexion.commit()
            print(f"   + {nombre} ({rut}) — password: (no se muestra; ROTAR tras el seed)")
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

    # 6. Crear pasajeros de prueba
    print("6. Creando pasajeros de prueba...")
    password_hash = _hash_password("test123")
    pasajeros = [
        ("11.111.111-1", "Juan Perez", "juan@test.com"),
        ("22.222.222-2", "Ana Garcia", "ana@test.com"),
        ("33.333.333-3", "Carlos Soto", "carlos@test.com"),
    ]

    for rut, nombre, email in pasajeros:
        pasajero = Usuario(
            rut=rut,
            nombre=nombre,
            email=email,
            tipo_usuario="pasajero",
            password_hash=password_hash,
        )
        if bd.crear_usuario(pasajero):
            bd.crear_billetera(rut, 0.0)
            print(f"   + {nombre} ({rut}) — password: (no se muestra; ROTAR tras el seed)")
        else:
            print(f"   - {rut} ya existe")

    print()

    # 7. Resumen
    print("=" * 65)
    print("     RESUMEN")
    print("=" * 65)
    print()
    print("  Admin:      00.000.000-0 (rol admin)  — password NO impresa")
    print("  Choferes:   99.999.999-9 (Pedro), 88.888.888-8 (Maria)  — passwords NO impresas")
    print("  Pasajeros:  11.111.111-1 (Juan Perez), 22.222.222-2 (Ana Garcia), 33.333.333-3 (Carlos Soto)")
    print()
    print("  ! SEGURIDAD: las passwords sembradas son temporales — ROTA TODAS tras el seed")
    print()
    print(f"  Buses:  {', '.join(p for _, p, _ in buses)}")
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
