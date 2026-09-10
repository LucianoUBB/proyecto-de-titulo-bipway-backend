"""Tests de Reportes: diario, PDF, zonas, permisos."""
import json
from test_base import _client, _clean_db, _auth, _registrar, _token, _admin_token, run_category, save_results


def run():
    tests = [
        ("diario", test_diario),
        ("pdf", test_pdf),
        ("zonas", test_zonas),
        ("sin_admin", test_sin_admin),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Reportes", tests)
    elapsed = time.time() - start
    save_results("Reportes", p, f, e, elapsed)
    return p, f, e


def test_diario():
    c = _client()
    at = _admin_token(c)
    r = c.get("/api/reportes/diario", headers=_auth(at))
    assert r.status_code == 200
    assert json.loads(r.data)["exito"] is True


def test_pdf():
    c = _client()
    at = _admin_token(c)
    r = c.get("/api/reportes/diario/pdf", headers=_auth(at))
    assert r.status_code == 200
    assert r.content_type == "application/pdf"


def test_zonas():
    c = _client()
    at = _admin_token(c)
    r = c.get("/api/reportes/zonas", headers=_auth(at))
    assert r.status_code == 200


def test_sin_admin():
    c = _client()
    _registrar(c)
    t = _token(c)
    r = c.get("/api/reportes/diario", headers=_auth(t))
    assert r.status_code == 403


if __name__ == "__main__":
    run()
