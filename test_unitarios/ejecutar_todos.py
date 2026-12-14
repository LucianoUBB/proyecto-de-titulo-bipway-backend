#!/usr/bin/env python3
# Ejecutor principal de tests unitarios - BipWay Backend
# Usa pytest como motor de ejecución.

import re
import subprocess
import sys
from pathlib import Path
from datetime import datetime


MENU = """
========================================
  BipWay — Menú de pruebas unitarias
========================================
  [1] Suite completa
  [2] Solo auth
  [3] Solo usuario
  [4] Solo admin
  [5] Solo viajes / recarga / simulación
  [6] Solo jornada / tablet
  [7] Solo recaudación / deudas
  [8] Solo tesis (evidencias)
  [9] Suite + cobertura %
  [10] Un archivo (pedir nombre)
  [11] Un test puntual (pedir test_id)
  [0] Salir
========================================
Opción: _"""

# Mapeo menú → argumentos pytest / -k
MENU_OPCIONES = {
    "1": [],
    "2": ["-k", "auth or registro or login"],
    "3": ["-k", "usuario or saldo or password"],
    "4": ["-k", "admin"],
    "5": ["-k", "viaje or recarga or simulacion"],
    "6": ["-k", "jornada or tablet"],
    "7": ["-k", "recaudacion or deuda or deudas"],
    "8": ["-k", "tesis or evidencia"],
    "9": ["--coverage"],
}


def _menu_interactivo():
    print(MENU)
    opcion = input().strip()
    if opcion == "0":
        return None
    if opcion in MENU_OPCIONES:
        return MENU_OPCIONES[opcion]
    if opcion == "10":
        nombre = input("Nombre del archivo (ej. test_auth.py): ").strip()
        if not nombre:
            return []
        if not nombre.startswith("test_"):
            nombre = f"test_{nombre}"
        return [f"test_unitarios/{nombre}"]
    if opcion == "11":
        test_id = input("test_id (ej. test_unitarios/test_auth.py::TestRegistro::test_registro_ok): ").strip()
        return [test_id] if test_id else []
    print("Opción no válida.")
    return _menu_interactivo()


def _parse_args(argv):
    use_coverage = "--coverage" in argv
    use_html = "--html" in argv
    args = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--coverage", "--html"):
            i += 1
            continue
        if a == "--file" and i + 1 < len(argv):
            nombre = argv[i + 1]
            if not nombre.startswith("test_"):
                nombre = f"test_{nombre}"
            args.append(f"test_unitarios/{nombre}")
            i += 2
            continue
        if a == "--test" and i + 1 < len(argv):
            args.append(argv[i + 1])
            i += 2
            continue
        args.append(a)
        i += 1
    return args, use_coverage, use_html


def _write_resumen(backend_dir, result_code, coverage_pct=None):
    pruebas_dir = backend_dir / "pruebas"
    pruebas_dir.mkdir(exist_ok=True)
    # Contar desde el último reporte pytest_*.txt si existe
    reports = sorted(pruebas_dir.glob("pytest_*.txt"))
    total = passed = failed = "?"
    if reports:
        texto = reports[-1].read_text(encoding="utf-8", errors="replace")
        m = re.search(r"Total:\s*(\d+)\s*\|\s*Pasaron:\s*(\d+)\s*\|\s*Fallaron:\s*(\d+)", texto)
        if m:
            total, passed, failed = m.group(1), m.group(2), m.group(3)

    lineas = [
        "BipWay - Resumen de pruebas",
        f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Exit code: {result_code}",
        f"Total: {total} | Pasaron: {passed} | Fallaron: {failed}",
    ]
    if coverage_pct is not None:
        lineas.append(f"COBERTURA api/: {coverage_pct:.2f}%  (ver pruebas/cobertura_*.json / cobertura_html/)")
    else:
        lineas.append("COBERTURA api/: (no ejecutada — usar --coverage o menú [9])")
    (pruebas_dir / "RESUMEN_TESTS.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print()
    print("=" * 60)
    print("\n".join(lineas))
    print("=" * 60)


def _extract_coverage_pct(backend_dir):
    import json as _json
    reports = sorted((backend_dir / "pruebas").glob("cobertura_*.json"), reverse=True)
    if not reports:
        return None
    try:
        data = _json.loads(reports[0].read_text(encoding="utf-8"))
        # pytest-cov json: {"totals": {"percent_covered": XX.X, ...}, "files": {...}}
        totals = data.get("totals") or data.get("api") or {}
        pct = totals.get("percent_covered")
        if pct is None:
            # a veces viene solo por archivo
            files = data.get("files") or {}
            if files:
                num = sum(f.get("summary", {}).get("covered_lines", 0) for f in files.values())
                den = sum(f.get("summary", {}).get("num_statements", 0) for f in files.values())
                if den:
                    pct = 100.0 * num / den
        if pct is not None:
            return float(pct)
    except Exception:
        pass
    # fallback: cobertura_*.txt (formato antiguo)
    txts = sorted((backend_dir / "pruebas").glob("cobertura_*.txt"), reverse=True)
    if txts:
        texto = txts[0].read_text(encoding="utf-8", errors="replace")
        m = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+(?:\.\d+)?)%", texto, re.MULTILINE)
        if m:
            return float(m.group(1))
    return None


def main():
    backend_dir = Path(__file__).resolve().parent.parent
    argv = sys.argv[1:]

    if not argv:
        # Sin TTY (CI/pipe): suite completa sin menú
        if not sys.stdin.isatty():
            args = []
            use_coverage = False
        else:
            args = _menu_interactivo()
            if args is None:
                print("Saliendo.")
                sys.exit(0)
            use_coverage = any(x == "--coverage" for x in args)
            # menú [9] ya incluye --coverage
            args = [a for a in args if a != "--coverage"]
    else:
        args, use_coverage, use_html = _parse_args(argv)

    cmd = [sys.executable, "-m", "pytest", "test_unitarios/", "-v", "--tb=short"]

    if args:
        # Si es path de archivo o test_id, no usar -k
        if any(a.startswith("test_unitarios/") or "::" in a for a in args):
            cmd = [sys.executable, "-m", "pytest", *args, "-v", "--tb=short"]
        else:
            for cat in args:
                cmd.extend(["-k", cat])

    if use_coverage or use_html:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        cov_json = backend_dir / "pruebas" / f"cobertura_{ts}.json"
        cov_html = backend_dir / "pruebas" / "cobertura_html"
        cmd.extend([
            "--cov=api",
            "--cov-report=term-missing",
            f"--cov-report=html:{cov_html}",
            f"--cov-report=json:{cov_json}",
        ])

    print("=" * 60)
    print("  BipWay - Suite de Pruebas Unitarias (pytest)")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Comando: {' '.join(cmd)}")
    print("=" * 60)
    print()

    result = subprocess.run(cmd, cwd=str(backend_dir))

    coverage_pct = None
    if use_coverage or use_html:
        coverage_pct = _extract_coverage_pct(backend_dir)

    print()
    print("=" * 60)
    if result.returncode == 0:
        print("  ESTADO: TODAS LAS PRUEBAS PASARON")
    else:
        print(f"  ESTADO: ALGUNAS PRUEBAS FALLARON (codigo: {result.returncode})")
    print("=" * 60)

    _write_resumen(backend_dir, result.returncode, coverage_pct)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
