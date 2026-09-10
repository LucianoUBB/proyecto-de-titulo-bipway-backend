"""Tests Misc: swagger, rutas, estadisticas, deuda, actividad."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _token, run_category, save_results


def run():
    tests = [
        ("swagger_ui", test_swagger),
        ("listar_rutas", test_rutas),
        ("estadisticas", test_estadisticas),
        ("deuda", test_deuda),
        ("actividad", test_actividad),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Misc", tests)
    elapsed = time.time() - start
    save_results("Misc", p, f, e, elapsed)
    return p, f, e


def test_swagger():
    c = _client()
    r = c.get("/docs/")
    assert r.status_code == 200


def test_rutas():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/rutas", headers=_auth(t))
    assert r.status_code == 200


def test_estadisticas():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/usuario/estadisticas", headers=_auth(t))
    assert r.status_code == 200


def test_deuda():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/usuario/deuda", headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["deuda"]["tiene_deuda"] is False


def test_actividad():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/tablet/actividad?bus_id=1", headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["actividad"] is False


if __name__ == "__main__":
    run()
