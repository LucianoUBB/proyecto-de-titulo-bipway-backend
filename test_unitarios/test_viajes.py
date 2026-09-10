"""Tests de Viajes: subida, bajada, historial, paso-nodo."""
import json
from datetime import datetime
from test_base import _client, _clean_db, _auth, _registrar, _token, _recarga_test, run_category, save_results


def run():
    tests = [
        ("viaje_activo_vacio", test_viaje_activo_vacio),
        ("subida_ok", test_subida_ok),
        ("subida_duplicada", test_subida_duplicada),
        ("bajada_ok", test_bajada_ok),
        ("bajada_sin_saldo", test_bajada_sin_saldo),
        ("historial", test_historial),
        ("paso_nodo", test_paso_nodo),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Viajes", tests)
    elapsed = time.time() - start
    save_results("Viajes", p, f, e, elapsed)
    return p, f, e


def test_viaje_activo_vacio():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/viaje/activo", headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["exito"] is False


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


def test_historial():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/viaje/historial", headers=_auth(t))
    assert r.status_code == 200
    assert json.loads(r.data)["viajes"] == []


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


if __name__ == "__main__":
    run()
