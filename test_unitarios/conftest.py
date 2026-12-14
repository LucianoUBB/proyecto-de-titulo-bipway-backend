# conftest.py — Fixtures compartidas para todos los tests pytest de BipWay.
# Enfoque: crear la BD una vez por sesión, limpiar entre tests.

import json
import os
import sys
import pytest
from pathlib import Path

# Configurar paths ANTES de importar cualquier cosa del proyecto
_backend_dir = str(Path(__file__).resolve().parent.parent)
_api_dir = str(Path(_backend_dir) / "api")
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)
if _api_dir not in sys.path:
    sys.path.insert(0, _api_dir)

# Configurar variables de entorno — los tests corren SIEMPRE contra una BD
# PostgreSQL efímera (bipway_test) del mismo servidor que marca DATABASE_URL
# en backend/.env (misma contraseña, otra base). Hay que fijarla ANTES de
# importar config/base_datos, porque leen DATABASE_URL al importar.
from dotenv import load_dotenv

load_dotenv(Path(_backend_dir) / ".env")
_PG_URL = os.environ.get("DATABASE_URL", "").strip()
if not _PG_URL:
    raise RuntimeError(
        "Falta DATABASE_URL en backend/.env — los tests usan el PG local. "
        "Ej: postgresql://postgres:clave@localhost:5432/bipway"
    )
_base_srv = _PG_URL.split("?")[0].rstrip("/").rsplit("/", 1)[0]
os.environ["DATABASE_URL"] = _base_srv + "/bipway_test"

import psycopg as _psycopg  # noqa: E402

# Crear la BD de prueba si no existe y dejar esquema limpio (1× por sesión)
with _psycopg.connect(_base_srv + "/postgres", autocommit=True) as _conn:
    if not _conn.execute(
        "SELECT 1 FROM pg_database WHERE datname = 'bipway_test'"
    ).fetchone():
        _conn.execute("CREATE DATABASE bipway_test")
with _psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as _conn:
    _conn.execute("DROP SCHEMA public CASCADE")
    _conn.execute("CREATE SCHEMA public")
    _conn.execute("GRANT ALL ON SCHEMA public TO public")

os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-testing-32bytes!"
os.environ["JWT_EXPIRATION_HOURS"] = "24"
os.environ["BIPWAY_TESTING"] = "1"

# Importar y crear la app UNA sola vez (como el original test_base.py)
import config  # noqa: E402
from datos import base_datos  # noqa: E402
from app import crear_app  # noqa: E402

app = crear_app()
app.config["TESTING"] = True

# La suite heredada inserta filas sin padre (en SQLite las FK no se aplicaban).
# En PG se relaja la integridad SOLO en la sesión de test; en producción las
# foreign keys del esquema siguen activas.
base_datos.bd._conexion.execute("SET session_replication_role = replica")
base_datos.bd._conexion.commit()

# Passwords que SÍ cumplen la política de creación/edición (routes._password_es_fuerte)
# Login NO exige política → fixtures bcrypt INSERT con test123/chofer123/admin123 siguen OK.
PASSWORD_TEST = "Test123*"
PASSWORD_TEST_NUEVA = "Nueva456*"


# Registro por API + marca verificado + login/pasajero.
# El registro deja verificado=0; login/pasajero exige verificado=1.
def registrar_y_login_pasajero(client, rut, password=PASSWORD_TEST, nombre="Test User"):
    client.post("/api/registro", json={
        "rut": rut, "nombre": nombre, "password": password,
        "email": f"{rut.replace('.', '').replace('-', '')}@test.com",
    })
    bd = base_datos.bd
    bd._conexion.execute(
        "UPDATE usuarios SET verificado=1 WHERE rut=%s", (rut,)
    )
    bd._conexion.commit()
    r = client.post("/api/login/pasajero", json={"rut": rut, "password": password})
    token = json.loads(r.data).get("token", "")
    return {"Authorization": f"Bearer {token}"}, token


# ---------------------------------------------------------------------------
# Fixture principal: client + limpieza de DB
# ---------------------------------------------------------------------------

# Test client de Flask. Limpia la BD antes de cada test.
@pytest.fixture()
def client():
    # Limpiar todas las tablas + reiniciar autoincrementos (TRUNCATE ... RESTART)
    bd = base_datos.bd
    # Si un test dejó la transacción abortada, limpiarla antes de TRUNCATE
    bd._conexion.rollback()
    cursor = bd._conexion.cursor()
    cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    tables = [r[0] for r in cursor.fetchall()]
    for t in tables:
        cursor.execute(f'TRUNCATE TABLE "{t}" RESTART IDENTITY CASCADE')
    bd._conexion.commit()

    # Limpiar estado en memoria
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

    return app.test_client()


# ---------------------------------------------------------------------------
# Fixtures de autenticación
# ---------------------------------------------------------------------------

# Inserta un pasajero verificado directamente en BD y retorna headers + token.
@pytest.fixture()
def auth_headers(client):
    import bcrypt
    bd = base_datos.bd
    password_hash = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
    bd._conexion.execute(
        "INSERT INTO usuarios (rut, nombre, email, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        ("11.111.111-1", "Test User", "test@test.com", password_hash, "pasajero", 1, 1),
    )
    bd._conexion.execute(
        "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        ("11.111.111-1", 0.0),
    )
    bd._conexion.commit()
    r = client.post("/api/login/pasajero", json={"rut": "11.111.111-1", "password": "test123"})
    token = json.loads(r.data).get("token", "")
    return {"Authorization": f"Bearer {token}"}, token


# Inserta admin directamente en BD y retorna headers + token.
@pytest.fixture()
def admin_headers(client):
    import bcrypt
    bd = base_datos.bd
    password_hash = bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode()
    bd._conexion.execute(
        "INSERT INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        ("00.000.000-0", "Admin Test", password_hash, "admin", 1, 1),
    )
    bd._conexion.execute(
        "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        ("00.000.000-0", 0.0),
    )
    bd._conexion.commit()
    r = client.post("/api/login/pasajero", json={"rut": "00.000.000-0", "password": "admin123"})
    token = json.loads(r.data).get("token", "")
    return {"Authorization": f"Bearer {token}"}, token


# Inserta chofer directamente en BD y retorna headers + token.
@pytest.fixture()
def chofer_headers(client):
    import bcrypt
    bd = base_datos.bd
    password_hash = bcrypt.hashpw(b"chofer123", bcrypt.gensalt()).decode()
    bd._conexion.execute(
        "INSERT INTO personal (rut, nombre, password_hash, rol) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
        ("99.999.999-9", "Chofer Test", password_hash, "chofer"),
    )
    bd._conexion.commit()
    r = client.post("/api/login/chofer", json={"rut": "99.999.999-9", "password": "chofer123"})
    token = json.loads(r.data).get("token", "")
    return {"Authorization": f"Bearer {token}"}, token


# ---------------------------------------------------------------------------
# Helper de log para reportes TXT
# ---------------------------------------------------------------------------

_test_logs = {}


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


# Carga los 180 nodos reales de la ruta Chillán-Yungay (misma fuente que
# producción: prototipo_dart/nodos_data_chillan_yungay.dart) en la BD de tests.
# Devuelve la lista de checkpoints para que el test calcule su propio esperado.
def cargar_matriz_real(ruta_id: int = 1) -> list:
    from datos import base_datos
    from servicios.simular_viajes import extraer_checkpoints_dart
    dart = Path(__file__).resolve().parent.parent / "prototipo_dart" / "lib" / "nodos_data_chillan_yungay.dart"
    checkpoints = extraer_checkpoints_dart(str(dart))
    base_datos.bd.cargar_checkpoints(checkpoints, ruta_id=ruta_id)
    return checkpoints


# ---------------------------------------------------------------------------
# Hook pytest para generar reporte TXT al final
# ---------------------------------------------------------------------------

@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    # Solo cuenta la fase "call" (no setup/teardown) para no triplicar
    if report.when != "call":
        return
    if not hasattr(item, "test_results"):
        item.test_results = []
    item.test_results.append({
        "name": item.name,
        "outcome": report.outcome,
    })


def pytest_sessionfinish(session, exitstatus):
    from datetime import datetime

    pruebas_dir = Path(_backend_dir) / "pruebas"
    pruebas_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = pruebas_dir / f"pytest_{timestamp}.txt"

    lines = [
        "BipWay - Resultado de Tests (pytest)",
        f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "=" * 60,
        "",
    ]

    passed = sum(1 for item in session.items for r in getattr(item, "test_results", []) if r["outcome"] == "passed")
    failed = sum(1 for item in session.items for r in getattr(item, "test_results", []) if r["outcome"] == "failed")
    total = passed + failed

    lines.append(f"Total: {total} | Pasaron: {passed} | Fallaron: {failed}")
    # % cobertura se anexa desde ejecutar_todos.py si corrió con --coverage
    resumen_path = pruebas_dir / "RESUMEN_TESTS.txt"
    try:
        if resumen_path.exists():
            prev = resumen_path.read_text(encoding="utf-8")
            if "COBERTURA" in prev:
                for line in prev.splitlines():
                    if line.startswith("COBERTURA"):
                        lines.append(line)
                        break
    except Exception:
        pass
    lines.append("")
    lines.append("=" * 60)
    lines.append("DETALLE CON DATOS DE PRUEBA")
    lines.append("=" * 60)

    def _fmt(v):
        # Normaliza numéricos: 10.0 → 10, 2000.0000000000002 → 2000
        if isinstance(v, float):
            r = round(v, 2)
            return int(r) if r == int(r) else r
        return v

    def _append_seccion(titulo, valor):
        if valor is None:
            return
        if isinstance(valor, dict):
            lines.append(f"    {titulo}:")
            for k, v in valor.items():
                lines.append(f"      {k}: {_fmt(v)}")
        else:
            # Fallback: valor escalar (evita secciones vacías si un test pasa string)
            lines.append(f"    {titulo}: {_fmt(valor)}")

    for test_name, entry in _test_logs.items():
        lines.append("")
        lines.append(f"  [DATA] {test_name}")
        _append_seccion("DATOS DE ENTRADA", entry.get("input"))
        _append_seccion("ESPERADO", entry.get("expected"))
        _append_seccion("OBTENIDO", entry.get("actual"))

    lines.extend(["", "=" * 60, "Generado automaticamente por BipWay Test Suite (pytest)"])
    filepath.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nReporte guardado: {filepath.name}")
