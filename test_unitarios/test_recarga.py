"""Tests de Recarga: recargar saldo, minimos, maximos."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _token, run_category, save_results


def run():
    tests = [
        ("recarga_ok", test_recarga_ok),
        ("recarga_minimo", test_recarga_minimo),
        ("recarga_maximo", test_recarga_maximo),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Recarga", tests)
    elapsed = time.time() - start
    save_results("Recarga", p, f, e, elapsed)
    return p, f, e


def test_recarga_ok():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.post("/api/recarga/test", json={"monto": 5000}, headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["saldo_nuevo"] == 5000.0


def test_recarga_minimo():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.post("/api/recarga/test", json={"monto": 500}, headers=_auth(t))
    assert r.status_code == 400


def test_recarga_maximo():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.post("/api/recarga/test", json={"monto": 200000}, headers=_auth(t))
    assert r.status_code == 400


if __name__ == "__main__":
    run()
