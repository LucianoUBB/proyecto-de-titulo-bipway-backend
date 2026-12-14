# Tests de Jornada: iniciar, cerrar, consultar jornada activa.
import json


class TestJornada:

    def test_iniciar(self, client, chofer_headers):
        headers, _ = chofer_headers
        r = client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=headers)
        assert r.status_code == 201

    def test_cerrar(self, client, chofer_headers):
        headers, _ = chofer_headers
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=headers)
        r = client.post("/api/chofer/jornada/cerrar", headers=headers)
        assert r.status_code == 200

    def test_actual(self, client, chofer_headers):
        headers, _ = chofer_headers
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=headers)
        r = client.get("/api/chofer/jornada/actual", headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True
