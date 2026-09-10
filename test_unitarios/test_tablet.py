"""Tests de Tablet: estado, direccion, deteccion, QR, auto-detect."""
import json
from test_base import _client, _clean_db, _auth, _chofer_token, run_category, save_results


def run():
    tests = [
        ("estado", test_estado),
        ("direccion", test_direccion),
        ("detectar_ida", test_detectar_ida),
        ("detectar_vuelta", test_detectar_vuelta),
        ("qr_generar_validar", test_qr),
        ("auto_detect", test_auto_detect),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Tablet", tests)
    elapsed = time.time() - start
    save_results("Tablet", p, f, e, elapsed)
    return p, f, e


def test_estado():
    c = _client()
    ct = _chofer_token(c)
    r = c.get("/api/tablet/estado", headers=_auth(ct))
    assert r.status_code == 200
    assert json.loads(r.data)["estado"]["direccion_actual"] == "IDA"


def test_direccion():
    c = _client()
    ct = _chofer_token(c)
    r = c.post("/api/tablet/direccion", json={"direccion": "VUELTA"}, headers=_auth(ct))
    assert r.status_code == 200
    assert json.loads(r.data)["direccion"] == "VUELTA"


def test_detectar_ida():
    c = _client()
    ct = _chofer_token(c)
    r = c.post("/api/tablet/detectar", json={"tramo": 500}, headers=_auth(ct))
    d = json.loads(r.data)
    assert d["direccion"] == "IDA", f"Expected IDA, got {d['direccion']}"


def test_detectar_vuelta():
    c = _client()
    ct = _chofer_token(c)
    c.post("/api/tablet/iniciar-jornada", json={"bus_id": 1, "direccion": "IDA"}, headers=_auth(ct))
    c.post("/api/tablet/auto-detect", json={"activar": True}, headers=_auth(ct))
    r = c.post("/api/tablet/detectar", json={"tramo": 1000}, headers=_auth(ct))
    d = json.loads(r.data)
    assert d["direccion"] == "VUELTA", f"Expected VUELTA, got {d['direccion']}"


def test_qr():
    c = _client()
    ct = _chofer_token(c)
    r = c.post("/api/tablet/qr/generar", json={"bus_id": 1, "ruta_id": 1}, headers=_auth(ct))
    assert r.status_code == 200
    qr = json.loads(r.data)["token_qr"]
    assert qr.startswith("B1|1|")
    r2 = c.post("/api/tablet/qr/validar", json={"token_qr": qr}, headers=_auth(ct))
    assert r2.status_code == 200


def test_auto_detect():
    c = _client()
    ct = _chofer_token(c)
    r = c.post("/api/tablet/auto-detect", json={"activar": False}, headers=_auth(ct))
    assert r.status_code == 200
    assert json.loads(r.data)["auto_detect"] is False


if __name__ == "__main__":
    run()
