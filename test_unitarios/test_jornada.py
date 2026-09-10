"""Tests de Jornada: iniciar, cerrar, consultar jornada activa."""
import json
from test_base import _client, _clean_db, _auth, _chofer_token, run_category, save_results


def run():
    tests = [
        ("iniciar", test_iniciar),
        ("cerrar", test_cerrar),
        ("actual", test_actual),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Jornada", tests)
    elapsed = time.time() - start
    save_results("Jornada", p, f, e, elapsed)
    return p, f, e


def test_iniciar():
    c = _client()
    ct = _chofer_token(c)
    r = c.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=_auth(ct))
    assert r.status_code == 201


def test_cerrar():
    c = _client()
    ct = _chofer_token(c)
    c.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=_auth(ct))
    r = c.post("/api/chofer/jornada/cerrar", headers=_auth(ct))
    assert r.status_code == 200


def test_actual():
    c = _client()
    ct = _chofer_token(c)
    c.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=_auth(ct))
    r = c.get("/api/chofer/jornada/actual", headers=_auth(ct))
    assert r.status_code == 200
    assert json.loads(r.data)["exito"] is True


if __name__ == "__main__":
    run()
