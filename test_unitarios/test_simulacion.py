"""Tests de Simulacion: subida/bajada simulada, tarifa minima."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _token, _recarga_test, run_category, save_results


def run():
    tests = [
        ("sim_subida", test_sim_subida),
        ("sim_bajada", test_sim_bajada),
        ("sim_tarifa_minima", test_sim_tarifa_minima),
        ("sim_sin_saldo", test_sim_sin_saldo),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Simulacion", tests)
    elapsed = time.time() - start
    save_results("Simulacion", p, f, e, elapsed)
    return p, f, e


def test_sim_subida():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.post("/api/simular/subida", json={
        "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
    }, headers=_auth(t))
    assert r.status_code == 200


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


if __name__ == "__main__":
    run()
