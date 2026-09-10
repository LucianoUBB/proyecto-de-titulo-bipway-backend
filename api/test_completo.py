#!/usr/bin/env python3
"""
Suite de pruebas unitarias - BipWay Backend
Crea UNA app, UNA BD, y ejecuta todos los tests.
Genera reporte HTML con resultados.

Uso: python test_completo.py
"""

import json
import os
import sys
import time
import traceback
from pathlib import Path
from datetime import datetime, timedelta
from dataclasses import dataclass

# Configurar entorno ANTES de importar cualquier cosa del proyecto
sys.path.insert(0, str(Path(__file__).parent))

import tempfile
_tmpdir = tempfile.mkdtemp()
os.environ["DATABASE_PATH"] = str(Path(_tmpdir) / "bipway_test.db")
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-testing-32bytes!"
os.environ["JWT_EXPIRATION_HOURS"] = "24"
os.environ["BIPWAY_TESTING"] = "1"

# Importar y crear la app UNA sola vez
import config
import base_datos
from app import crear_app

app = crear_app()
app.config["TESTING"] = True

# Contadores
passed = 0
failed = 0
errors = []
current_class = ""


def _client():
    return app.test_client()


def _clean_db():
    """Limpia todas las tablas de la BD entre tests."""
    bd = base_datos.bd
    cursor = bd._conexion.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    tables = [r[0] for r in cursor.fetchall()]
    for t in tables:
        cursor.execute(f"DELETE FROM {t}")
    bd._conexion.commit()
    # Resetear secuencias
    cursor.execute("DELETE FROM sqlite_sequence")
    bd._conexion.commit()
    # Limpiar estado en memoria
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


def run_test(name, func):
    global passed, failed
    _clean_db()
    try:
        func()
        passed += 1
        print(f"  [PASS] {name}")
    except Exception as e:
        failed += 1
        msg = f"{type(e).__name__}: {e}"
        if hasattr(e, '__traceback__'):
            import traceback
            tb = traceback.extract_tb(e.__traceback__)
            if tb:
                last = tb[-1]
                msg += f" (line {last.lineno} in {last.filename.split(chr(92))[-1]})"
        errors.append((current_class, name, msg))
        print(f"  [FAIL] {name}: {msg}")


# =====================================================
# TESTS
# =====================================================

def test_auth():
    global current_class
    current_class = "Auth"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_registro_ok():
        c = _client()
        r = _registrar(c)
        assert r.status_code == 201
        d = json.loads(r.data)
        assert d["exito"] is True
        assert "token" in d
        assert d["usuario"]["rut"] == "11.111.111-1"
    run_test("registro_ok", test_registro_ok)

    def test_registro_sin_password():
        c = _client()
        r = c.post("/api/registro", json={"rut": "11.111.111-1", "nombre": "Test"})
        assert r.status_code == 400
    run_test("registro_sin_password", test_registro_sin_password)

    def test_registro_duplicado():
        c = _client()
        _registrar(c)
        r = _registrar(c)
        assert r.status_code == 409
    run_test("registro_duplicado", test_registro_duplicado)

    def test_login_ok():
        c = _client()
        _registrar(c)
        r = _login(c)
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True
    run_test("login_ok", test_login_ok)

    def test_login_password_incorrecto():
        c = _client()
        _registrar(c)
        r = _login(c, password="wrong")
        assert r.status_code == 401
    run_test("login_password_incorrecto", test_login_password_incorrecto)

    def test_login_no_existe():
        c = _client()
        r = _login(c, rut="99.999.999-9")
        assert r.status_code == 404
    run_test("login_no_existe", test_login_no_existe)

    def test_login_via_personal():
        c = _client()
        _chofer_token(c)
        r = _login(c, "99.999.999-9", "chofer123")
        assert r.status_code == 200
        assert json.loads(r.data)["usuario"]["tipo_usuario"] == "chofer"
    run_test("login_via_personal", test_login_via_personal)

    def test_auth_requerido():
        c = _client()
        r = c.get("/api/saldo")
        assert r.status_code == 401
    run_test("auth_requerido", test_auth_requerido)

    def test_token_invalido():
        c = _client()
        r = c.get("/api/saldo", headers={"Authorization": "Bearer invalido"})
        assert r.status_code == 401
    run_test("token_invalido", test_token_invalido)


def test_usuario():
    global current_class
    current_class = "Usuario"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_obtener_usuario():
        c = _client()
        _registrar(c, rut="55.666.777-8", nombre="Juan")
        t = _token(c, "55.666.777-8")
        r = c.get("/api/usuario/55.666.777-8", headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["usuario"]["nombre"] == "Juan"
    run_test("obtener_usuario", test_obtener_usuario)

    def test_saldo():
        c = _client()
        _registrar(c)
        _recarga_test(c, "11.111.111-1", 2500)
        t = _token(c)
        r = c.get("/api/saldo", headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["saldo"] == 2500.0
    run_test("saldo", test_saldo)

    def test_cambiar_password():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.put("/api/usuario/password", json={
            "password_actual": "test123", "password_nuevo": "nueva456",
        }, headers=_auth(t))
        assert r.status_code == 200
        r2 = _login(c, password="nueva456")
        assert r2.status_code == 200
    run_test("cambiar_password", test_cambiar_password)

    def test_password_incorrecto():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.put("/api/usuario/password", json={
            "password_actual": "wrong", "password_nuevo": "newpass123",
        }, headers=_auth(t))
        assert r.status_code == 400, f"Expected 400, got {r.status_code}: {json.loads(r.data)}"
    run_test("password_incorrecto", test_password_incorrecto)

    def test_password_corto():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.put("/api/usuario/password", json={
            "password_actual": "test123", "password_nuevo": "123",
        }, headers=_auth(t))
        assert r.status_code == 400, f"Expected 400, got {r.status_code}: {json.loads(r.data)}"
    run_test("password_corto", test_password_corto)


def test_admin():
    global current_class
    current_class = "Admin"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_crear_chofer():
        c = _client()
        at = _admin_token(c)
        r = c.post("/api/admin/chofer", json={
            "rut": "88.777.666-5", "nombre": "Chofer Nuevo", "password": "chofer123",
        }, headers=_auth(at))
        assert r.status_code == 201
    run_test("crear_chofer", test_crear_chofer)

    def test_crear_chofer_sin_admin():
        c = _client()
        _registrar(c, rut="77.666.555-4")
        t = _token(c, "77.666.555-4")
        r = c.post("/api/admin/chofer", json={
            "rut": "88.777.666-5", "nombre": "Chofer", "password": "chofer123",
        }, headers=_auth(t))
        assert r.status_code == 403
    run_test("crear_chofer_sin_admin", test_crear_chofer_sin_admin)

    def test_listar_choferes():
        c = _client()
        at = _admin_token(c)
        _chofer_token(c)
        r = c.get("/api/admin/choferes", headers=_auth(at))
        assert r.status_code == 200
        assert len(json.loads(r.data)["choferes"]) >= 1
    run_test("listar_choferes", test_listar_choferes)

    def test_activar_desactivar():
        c = _client()
        at = _admin_token(c)
        _registrar(c, rut="33.444.555-6")
        r = c.post("/api/admin/usuario/33.444.555-6/desactivar", headers=_auth(at))
        assert r.status_code == 200
        r = c.post("/api/admin/usuario/33.444.555-6/activar", headers=_auth(at))
        assert r.status_code == 200
    run_test("activar_desactivar", test_activar_desactivar)


def test_recarga():
    global current_class
    current_class = "Recarga"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_recarga_ok():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.post("/api/recarga/test", json={"monto": 5000}, headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["saldo_nuevo"] == 5000.0
    run_test("recarga_ok", test_recarga_ok)

    def test_recarga_minimo():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.post("/api/recarga/test", json={"monto": 500}, headers=_auth(t))
        assert r.status_code == 400
    run_test("recarga_minimo", test_recarga_minimo)

    def test_recarga_maximo():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.post("/api/recarga/test", json={"monto": 200000}, headers=_auth(t))
        assert r.status_code == 400
    run_test("recarga_maximo", test_recarga_maximo)


def test_viajes():
    global current_class
    current_class = "Viajes"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_viaje_activo_vacio():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/viaje/activo", headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is False
    run_test("viaje_activo_vacio", test_viaje_activo_vacio)

    def test_subida_ok():
        c = _client()
        _registrar(c)
        t = _token(c)
        now = int(datetime.now().timestamp())
        r = c.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=_auth(t))
        assert r.status_code == 201
    run_test("subida_ok", test_subida_ok)

    def test_subida_duplicada():
        c = _client()
        _registrar(c)
        t = _token(c)
        now = int(datetime.now().timestamp())
        c.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=_auth(t))
        r = c.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now+1}",
            "latitud": -36.612, "longitud": -72.100,
        }, headers=_auth(t))
        assert r.status_code == 409
    run_test("subida_duplicada", test_subida_duplicada)

    def test_bajada_ok():
        c = _client()
        _registrar(c)
        _recarga_test(c, "11.111.111-1", 10000)
        t = _token(c)
        now = int(datetime.now().timestamp())
        c.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=_auth(t))
        r = c.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=_auth(t))
        assert r.status_code == 200
        d = json.loads(r.data)
        assert d["exito"] is True
        assert d["tarifa"] > 0
    run_test("bajada_ok", test_bajada_ok)

    def test_bajada_sin_saldo():
        c = _client()
        _registrar(c)
        t = _token(c)
        now = int(datetime.now().timestamp())
        c.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=_auth(t))
        r = c.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=_auth(t))
        assert r.status_code == 400
    run_test("bajada_sin_saldo", test_bajada_sin_saldo)

    def test_historial():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/viaje/historial", headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["viajes"] == []
    run_test("historial", test_historial)

    def test_paso_nodo():
        c = _client()
        _registrar(c)
        t = _token(c)
        now = int(datetime.now().timestamp())
        r = c.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=_auth(t))
        vid = json.loads(r.data)["viaje_id"]
        r = c.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["nodos_recorridos"] >= 1
    run_test("paso_nodo", test_paso_nodo)


def test_simulacion():
    global current_class
    current_class = "Simulacion"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_sim_subida():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=_auth(t))
        assert r.status_code == 200
    run_test("sim_subida", test_sim_subida)

    def test_sim_bajada():
        c = _client()
        _registrar(c)
        _recarga_test(c, "11.111.111-1", 5000)
        t = _token(c)
        c.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=_auth(t))
        r = c.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 400,
        }, headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["tramos_recorridos"] == 399
    run_test("sim_bajada", test_sim_bajada)

    def test_sim_tarifa_minima():
        c = _client()
        _registrar(c)
        _recarga_test(c, "11.111.111-1", 5000)
        t = _token(c)
        c.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=_auth(t))
        r = c.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 10,
        }, headers=_auth(t))
        assert json.loads(r.data)["tarifa"] == 800.0
    run_test("sim_tarifa_minima", test_sim_tarifa_minima)

    def test_sim_sin_saldo():
        c = _client()
        _registrar(c)
        t = _token(c)
        c.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1",
        }, headers=_auth(t))
        r = c.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 400,
        }, headers=_auth(t))
        assert r.status_code == 400
    run_test("sim_sin_saldo", test_sim_sin_saldo)


def test_jornada():
    global current_class
    current_class = "Jornada"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_iniciar():
        c = _client()
        ct = _chofer_token(c)
        r = c.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=_auth(ct))
        assert r.status_code == 201
    run_test("iniciar", test_iniciar)

    def test_cerrar():
        c = _client()
        ct = _chofer_token(c)
        c.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=_auth(ct))
        r = c.post("/api/chofer/jornada/cerrar", headers=_auth(ct))
        assert r.status_code == 200
    run_test("cerrar", test_cerrar)

    def test_actual():
        c = _client()
        ct = _chofer_token(c)
        c.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=_auth(ct))
        r = c.get("/api/chofer/jornada/actual", headers=_auth(ct))
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True
    run_test("actual", test_actual)


def test_tablet():
    global current_class
    current_class = "Tablet"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_estado():
        c = _client()
        ct = _chofer_token(c)
        r = c.get("/api/tablet/estado", headers=_auth(ct))
        assert r.status_code == 200
        assert json.loads(r.data)["estado"]["direccion_actual"] == "IDA"
    run_test("estado", test_estado)

    def test_direccion():
        c = _client()
        ct = _chofer_token(c)
        r = c.post("/api/tablet/direccion", json={"direccion": "VUELTA"}, headers=_auth(ct))
        assert r.status_code == 200
        assert json.loads(r.data)["direccion"] == "VUELTA"
    run_test("direccion", test_direccion)

    def test_detectar_ida():
        c = _client()
        ct = _chofer_token(c)
        r = c.post("/api/tablet/detectar", json={"tramo": 500}, headers=_auth(ct))
        d = json.loads(r.data)
        assert d["direccion"] == "IDA", f"Expected IDA, got {d['direccion']}"
    run_test("detectar_ida", test_detectar_ida)

    def test_detectar_vuelta():
        c = _client()
        ct = _chofer_token(c)
        # Iniciar jornada para que auto-detect funcione
        c.post("/api/tablet/iniciar-jornada", json={"bus_id": 1, "direccion": "IDA"}, headers=_auth(ct))
        # Desactivar auto-detect para que use la deteccion por tramo
        c.post("/api/tablet/auto-detect", json={"activar": True}, headers=_auth(ct))
        r = c.post("/api/tablet/detectar", json={"tramo": 1000}, headers=_auth(ct))
        d = json.loads(r.data)
        assert d["direccion"] == "VUELTA", f"Expected VUELTA, got {d['direccion']}"
    run_test("detectar_vuelta", test_detectar_vuelta)

    def test_qr():
        c = _client()
        ct = _chofer_token(c)
        r = c.post("/api/tablet/qr/generar", json={"bus_id": 1, "ruta_id": 1}, headers=_auth(ct))
        assert r.status_code == 200
        qr = json.loads(r.data)["token_qr"]
        assert qr.startswith("B1|1|")
        r2 = c.post("/api/tablet/qr/validar", json={"token_qr": qr}, headers=_auth(ct))
        assert r2.status_code == 200
    run_test("qr_generar_validar", test_qr)

    def test_auto_detect():
        c = _client()
        ct = _chofer_token(c)
        r = c.post("/api/tablet/auto-detect", json={"activar": False}, headers=_auth(ct))
        assert r.status_code == 200
        assert json.loads(r.data)["auto_detect"] is False
    run_test("auto_detect", test_auto_detect)


def test_nfc():
    global current_class
    current_class = "NFC"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_nfc_subida():
        c = _client()
        _registrar(c, rut="12.345.678-9")
        ct = _chofer_token(c)
        r = c.post("/api/nfc/read", json={
            "rut_pasajero": "12.345.678-9", "bus_id": 1, "ruta_id": 1,
        }, headers=_auth(ct))
        assert r.status_code == 200
        assert json.loads(r.data)["accion"] == "subida"
    run_test("nfc_subida", test_nfc_subida)

    def test_nfc_bajada():
        c = _client()
        _registrar(c, rut="12.345.678-9")
        _recarga_test(c, "12.345.678-9", 5000)
        ct = _chofer_token(c)
        c.post("/api/nfc/read", json={
            "rut_pasajero": "12.345.678-9", "bus_id": 1, "ruta_id": 1,
        }, headers=_auth(ct))
        r = c.post("/api/nfc/read", json={
            "rut_pasajero": "12.345.678-9",
        }, headers=_auth(ct))
        assert r.status_code == 200
        assert json.loads(r.data)["accion"] == "bajada"
    run_test("nfc_bajada", test_nfc_bajada)

    def test_nfc_no_existe():
        c = _client()
        ct = _chofer_token(c)
        r = c.post("/api/nfc/read", json={"rut_pasajero": "00.000.000-0"}, headers=_auth(ct))
        assert r.status_code == 404
    run_test("nfc_no_existe", test_nfc_no_existe)


def test_reportes():
    global current_class
    current_class = "Reportes"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_diario():
        c = _client()
        at = _admin_token(c)
        r = c.get("/api/reportes/diario", headers=_auth(at))
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True
    run_test("diario", test_diario)

    def test_pdf():
        c = _client()
        at = _admin_token(c)
        r = c.get("/api/reportes/diario/pdf", headers=_auth(at))
        assert r.status_code == 200
        assert r.content_type == "application/pdf"
    run_test("pdf", test_pdf)

    def test_zonas():
        c = _client()
        at = _admin_token(c)
        r = c.get("/api/reportes/zonas", headers=_auth(at))
        assert r.status_code == 200
    run_test("zonas", test_zonas)

    def test_sin_admin():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/reportes/diario", headers=_auth(t))
        assert r.status_code == 403
    run_test("sin_admin", test_sin_admin)


def test_logica_negocio():
    global current_class
    current_class = "Logica Negocio"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_calcular_edad():
        from viajes_routes import calcular_edad
        # Usar fecha que ya paso en el calendario actual
        now = datetime.now()
        nacimiento = f"{now.year - 25}-{now.month:02d}-{now.day:02d}"
        assert calcular_edad(nacimiento) == 25, f"Expected 25, got {calcular_edad(nacimiento)}"
        assert calcular_edad("") == 0, "Empty string should return 0"
        assert calcular_edad("no-es-fecha") == 0, "Invalid date should return 0"
    run_test("calcular_edad", test_calcular_edad)

    def test_detectar_direccion():
        from viajes_routes import detectar_direccion
        assert detectar_direccion(500) == "IDA"
        assert detectar_direccion(1000) == "VUELTA"
        assert detectar_direccion(500, "VUELTA") == "VUELTA"
    run_test("detectar_direccion", test_detectar_direccion)

    def test_calcular_tramos():
        from viajes_routes import calcular_tramos
        assert calcular_tramos(1, 100, "IDA") == 99
        assert calcular_tramos(100, 1, "VUELTA") == 99
    run_test("calcular_tramos", test_calcular_tramos)

    def test_qr_comprimido():
        from tablet_service import generar_qr_comprimido, parsear_qr_comprimido
        qr = generar_qr_comprimido(1, 5, "IDA", 1234567890)
        assert qr == "B1|5|I|T1234567890"
        d = parsear_qr_comprimido(qr)
        assert d["exito"] is True
        assert d["bus_id"] == 1
        assert d["direccion"] == "IDA"
        assert parsear_qr_comprimido("MALFORMED")["exito"] is False
    run_test("qr_comprimido", test_qr_comprimido)

    def test_tarifa_minima():
        from config import PRECIO_TRAMO, TARIFA_MINIMA, UMBRAL_TRAMOS_MINIMOS
        nodos = 100
        tarifa = max(nodos * PRECIO_TRAMO, TARIFA_MINIMA)
        assert tarifa == TARIFA_MINIMA
    run_test("tarifa_minima", test_tarifa_minima)

    def test_tarifa_proporcional():
        from config import PRECIO_TRAMO
        nodos = 400
        assert nodos * PRECIO_TRAMO > 800.0
    run_test("tarifa_proporcional", test_tarifa_proporcional)


def test_webhook():
    global current_class
    current_class = "Webhook"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_payload_vacio():
        c = _client()
        r = c.post("/api/webhook/fintoc", json={})
        assert r.status_code == 400
    run_test("payload_vacio", test_payload_vacio)

    def test_firma_invalida():
        c = _client()
        r = c.post("/api/webhook/fintoc",
            json={"type": "test", "data": {}},
            headers={"X-Fintoc-Signature": "invalida"},
            content_type="application/json",
        )
        assert r.status_code == 401
    run_test("firma_invalida", test_firma_invalida)


def test_misc():
    global current_class
    current_class = "Misc"
    _clean_db()
    print(f"\n{'='*50}")
    print(f"  {current_class}")
    print(f"{'='*50}")

    def test_swagger():
        c = _client()
        r = c.get("/docs/")
        assert r.status_code == 200
    run_test("swagger_ui", test_swagger)

    def test_rutas():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/rutas", headers=_auth(t))
        assert r.status_code == 200
    run_test("listar_rutas", test_rutas)

    def test_estadisticas():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/usuario/estadisticas", headers=_auth(t))
        assert r.status_code == 200
    run_test("estadisticas", test_estadisticas)

    def test_deuda():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/usuario/deuda", headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["deuda"]["tiene_deuda"] is False
    run_test("deuda", test_deuda)

    def test_actividad():
        c = _client()
        _registrar(c)
        t = _token(c)
        r = c.get("/api/tablet/actividad?bus_id=1", headers=_auth(t))
        assert r.status_code == 200
        assert json.loads(r.data)["actividad"] is False
    run_test("actividad", test_actividad)


# =====================================================
# MAIN
# =====================================================

if __name__ == "__main__":
    start = time.time()

    print("=" * 60)
    print("  BipWay - Suite de Pruebas Unitarias")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    test_auth()
    test_usuario()
    test_admin()
    test_recarga()
    test_viajes()
    test_simulacion()
    test_jornada()
    test_tablet()
    test_nfc()
    test_reportes()
    test_logica_negocio()
    test_webhook()
    test_misc()

    elapsed = time.time() - start
    total = passed + failed

    print(f"\n{'='*60}")
    print(f"  RESULTADO: {passed}/{total} pasaron, {failed} fallaron")
    print(f"  Tiempo: {elapsed:.1f}s")
    print(f"{'='*60}")

    # Generar HTML
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status_color = "#27ae60" if failed == 0 else "#e74c3c"
    status_text = "TODAS PASARON" if failed == 0 else f"{failed} FALLARON"

    fallos_html = ""
    if errors:
        fallos_html = "<h2>Detalle de Fallos</h2><table class='fail-table'><tr><th>Categoria</th><th>Test</th><th>Error</th></tr>"
        for cls, name, msg in errors:
            fallos_html += f"<tr><td>{cls}</td><td>{name}</td><td>{msg}</td></tr>"
        fallos_html += "</table>"

    html = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="UTF-8"><title>BipWay - Reporte de Pruebas</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Segoe UI',Tahoma,sans-serif;background:#f5f6fa;color:#2c3e50;padding:20px}}
.container{{max-width:900px;margin:0 auto}}
h1{{text-align:center;margin-bottom:10px}}
.sub{{text-align:center;color:#7f8c8d;margin-bottom:30px}}
.summary{{display:flex;gap:15px;margin-bottom:30px;flex-wrap:wrap;justify-content:center}}
.card{{background:#fff;border-radius:12px;padding:20px 30px;text-align:center;box-shadow:0 2px 10px rgba(0,0,0,.08);min-width:140px}}
.card .num{{font-size:2.5em;font-weight:bold}}
.card .lbl{{font-size:.9em;color:#7f8c8d;margin-top:5px}}
.card.t .num{{color:#2c3e50}}.card.p .num{{color:#27ae60}}.card.f .num{{color:#e74c3c}}
.status{{text-align:center;padding:15px;border-radius:8px;margin-bottom:20px;font-weight:bold;font-size:1.2em;color:#fff;background:{status_color}}}
.fail-table{{width:100%;border-collapse:collapse;margin-bottom:20px;font-size:.9em}}
.fail-table th{{background:#e74c3c;color:#fff;padding:8px;text-align:left}}
.fail-table td{{padding:8px;border-bottom:1px solid #ddd}}
.fail-table tr:hover{{background:#fff5f5}}
.cat{{font-weight:bold}}
.footer{{text-align:center;margin-top:30px;color:#95a5a6;font-size:.85em}}
</style></head><body>
<div class="container">
<h1>BipWay - Reporte de Pruebas Unitarias</h1>
<p class="sub">Backend Python/Flask | {now}</p>
<div class="status">{status_text}</div>
<div class="summary">
<div class="card t"><div class="num">{total}</div><div class="lbl">Total</div></div>
<div class="card p"><div class="num">{passed}</div><div class="lbl">Pasaron</div></div>
<div class="card f"><div class="num">{failed}</div><div class="lbl">Fallaron</div></div>
</div>
{fallos_html}
<div class="footer">BipWay - Tesis Ingenieria Civil en Informatica</div>
</div></body></html>"""

    report_path = Path(__file__).parent / "reporte_pruebas.html"
    report_path.write_text(html, encoding="utf-8")
    print(f"\nReporte HTML: {report_path}")

    # Cleanup
    bd_mod = base_datos
    if bd_mod.BaseDatos._conexion:
        bd_mod.BaseDatos._conexion.close()

    sys.exit(1 if failed else 0)
