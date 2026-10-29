"""Tests de Simulacion: subida/bajada simulada, tarifa minima, limites."""
import json
import pytest
from conftest import log_test_data


class TestSimulacion:

    def test_sim_subida(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        log_test_data("sim_subida",
            input_data={"rut": "11.111.111-1", "tramo_subida": 1},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200

    def test_sim_bajada(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 400,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_bajada",
            input_data={"tramo_subida": 1, "tramo_bajada": 400},
            expected={"status": 200, "tramos_recorridos": 399},
            actual={"status": r.status_code, "tramos_recorridos": d.get("tramos_recorridos")})
        assert r.status_code == 200
        assert d["tramos_recorridos"] == 399

    def test_sim_tarifa_minima(self, client, auth_headers):
        """Viaje corto: subida cobra 800; bajada no cobra extra."""
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        r_sub = client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        d_sub = json.loads(r_sub.data)
        assert d_sub.get("monto_cobrado_subida") == 800.0
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 10,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_tarifa_minima",
            input_data={"subida": 1, "bajada": 10, "tramos": 9},
            expected={"cobro_extra": 0.0, "tarifa_real": 800.0},
            actual={"cobro_extra": d.get("tarifa"), "tarifa_real": d.get("tarifa_real")})
        # Viaje corto: real = mínima (800); ya cobrada en subida → extra = 0
        assert d.get("tarifa") == 0.0
        assert d.get("tarifa_real", 800.0) == 800.0

    def test_sim_sin_saldo(self, client, auth_headers):
        """Sin saldo: la bajada NO se rechaza; genera deuda (saldo negativo)."""
        import base_datos
        bd = base_datos.bd
        headers, _ = auth_headers
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1",
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 400,
        }, headers=headers)
        saldo = bd.obtener_saldo("11.111.111-1")
        log_test_data("sim_sin_saldo",
            input_data={"saldo": 0, "tramo_bajada": 400},
            expected={"status": 200, "saldo_negativo": True},
            actual={"status": r.status_code, "saldo": saldo})
        assert r.status_code == 200
        assert saldo < 0

    def test_sim_bajada_larga(self, client, auth_headers):
        """Bajada con muchos tramos (viaje largo)."""
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 180,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_bajada_larga",
            input_data={"subida": 1, "bajada": 180, "saldo": 50000},
            expected={"tramos_recorridos": 179, "tarifa": "> 800"},
            actual={"tramos_recorridos": d.get("tramos_recorridos"), "tarifa": d.get("tarifa")})
        assert d["tramos_recorridos"] == 179
        assert d["tarifa"] > 800

    def test_sim_tramos_exactos(self, client, auth_headers):
        """Tramos exactos: mismo nodo = 1 tramo mínimo."""
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 50,
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 51,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_tramos_exactos",
            input_data={"subida": 50, "bajada": 51},
            expected={"tramos_recorridos": 1},
            actual={"tramos_recorridos": d.get("tramos_recorridos")})
        assert d["tramos_recorridos"] == 1


class TestSimularTarifaEstimada:
    """POST /api/simular/tarifa — estimación con la fórmula real (enteros)."""

    def test_estimacion_entero_sin_checkpoints(self, client, auth_headers):
        """Ruta sin checkpoints → fallback plano; resultado ENTERO con techo."""
        headers, _ = auth_headers
        r = client.post("/api/simular/tarifa", json={
            "nodo_subida": 1, "nodo_bajada": 20, "ruta_id": 99,
        }, headers=headers)
        d = json.loads(r.data)
        # 1 terminal → inicio 1; 20 suelto → fin 21 → 20 nodos × 58.1818… = 1163.636 → techo 1164
        log_test_data("simular_tarifa_estimada",
            input_data={"subida": 1, "bajada": 20, "ruta_id": 99},
            expected={"status": 200, "tarifa": 1164, "tipo": "int"},
            actual={"status": r.status_code, "tarifa": d.get("datos", {}).get("tarifa"),
                    "tipo": type(d.get("datos", {}).get("tarifa")).__name__})
        assert r.status_code == 200
        assert d["exito"] is True
        assert d["datos"]["tarifa"] == 1164
        assert isinstance(d["datos"]["tarifa"], int)

    def test_estimacion_datos_faltantes(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/simular/tarifa", json={"nodo_subida": 5}, headers=headers)
        assert r.status_code == 400

    def test_estimacion_sin_token(self, client):
        r = client.post("/api/simular/tarifa", json={"nodo_subida": 1, "nodo_bajada": 20})
        assert r.status_code == 401
