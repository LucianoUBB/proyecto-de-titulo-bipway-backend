#!/usr/bin/env python3
"""
Ejecutor principal de tests unitarios - BipWay Backend
Ejecuta todas las categorias de tests y genera un reporte consolidado.

Uso:
  python ejecutar_todos.py              # ejecuta todo
  python ejecutar_todos.py auth viajes  # ejecuta solo categorias especificas
"""

import sys
import time
from pathlib import Path
from datetime import datetime

# Asegurar que test_base se pueda importar
sys.path.insert(0, str(Path(__file__).parent))

from test_base import get_summary, save_results

# Registro de todas las categorias disponibles
CATEGORIAS = {
    "auth":           ("test_auth",           "Auth"),
    "usuario":        ("test_usuario",        "Usuario"),
    "admin":          ("test_admin",          "Admin"),
    "recarga":        ("test_recarga",        "Recarga"),
    "viajes":         ("test_viajes",         "Viajes"),
    "simulacion":     ("test_simulacion",     "Simulacion"),
    "jornada":        ("test_jornada",        "Jornada"),
    "tablet":         ("test_tablet",         "Tablet"),
    "nfc":            ("test_nfc",            "NFC"),
    "reportes":       ("test_reportes",       "Reportes"),
    "logica_negocio": ("test_logica_negocio", "Logica Negocio"),
    "webhook":        ("test_webhook",        "Webhook"),
    "misc":           ("test_misc",           "Misc"),
}

ORDEN_EJECUCION = [
    "auth", "usuario", "admin", "recarga", "viajes", "simulacion",
    "jornada", "tablet", "nfc", "reportes", "logica_negocio", "webhook", "misc",
]


def importar_categoria(modulo_nombre):
    """Importa dinamicamente un modulo de test."""
    return __import__(modulo_nombre)


def main():
    start = time.time()

    # Determinar que categorias ejecutar
    if len(sys.argv) > 1:
        categorias_solicitadas = [c.lower() for c in sys.argv[1:]]
        # Validar que existan
        for cat in categorias_solicitadas:
            if cat not in CATEGORIAS:
                print(f"Error: Categoria '{cat}' no existe.")
                print(f"Disponibles: {', '.join(CATEGORIAS.keys())}")
                sys.exit(1)
        orden = [c for c in ORDEN_EJECUCION if c in categorias_solicitadas]
    else:
        orden = ORDEN_EJECUCION

    print("=" * 60)
    print("  BipWay - Suite de Pruebas Unitarias (Modular)")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Categorias: {len(orden)}/{len(CATEGORIAS)}")
    print("=" * 60)

    for clave in orden:
        modulo_nombre, nombre_largo = CATEGORIAS[clave]
        try:
            modulo = importar_categoria(modulo_nombre)
            modulo.run()
        except Exception as e:
            print(f"\n  [ERROR] No se pudo ejecutar {nombre_largo}: {e}")

    elapsed = time.time() - start
    summary = get_summary()

    print(f"\n{'='*60}")
    print(f"  RESUMEN FINAL")
    print(f"{'='*60}")
    print(f"  Total:    {summary['total']}")
    print(f"  Pasaron:  {summary['passed']}")
    print(f"  Fallaron: {summary['failed']}")
    print(f"  Tiempo:   {elapsed:.1f}s")

    if summary['failed'] == 0:
        print(f"\n  ESTADO: TODAS LAS PRUEBAS PASARON")
    else:
        print(f"\n  ESTADO: {summary['failed']} PRUEBAS FALLARON")
        print(f"\n  Detalle de fallos:")
        for cat, name, msg in summary['errors']:
            print(f"    [{cat}] {name}: {msg}")

    print(f"{'='*60}")

    # Generar reporte consolidado en pruebas/
    pruebas_dir = Path(__file__).resolve().parent.parent / "pruebas"
    pruebas_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    reporte_path = pruebas_dir / f"reporte_consolidado_{timestamp}.txt"

    estado = "TODAS PASARON" if summary['failed'] == 0 else f"{summary['failed']} FALLARON"

    lineas = [
        "BipWay - Reporte Consolidado de Pruebas Unitarias",
        f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Categorias ejecutadas: {len(orden)}",
        f"{'='*60}",
        "",
        f"Total:    {summary['total']}",
        f"Pasaron:  {summary['passed']}",
        f"Fallaron: {summary['failed']}",
        f"Tiempo:   {elapsed:.1f}s",
        f"Estado:   {estado}",
        "",
        f"{'='*60}",
        "DETALLE POR CATEGORIA",
        f"{'='*60}",
    ]

    if summary['errors']:
        for cat, name, msg in summary['errors']:
            lineas.append(f"  [FAIL] [{cat}] {name}")
            lineas.append(f"         {msg}")
    else:
        lineas.append("  Todos los tests pasaron correctamente.")

    lineas.extend(["", f"{'='*60}", "Archivos de resultados individuales guardados en: backend/pruebas/"])

    reporte_path.write_text("\n".join(lineas), encoding="utf-8")
    print(f"\n  Reporte consolidado: {reporte_path}")

    # Cleanup
    import base_datos
    if base_datos.BaseDatos._conexion:
        base_datos.BaseDatos._conexion.close()

    sys.exit(1 if summary['failed'] else 0)


if __name__ == "__main__":
    main()
