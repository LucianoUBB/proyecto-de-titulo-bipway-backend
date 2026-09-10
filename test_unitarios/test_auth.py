"""Tests de Auth: registro, login, tokens, permisos."""
import json
from test_base import app, _client, _clean_db, _auth, _registrar, _login, _token, _chofer_token, run_category, save_results


def run():
    tests = [
        ("registro_ok", test_registro_ok),
        ("registro_sin_password", test_registro_sin_password),
        ("registro_duplicado", test_registro_duplicado),
        ("login_ok", test_login_ok),
        ("login_password_incorrecto", test_login_password_incorrecto),
        ("login_no_existe", test_login_no_existe),
        ("login_via_personal", test_login_via_personal),
        ("auth_requerido", test_auth_requerido),
        ("token_invalido", test_token_invalido),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Auth", tests)
    elapsed = time.time() - start
    save_results("Auth", p, f, e, elapsed)
    return p, f, e


def test_registro_ok():
    c = _client()
    r = _registrar(c)
    assert r.status_code == 201
    d = json.loads(r.data)
    assert d["exito"] is True
    assert "token" in d
    assert d["usuario"]["rut"] == "11.111.111-1"


def test_registro_sin_password():
    c = _client()
    r = c.post("/api/registro", json={"rut": "11.111.111-1", "nombre": "Test"})
    assert r.status_code == 400


def test_registro_duplicado():
    c = _client()
    _registrar(c)
    r = _registrar(c)
    assert r.status_code == 409


def test_login_ok():
    c = _client()
    _registrar(c)
    r = _login(c)
    assert r.status_code == 200
    assert json.loads(r.data)["exito"] is True


def test_login_password_incorrecto():
    c = _client()
    _registrar(c)
    r = _login(c, password="wrong")
    assert r.status_code == 401


def test_login_no_existe():
    c = _client()
    r = _login(c, rut="99.999.999-9")
    assert r.status_code == 404


def test_login_via_personal():
    c = _client()
    _chofer_token(c)
    r = _login(c, "99.999.999-9", "chofer123")
    assert r.status_code == 200
    assert json.loads(r.data)["usuario"]["tipo_usuario"] == "chofer"


def test_auth_requerido():
    c = _client()
    r = c.get("/api/saldo")
    assert r.status_code == 401


def test_token_invalido():
    c = _client()
    r = c.get("/api/saldo", headers={"Authorization": "Bearer invalido"})
    assert r.status_code == 401


if __name__ == "__main__":
    run()
