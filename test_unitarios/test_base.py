"""
Base compartida para todos los tests modulares de BipWay.
Configura entorno aislado, crea la app una sola vez, y provee helpers.

Cada archivo de test importa de aqui:
    from test_base import app, _client, _clean_db, _auth, _registrar, ...
"""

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
import config  # noqa: E402
import base_datos  # noqa: E402
from app import crear_app  # noqa: E402

app = crear_app()
app.config["TESTING"] = True

# Contadores globales
passed = 0
failed = 0
errors = []


def _client():
    return app.test_client()


def _clean_db():
    """Limpia todas las tablas de la BD entre tests."""
    bd = base_datos.bd
    cursor = bd._conexion.cursor()
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )
    tables = [r[0] for r in cursor.fetchall()]
    for t in tables:
        cursor.execute(f"DELETE FROM {t}")
    bd._conexion.commit()
    cursor.execute("DELETE FROM sqlite_sequence")
    bd._conexion.commit()
    try:
        import viajes_routes
        viajes_routes._actividad_reciente.clear()
    except Exception:
        pass
    try:
        from tablet_service import estado_tablet
        estado_tablet._inicializar()
    except Exception:
        pass


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _registrar(client, rut="11.111.111-1", nombre="Test User", password="test123"):
    return client.post("/api/registro", json={
        "rut": rut, "nombre": nombre, "password": password,
        "email": f"{rut.replace('.', '').replace('-', '')}@test.com",
    })


def _login(client, rut="11.111.111-1", password="test123"):
    return client.post("/api/login", json={"rut": rut, "password": password})


def _token(client, rut="11.111.111-1", password="test123"):
    r = _login(client, rut, password)
    return json.loads(r.data).get("token", "")


def _recarga_test(client, rut, monto):
    t = _token(client, rut)
    client.post("/api/recarga/test", json={"monto": monto}, headers=_auth(t))


def _admin_token(client):
    import bcrypt
    bd = base_datos.bd
    password_hash = bcrypt.hashpw("admin123".encode(), bcrypt.gensalt()).decode()
    bd._conexion.execute(
        "INSERT OR IGNORE INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo) VALUES (?, ?, ?, ?, ?)",
        ("00.000.000-0", "Admin Test", password_hash, "admin", 1),
    )
    bd._conexion.execute(
        "INSERT OR IGNORE INTO billetera (rut_usuario, saldo) VALUES (?, ?)",
        ("00.000.000-0", 0.0),
    )
    bd._conexion.commit()
    return _token(client, "00.000.000-0", "admin123")


def _chofer_token(client):
    import bcrypt
    bd = base_datos.bd
    password_hash = bcrypt.hashpw("chofer123".encode(), bcrypt.gensalt()).decode()
    bd._conexion.execute(
        "INSERT OR IGNORE INTO personal (rut, nombre, password_hash, rol) VALUES (?, ?, ?, ?)",
        ("99.999.999-9", "Chofer Test", password_hash, "chofer"),
    )
    bd._conexion.commit()
    return _token(client, "99.999.999-9", "chofer123")


def run_test(category_name, test_name, func):
    """Ejecuta un test individual: limpia BD, ejecuta, registra pass/fail."""
    global passed, failed
    _clean_db()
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


def run_category(category_name, tests):
    """
    Ejecuta una lista de tests de una categoria.
    tests: lista de tuplas (nombre, funcion)
    Retorna: (pasaron, fallaron, detalle_errores)
    """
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


def save_results(category_name, passed_count, failed_count, errors_list, total_time):
    """Guarda los resultados en un archivo .txt en backend/pruebas/."""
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
        f"{'='*50}",
        f"",
        f"Total: {total} | Pasaron: {passed_count} | Fallaron: {failed_count} | Estado: {status}",
        f"Tiempo: {total_time:.2f}s",
        f"",
        f"{'='*50}",
        f"DETALLE",
        f"{'='*50}",
    ]

    for test_name, err in errors_list:
        lines.append(f"  [FAIL] {test_name}")
        lines.append(f"         {err}")
        lines.append("")

    if not errors_list:
        lines.append("  Todos los tests pasaron correctamente.")
        lines.append("")

    lines.append(f"{'='*50}")
    lines.append(f"Generado automaticamente por BipWay Test Suite")

    filepath.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Resultado guardado: {filepath.name}")
    return filepath


def get_summary():
    """Retorna el resumen global de todos los tests ejecutados."""
    total = passed + failed
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "errors": errors,
    }
