# Tests de Webhook: payload vacio, firma invalida, firma valida, anti-replay.
import hashlib
import hmac
import json
import time
from unittest.mock import patch

from conftest import log_test_data

from servicios import fintoc_service as fintoc_module

SECRETO_TEST = "test_secret_firma"


# Construye el raw body y el header Fintoc-Signature oficial.
def _firmar(payload: dict, ts: int = None, secreto: str = SECRETO_TEST):
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ts = ts if ts is not None else int(time.time())
    v1 = hmac.new(
        secreto.encode("utf-8"),
        str(ts).encode("utf-8") + b"." + raw,
        hashlib.sha256,
    ).hexdigest()
    return raw, f"t={ts},v1={v1}"


class TestWebhook:

    def test_payload_vacio(self, client):
        r = client.post("/api/webhook/fintoc", json={})
        log_test_data("payload_vacio",
            input_data={"payload": {}},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_firma_invalida(self, client):
        header = f"t={int(time.time())},v1=invalida"
        r = client.post("/api/webhook/fintoc",
            json={"type": "test", "data": {}},
            headers={"Fintoc-Signature": header},
            content_type="application/json",
        )
        log_test_data("firma_invalida",
            input_data={"signature": header},
            expected={"status": 401},
            actual={"status": r.status_code})
        assert r.status_code == 401

    def test_sin_header_firma(self, client):
        r = client.post("/api/webhook/fintoc",
            json={"type": "test", "data": {}},
            content_type="application/json",
        )
        log_test_data("sin_header_firma",
            input_data={"headers": {}},
            expected={"status": 401},
            actual={"status": r.status_code})
        assert r.status_code == 401

    def test_firma_valida(self, client):
        payload = {"type": "test", "data": {}}
        raw, header = _firmar(payload)
        with patch.object(fintoc_module, "FINTOC_WEBHOOK_SECRET", SECRETO_TEST):
            r = client.post("/api/webhook/fintoc",
                data=raw,
                headers={"Fintoc-Signature": header},
                content_type="application/json",
            )
        log_test_data("firma_valida",
            input_data={"header": header[:40] + "..."},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200
        # procesar_webhook responde {"procesado": ...} para cualquier tipo
        assert "procesado" in r.get_json()

    def test_firma_fuera_de_ventana(self, client):
        payload = {"type": "test", "data": {}}
        raw, header = _firmar(payload, ts=int(time.time()) - 400)
        with patch.object(fintoc_module, "FINTOC_WEBHOOK_SECRET", SECRETO_TEST):
            r = client.post("/api/webhook/fintoc",
                data=raw,
                headers={"Fintoc-Signature": header},
                content_type="application/json",
            )
        log_test_data("firma_fuera_de_ventana",
            input_data={"ts_offset_s": -400},
            expected={"status": 401},
            actual={"status": r.status_code})
        assert r.status_code == 401
