"""Tests de NFC: subida, bajada, pasajero inexistente."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _recarga_test, _chofer_token, run_category, save_results


def run():
    tests = [
        ("nfc_subida", test_nfc_subida),
        ("nfc_bajada", test_nfc_bajada),
        ("nfc_no_existe", test_nfc_no_existe),
    ]
    import time
    start = time.time()
    p, f, e = run_category("NFC", tests)
    elapsed = time.time() - start
    save_results("NFC", p, f, e, elapsed)
    return p, f, e


def test_nfc_subida():
    c = _client()
    _registrar(c, rut="12.345.678-9")
    ct = _chofer_token(c)
    r = c.post("/api/nfc/read", json={
        "rut_pasajero": "12.345.678-9", "bus_id": 1, "ruta_id": 1,
    }, headers=_auth(ct))
    assert r.status_code == 200
    assert json.loads(r.data)["accion"] == "subida"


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


def test_nfc_no_existe():
    c = _client()
    ct = _chofer_token(c)
    r = c.post("/api/nfc/read", json={"rut_pasajero": "00.000.000-0"}, headers=_auth(ct))
    assert r.status_code == 404


if __name__ == "__main__":
    run()
