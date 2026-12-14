# Tests del CRUD admin de buses/patentes (/api/admin/buses): formato+DV, unicidad, soft-delete.
from conftest import log_test_data


def _crear(client, headers, patente, **kw):
    return client.post("/api/admin/buses", json={"patente": patente, **kw}, headers=headers)


class TestCrearBus:

    def test_crear_auto_nuevo(self, client, admin_headers):
        headers, _ = admin_headers
        r = _crear(client, headers, "BCDF12")
        log_test_data("bus_crear_abcd12",
            input_data={"patente": "BCDF12"},
            expected={"status": 201, "pasajeros": 40},
            actual={"status": r.status_code, "pasajeros": r.get_json().get("bus", {}).get("pasajeros")})
        assert r.status_code == 201
        bus = r.get_json()["bus"]
        assert bus["id"] > 0
        assert bus["activo"] == 1
        assert bus["pasajeros"] == 40

    def test_crear_antigua_y_con_guiones(self, client, admin_headers):
        headers, _ = admin_headers
        assert _crear(client, headers, "AB1234").status_code == 201
        r = _crear(client, headers, "JB-4521", pasajeros=45)
        assert r.status_code == 201
        bus = r.get_json()["bus"]
        assert bus["patente"] == "JB4521"
        assert bus["pasajeros"] == 45

    def test_crear_digito_inicial_cero(self, client, admin_headers):
        headers, _ = admin_headers
        assert _crear(client, headers, "BCDF01").status_code == 201

    def test_crear_invalidas(self, client, admin_headers):
        headers, _ = admin_headers
        for patente in ("TEST-001", "hhh", "", "XI1234"):
            r = _crear(client, headers, patente)
            log_test_data(f"bus_invalida_{patente or 'vacia'}",
                input_data={"patente": patente},
                expected={"status": 400},
                actual={"status": r.status_code})
            assert r.status_code == 400, patente

    def test_crear_duplicada(self, client, admin_headers):
        headers, _ = admin_headers
        assert _crear(client, headers, "BCDF12").status_code == 201
        assert _crear(client, headers, "BCDF12").status_code == 409
        assert _crear(client, headers, "BC-DF12").status_code == 409

    def test_crear_pasajeros_invalidos(self, client, admin_headers):
        headers, _ = admin_headers
        for pasajeros in (0, 500, "cuarenta", True):
            r = _crear(client, headers, "AB1234", pasajeros=pasajeros)
            assert r.status_code == 400, pasajeros


class TestListarBuses:

    def test_listar_incluye_inactivas_y_ordena(self, client, admin_headers):
        headers, _ = admin_headers
        _crear(client, headers, "BCDF12")
        _crear(client, headers, "AB1234")
        assert client.post("/api/admin/buses/2/desactivar", headers=headers).status_code == 200

        r = client.get("/api/admin/buses", headers=headers)
        assert r.status_code == 200
        buses = r.get_json()["buses"]
        assert len(buses) == 2
        assert buses[0]["patente"] == "BCDF12" and buses[0]["activo"] == 1
        assert buses[1]["patente"] == "AB1234" and buses[1]["activo"] == 0


class TestActualizarBus:

    def test_put_patente_y_capacidad(self, client, admin_headers):
        headers, _ = admin_headers
        _crear(client, headers, "AB1234")
        r = client.put("/api/admin/buses/1", json={"patente": "BCDF12", "pasajeros": 30}, headers=headers)
        assert r.status_code == 200
        bus = r.get_json()["bus"]
        assert bus["patente"] == "BCDF12"
        assert bus["pasajeros"] == 30

    def test_put_solo_capacidad_no_toca_patente(self, client, admin_headers):
        headers, _ = admin_headers
        _crear(client, headers, "JB4521")
        r = client.put("/api/admin/buses/1", json={"pasajeros": 50}, headers=headers)
        assert r.status_code == 200
        bus = r.get_json()["bus"]
        assert bus["patente"] == "JB4521"
        assert bus["pasajeros"] == 50

    def test_put_duplicada_de_otro(self, client, admin_headers):
        headers, _ = admin_headers
        _crear(client, headers, "BCDF12")
        _crear(client, headers, "AB1234")
        r = client.put("/api/admin/buses/2", json={"patente": "BCDF12"}, headers=headers)
        assert r.status_code == 409
        # reenviar la propia patente no es duplicada
        r = client.put("/api/admin/buses/2", json={"patente": "AB1234"}, headers=headers)
        assert r.status_code == 200

    def test_put_inexistente(self, client, admin_headers):
        headers, _ = admin_headers
        r = client.put("/api/admin/buses/999", json={"pasajeros": 30}, headers=headers)
        assert r.status_code == 404


class TestActivarDesactivar:

    def test_soft_delete_y_tablet(self, client, admin_headers, chofer_headers):
        a_headers, _ = admin_headers
        c_headers, _ = chofer_headers
        _crear(client, a_headers, "BCDF12")
        _crear(client, a_headers, "AB1234")

        assert client.post("/api/admin/buses/1/desactivar", headers=a_headers).status_code == 200

        buses = client.get("/api/admin/buses", headers=a_headers).get_json()["buses"]
        assert {b["patente"]: b["activo"] for b in buses} == {"BCDF12": 0, "AB1234": 1}

        r = client.get("/api/tablet/buses", headers=c_headers)
        assert r.status_code == 200
        patentes = [b["patente"] for b in r.get_json()["buses"]]
        assert "BCDF12" not in patentes
        assert "AB1234" in patentes

        assert client.post("/api/admin/buses/1/activar", headers=a_headers).status_code == 200
        buses = client.get("/api/admin/buses", headers=a_headers).get_json()["buses"]
        assert {b["patente"]: b["activo"] for b in buses} == {"BCDF12": 1, "AB1234": 1}

    def test_inexistente_404(self, client, admin_headers):
        headers, _ = admin_headers
        assert client.post("/api/admin/buses/999/desactivar", headers=headers).status_code == 404
        assert client.post("/api/admin/buses/999/activar", headers=headers).status_code == 404

    def test_recrear_patente_inactiva_duplicada(self, client, admin_headers):
        headers, _ = admin_headers
        _crear(client, headers, "BCDF12")
        client.post("/api/admin/buses/1/desactivar", headers=headers)
        assert _crear(client, headers, "BCDF12").status_code == 409


class TestPermisos:

    def test_403_pasajero(self, client, auth_headers):
        headers, _ = auth_headers
        assert client.get("/api/admin/buses", headers=headers).status_code == 403
        assert _crear(client, headers, "BCDF12").status_code == 403
        assert client.put("/api/admin/buses/1", json={"pasajeros": 30}, headers=headers).status_code == 403
        assert client.post("/api/admin/buses/1/desactivar", headers=headers).status_code == 403

    def test_403_chofer(self, client, chofer_headers):
        headers, _ = chofer_headers
        assert client.get("/api/admin/buses", headers=headers).status_code == 403
        assert _crear(client, headers, "BCDF12").status_code == 403
