"""Tests de Usuario: perfil, saldo, cambio de contraseña."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _login, _token, _recarga_test, run_category, save_results


def run():
    tests = [
        ("obtener_usuario", test_obtener_usuario),
        ("saldo", test_saldo),
        ("cambiar_password", test_cambiar_password),
        ("password_incorrecto", test_password_incorrecto),
        ("password_corto", test_password_corto),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Usuario", tests)
    elapsed = time.time() - start
    save_results("Usuario", p, f, e, elapsed)
    return p, f, e


def test_obtener_usuario():
    c = _client()
    _registrar(c, rut="55.666.777-8", nombre="Juan")
    t = _token(c, "55.666.777-8")
    r = c.get("/api/usuario/55.666.777-8", headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["usuario"]["nombre"] == "Juan"


def test_saldo():
    c = _client()
    _registrar(c)
    _recarga_test(c, "11.111.111-1", 2500)
    t = _token(c)
    r = c.get("/api/saldo", headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["saldo"] == 2500.0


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


def test_password_incorrecto():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.put("/api/usuario/password", json={
        "password_actual": "wrong", "password_nuevo": "newpass123",
    }, headers=_auth(t))
    assert r.status_code == 400, f"Expected 400, got {r.status_code}: {json.loads(r.data)}"


def test_password_corto():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.put("/api/usuario/password", json={
        "password_actual": "test123", "password_nuevo": "123",
    }, headers=_auth(t))
    assert r.status_code == 400, f"Expected 400, got {r.status_code}: {json.loads(r.data)}"


if __name__ == "__main__":
    run()
