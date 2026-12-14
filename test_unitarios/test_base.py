# Base compartida para todos los tests modulares de BipWay.
# Configura entorno aislado, crea la app una sola vez, y provee helpers.

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path
from datetime import datetime

# Configurar entorno ANTES de importar cualquier cosa del proyecto
_backend_dir = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, _backend_dir)

_api_dir = str(Path(_backend_dir) / "api")
sys.path.insert(0, _api_dir)

_tmpdir = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = str(Path(_tmpdir) / "bipway_test.db")
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-testing-32bytes!"
os.environ["JWT_EXPIRATION_HOURS"] = "24"
os.environ["BIPWAY_TESTING"] = "1"

# Importar y crear la app UNA sola vez
from datos import base_datos  # noqa: E402
from app import crear_app  # noqa: E402

app = crear_app()
app.config["TESTING"] = True

# Contadores globales
passed = 0
failed = 0
errors = []

# Log de datos de prueba por test: {test_name: {"input": ..., "expected": ..., "actual": ...}}
_test_logs = {}


def _client():
    return app.test_client()


# Limpia todas las tablas de la BD entre tests.
def _clean_db():
    bd = base_datos.bd
    cursor = bd._conexion.cursor()
    cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    tables = [r[0] for r in cursor.fetchall()]
    for t in tables:
        cursor.execute(f'TRUNCATE TABLE "{t}" RESTART IDENTITY CASCADE')
    bd._conexion.commit()
    try:
        from rutas import viajes_routes
        viajes_routes._actividad_reciente.clear()
    except Exception:
        pass
    try:
        from servicios.tablet_service import estado_tablet
        estado_tablet._inicializar()
    except Exception:
        pass


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _registrar(client, rut="11.111.111-1", nombre="Test User", password="Test123*"):
    resp = client.post("/api/registro", json={
        "rut": rut, "nombre": nombre, "password": password,
        "email": f"{rut.replace('.', '').replace('-', '')}@test.com",
    })
    # login_pasajero exige correo verificado; simular la verificación de email
    bd = base_datos.bd
    bd._conexion.execute("UPDATE usuarios SET verificado = 1 WHERE rut = %s", (rut,))
    bd._conexion.commit()
    return resp


def _login(client, rut="11.111.111-1", password="Test123*"):
    return client.post("/api/login/pasajero", json={"rut": rut, "password": password})


def _token(client, rut="11.111.111-1", password="Test123*"):
    r = _login(client, rut, password)
    return json.loads(r.data).get("token", "")


def _recarga_test(client, rut, monto):
    t = _token(client, rut)
    client.post("/api/recarga/test", json={"monto": monto}, headers=_auth(t))


# Registra datos de entrada y resultados para un test específico.
def log_test_data(test_name, input_data=None, expected=None, actual=None, extra=None):
    entry = {}
    if input_data is not None:
        entry["input"] = input_data
    if expected is not None:
        entry["expected"] = expected
    if actual is not None:
        entry["actual"] = actual
    if extra is not None:
        entry["extra"] = extra
    _test_logs[test_name] = entry


# Ejecuta un test individual: limpia BD, ejecuta, registra pass/fail.
def run_test(category_name, test_name, func):
    global passed, failed
    _clean_db()
    # Limpiar log del test anterior
    _test_logs.pop(test_name, None)
    try:
        func()
        passed += 1
        return True, None
    except Exception as e:
        failed += 1
        msg = f"{type(e).__name__}: {e}"
        if hasattr(e, '__traceback__'):
            tb = traceback.extract_tb(e.__traceback__)
            if tb:
                last = tb[-1]
                msg += f" (linea {last.lineno} en {last.filename.split(chr(92))[-1]})"
        errors.append((category_name, test_name, msg))
        return False, msg


# Ejecuta una lista de tests de una categoria.
# tests: lista de tuplas (nombre, funcion)
def run_category(category_name, tests):
    cat_passed = 0
    cat_failed = 0
    cat_errors = []

    print(f"\n{'='*50}")
    print(f"  {category_name}")
    print(f"{'='*50}")

    for test_name, test_func in tests:
        ok, err = run_test(category_name, test_name, test_func)
        if ok:
            cat_passed += 1
            print(f"  [PASS] {test_name}")
        else:
            cat_failed += 1
            cat_errors.append((test_name, err))
            print(f"  [FAIL] {test_name}: {err}")

    return cat_passed, cat_failed, cat_errors


# Guarda los resultados detallados en un archivo .txt en backend/pruebas/.
def save_results(category_name, passed_count, failed_count, errors_list, total_time):
    pruebas_dir = Path(__file__).resolve().parent.parent / "pruebas"
    pruebas_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{category_name.lower().replace(' ', '_')}_{timestamp}.txt"
    filepath = pruebas_dir / filename

    total = passed_count + failed_count
    status = "TODAS PASARON" if failed_count == 0 else f"{failed_count} FALLARON"

    lines = [
        f"BipWay - Resultado: {category_name}",
        f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"{'='*60}",
        "",
        f"Total: {total} | Pasaron: {passed_count} | Fallaron: {failed_count} | Estado: {status}",
        f"Tiempo: {total_time:.2f}s",
        "",
        f"{'='*60}",
        "DETALLE CON DATOS DE PRUEBA",
        f"{'='*60}",
    ]

    # Formatear logs detallados
    for test_name, entry in _test_logs.items():
        # Determinar si pasó o falló
        test_failed = any(name == test_name for name, _ in errors_list)
        status_mark = "[FAIL]" if test_failed else "[PASS]"

        lines.append(f"")
        lines.append(f"  {status_mark} {test_name}")

        if entry.get("input"):
            lines.append(f"    DATOS DE ENTRADA:")
            input_str = _format_value(entry["input"])
            for line in input_str.split("\n"):
                lines.append(f"      {line}")

        if entry.get("expected"):
            lines.append(f"    ESPERADO:")
            expected_str = _format_value(entry["expected"])
            for line in expected_str.split("\n"):
                lines.append(f"      {line}")

        if entry.get("actual"):
            lines.append(f"    OBTENIDO:")
            actual_str = _format_value(entry["actual"])
            for line in actual_str.split("\n"):
                lines.append(f"      {line}")

        if entry.get("extra"):
            lines.append(f"    EXTRA:")
            extra_str = _format_value(entry["extra"])
            for line in extra_str.split("\n"):
                lines.append(f"      {line}")

    # Tests sin log detallado
    logged_tests = set(_test_logs.keys())
    lines.append(f"")
    lines.append(f"  Tests con datos registrados: {len(logged_tests)}/{total}")

    # Errores
    if errors_list:
        lines.append(f"")
        lines.append(f"{'='*60}")
        lines.append(f"FALLOS")
        lines.append(f"{'='*60}")
        for test_name, err in errors_list:
            lines.append(f"  [FAIL] {test_name}")
            lines.append(f"         {err}")
            lines.append("")

    lines.extend(["", f"{'='*60}", "Generado automaticamente por BipWay Test Suite"])

    filepath.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Resultado guardado: {filepath.name}")
    return filepath


# Formatea un valor para mostrar en el reporte.
def _format_value(val):
    if isinstance(val, dict):
        lines = []
        for k, v in val.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{k}: {_format_value(v)}")
            else:
                lines.append(f"{k}: {v}")
        return "\n".join(lines)
    elif isinstance(val, list):
        if len(val) > 10:
            items = [f"  {_format_value(item)}" for item in val[:10]]
            items.append(f"  ... ({len(val)} total)")
            return "[\n" + "\n".join(items) + "\n]"
        return "[\n" + "\n".join(f"  {_format_value(item)}" for item in val) + "\n]"
    elif isinstance(val, float):
        return f"{val:.2f}"
    else:
        return str(val)


# Retorna el resumen global de todos los tests ejecutados.
def get_summary():
    total = passed + failed
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "errors": errors,
    }
