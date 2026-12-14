# Tests Misc: swagger, rutas, estadisticas, deuda, actividad.
import json
from conftest import log_test_data


class TestSwagger:

    def test_swagger_ui(self, client):
        r = client.get("/docs/")
        log_test_data("swagger_ui",
            input_data={"endpoint": "GET /docs/"},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200


class TestRutas:

    def test_listar_rutas(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/rutas", headers=headers)
        log_test_data("listar_rutas",
            input_data={"endpoint": "GET /api/rutas"},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200


class TestEstadisticas:

    def test_estadisticas(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/usuario/estadisticas", headers=headers)
        log_test_data("estadisticas",
            input_data={"endpoint": "GET /api/usuario/estadisticas"},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200


class TestDeuda:

    def test_deuda(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/usuario/deuda", headers=headers)
        log_test_data("deuda",
            input_data={"endpoint": "GET /api/usuario/deuda"},
            expected={"status": 200, "tiene_deuda": False},
            actual={"status": r.status_code, "tiene_deuda": json.loads(r.data)["deuda"]["tiene_deuda"]})
        assert r.status_code == 200
        assert json.loads(r.data)["deuda"]["tiene_deuda"] is False


class TestActividad:

    def test_actividad(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/tablet/actividad?bus_id=1", headers=headers)
        log_test_data("actividad",
            input_data={"endpoint": "GET /api/tablet/actividad?bus_id=1"},
            expected={"status": 200, "actividad": False},
            actual={"status": r.status_code, "actividad": json.loads(r.data)["actividad"]})
        assert r.status_code == 200
        assert json.loads(r.data)["actividad"] is False
