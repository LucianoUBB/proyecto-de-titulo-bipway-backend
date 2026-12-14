# Tests de Recarga: recargar saldo, minimos, maximos, limites exactos.
import json
from conftest import log_test_data


class TestRecarga:

    def test_recarga_ok(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        d = json.loads(r.data)
        log_test_data("recarga_ok",
            input_data={"monto": 5000},
            expected={"status": 200, "saldo_nuevo": 5000.0},
            actual={"status": r.status_code, "saldo_nuevo": d.get("saldo_nuevo")})
        assert r.status_code == 200
        assert d["saldo_nuevo"] == 5000.0

    def test_recarga_minimo(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 500}, headers=headers)
        log_test_data("recarga_minimo",
            input_data={"monto": 500, "minimo_permitido": 1000},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_recarga_maximo(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 200000}, headers=headers)
        log_test_data("recarga_maximo",
            input_data={"monto": 200000, "maximo_permitido": 50000},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_recarga_exacto_minimo(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 1000}, headers=headers)
        log_test_data("recarga_exacto_minimo",
            input_data={"monto": 1000, "limite": "exacto_minimo"},
            expected={"status": 200, "saldo_nuevo": 1000.0},
            actual={"status": r.status_code, "saldo_nuevo": json.loads(r.data).get("saldo_nuevo")})
        assert r.status_code == 200
        assert json.loads(r.data)["saldo_nuevo"] == 1000.0

    def test_recarga_exacto_maximo(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)
        log_test_data("recarga_exacto_maximo",
            input_data={"monto": 50000, "limite": "exacto_maximo"},
            expected={"status": 200, "saldo_nuevo": 50000.0},
            actual={"status": r.status_code, "saldo_nuevo": json.loads(r.data).get("saldo_nuevo")})
        assert r.status_code == 200
        assert json.loads(r.data)["saldo_nuevo"] == 50000.0

    def test_recarga_cero(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 0}, headers=headers)
        log_test_data("recarga_cero",
            input_data={"monto": 0},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_recarga_negativo(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": -1000}, headers=headers)
        log_test_data("recarga_negativo",
            input_data={"monto": -1000},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_recarga_decimals(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/recarga/test", json={"monto": 5500.50}, headers=headers)
        log_test_data("recarga_decimals",
            input_data={"monto": 5500.50},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200

    def test_recarga_multiples(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        client.post("/api/recarga/test", json={"monto": 3000}, headers=headers)
        r = client.get("/api/saldo", headers=headers)
        saldo = json.loads(r.data)["saldo"]
        log_test_data("recarga_multiples",
            input_data={"recargas": [5000, 3000]},
            expected={"saldo": 8000.0},
            actual={"saldo": saldo})
        assert saldo == 8000.0


class TestRetornoFintoc:

    def test_retorno_ok_deeplink(self, client):
        r = client.get("/api/recarga/retorno?resultado=ok")
        assert r.status_code == 200
        assert b"bipway://recarga-exitosa" in r.data
        assert b"Volviendo" in r.data

    def test_retorno_cancelado(self, client):
        r = client.get("/api/recarga/retorno?resultado=cancelado")
        assert r.status_code == 200
        assert b"bipway://recarga-exitosa" not in r.data
        assert b"Pago cancelado" in r.data
