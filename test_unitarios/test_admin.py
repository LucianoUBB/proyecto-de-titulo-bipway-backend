"""Tests de Admin: crear choferes, listar, activar/desactivar usuarios."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _token, _admin_token, _chofer_token, run_category, save_results


def run():
    tests = [
        ("crear_chofer", test_crear_chofer),
        ("crear_chofer_sin_admin", test_crear_chofer_sin_admin),
        ("listar_choferes", test_listar_choferes),
        ("activar_desactivar", test_activar_desactivar),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Admin", tests)
    elapsed = time.time() - start
    save_results("Admin", p, f, e, elapsed)
    return p, f, e


def test_crear_chofer():
    c = _client()
    at = _admin_token(c)
    r = c.post("/api/admin/chofer", json={
        "rut": "88.777.666-5", "nombre": "Chofer Nuevo", "password": "chofer123",
    }, headers=_auth(at))
    assert r.status_code == 201


def test_crear_chofer_sin_admin():
    c = _client()
    _registrar(c, rut="77.666.555-4")
    t = _token(c, "77.666.555-4")
    r = c.post("/api/admin/chofer", json={
        "rut": "88.777.666-5", "nombre": "Chofer", "password": "chofer123",
    }, headers=_auth(t))
    assert r.status_code == 403


def test_listar_choferes():
    c = _client()
    at = _admin_token(c)
    _chofer_token(c)
    r = c.get("/api/admin/choferes", headers=_auth(at))
    assert r.status_code == 200
    assert len(json.loads(r.data)["choferes"]) >= 1


def test_activar_desactivar():
    c = _client()
    at = _admin_token(c)
    _registrar(c, rut="33.444.555-6")
    r = c.post("/api/admin/usuario/33.444.555-6/desactivar", headers=_auth(at))
    assert r.status_code == 200
    r = c.post("/api/admin/usuario/33.444.555-6/activar", headers=_auth(at))
    assert r.status_code == 200


if __name__ == "__main__":
    run()
