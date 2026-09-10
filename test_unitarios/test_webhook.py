"""Tests de Webhook: payload vacio, firma invalida."""
from test_base import _client, _clean_db, run_category, save_results


def run():
    tests = [
        ("payload_vacio", test_payload_vacio),
        ("firma_invalida", test_firma_invalida),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Webhook", tests)
    elapsed = time.time() - start
    save_results("Webhook", p, f, e, elapsed)
    return p, f, e


def test_payload_vacio():
    c = _client()
    r = c.post("/api/webhook/fintoc", json={})
    assert r.status_code == 400


def test_firma_invalida():
    c = _client()
    r = c.post("/api/webhook/fintoc",
        json={"type": "test", "data": {}},
        headers={"X-Fintoc-Signature": "invalida"},
        content_type="application/json",
    )
    assert r.status_code == 401


if __name__ == "__main__":
    run()
