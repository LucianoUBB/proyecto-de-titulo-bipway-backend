# Tests de Admin: crear choferes, listar, activar/desactivar usuarios y personal.
import json
import bcrypt
from conftest import PASSWORD_TEST

from datos import base_datos


def _crear_chofer_api(client, headers, rut="88.777.666-0", nombre="Chofer Nuevo", email="chofer@test.com"):
    return client.post("/api/admin/chofer", json={
        "rut": rut, "nombre": nombre, "password": PASSWORD_TEST, "email": email,
    }, headers=headers)


class TestAdminChofer:

    def test_crear_chofer(self, client, admin_headers):
        headers, _ = admin_headers
        r = _crear_chofer_api(client, headers)
        assert r.status_code == 201

    def test_crear_chofer_password_debil(self, client, admin_headers):
        headers, _ = admin_headers
        r = client.post("/api/admin/chofer", json={
            "rut": "88.777.666-0", "nombre": "Chofer Debil", "password": "chofer123",
            "email": "chofer@test.com",
        }, headers=headers)
        assert r.status_code == 400

    def test_crear_chofer_sin_admin(self, client, auth_headers):
        headers, _ = auth_headers
        r = _crear_chofer_api(client, headers)
        assert r.status_code == 403

    def test_listar_choferes(self, client, admin_headers, chofer_headers):
        headers, _ = admin_headers
        r = client.get("/api/admin/choferes", headers=headers)
        assert r.status_code == 200
        assert len(json.loads(r.data)["choferes"]) >= 1


class TestAdminUsuarios:

    def test_activar_desactivar(self, client, admin_headers):
        headers, _ = admin_headers
        bd = base_datos.bd
        pw = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("33.444.555-6", "Deactivable User", pw, "pasajero", 1, 1),
        )
        bd._conexion.commit()

        r = client.post("/api/admin/usuario/33.444.555-6/desactivar", headers=headers)
        assert r.status_code == 200
        r = client.post("/api/admin/usuario/33.444.555-6/activar", headers=headers)
        assert r.status_code == 200


class TestPersonalDeshabilitar:

    def test_crear_desactivar_login_403_reactivar(self, client, admin_headers):
        headers, _ = admin_headers
        r = _crear_chofer_api(client, headers)
        assert r.status_code == 201

        r = client.post("/api/admin/personal/88.777.666-0/desactivar", headers=headers)
        assert r.status_code == 200

        d = json.loads(client.get("/api/admin/personal", headers=headers).data)
        fila = [p for p in d["personal"] if p["rut"] == "88.777.666-0"][0]
        assert fila["activo"] == 0
        assert fila["nombre"] == "Chofer Nuevo"  # no borra datos

        r = client.post("/api/login/chofer", json={
            "rut": "88.777.666-0", "password": PASSWORD_TEST,
        })
        assert r.status_code == 403
        assert "desactivada" in json.loads(r.data)["mensaje"].lower()

        r = client.post("/api/admin/personal/88.777.666-0/activar", headers=headers)
        assert r.status_code == 200
        r = client.post("/api/login/chofer", json={
            "rut": "88.777.666-0", "password": PASSWORD_TEST,
        })
        assert r.status_code == 200

    def test_auto_desactivacion_y_permisos(self, client, admin_headers, chofer_headers):
        headers, _ = admin_headers
        # Admin no puede desactivarse a sí mismo
        r = client.post("/api/admin/personal/00.000.000-0/desactivar", headers=headers)
        assert r.status_code == 400
        # Chofer (no admin) no puede desactivar
        ch, _ = chofer_headers
        r = client.post("/api/admin/personal/88.777.666-0/desactivar", headers=ch)
        assert r.status_code == 403
        # RUT inexistente
        r = client.post("/api/admin/personal/99.999.999-0/desactivar", headers=headers)
        assert r.status_code == 404


class TestValidacionesCreacion:

    def test_dv_invalido_400(self, client, admin_headers, auth_headers):
        r = client.post("/api/registro", json={
            "rut": "12.345.678-9", "nombre": "Test", "password": PASSWORD_TEST,
            "email": "a@b.cl",
        })
        assert r.status_code == 400
        assert "dígito verificador" in json.loads(r.data)["mensaje"]

        headers, _ = admin_headers
        r = client.post("/api/admin/chofer", json={
            "rut": "12.345.678-9", "nombre": "Test", "password": PASSWORD_TEST,
            "email": "a@b.cl",
        }, headers=headers)
        assert r.status_code == 400
        r = client.post("/api/admin/personal", json={
            "rut": "12.345.678-9", "nombre": "Test", "password": PASSWORD_TEST,
            "email": "a@b.cl", "sexo": "M",
        }, headers=headers)
        assert r.status_code == 400

    def test_email_invalido_400(self, client, admin_headers):
        headers, _ = admin_headers
        base = {"rut": "22.222.222-2", "nombre": "Test", "password": PASSWORD_TEST}
        # Sin email
        r = client.post("/api/registro", json=base)
        assert r.status_code == 400
        # Formato inválido
        r = client.post("/api/registro", json={**base, "email": "hhh"})
        assert r.status_code == 400
        r = client.post("/api/admin/chofer", json={**base, "email": "hhh"}, headers=headers)
        assert r.status_code == 400
        r = client.post("/api/admin/personal", json={**base, "email": "hhh", "sexo": "M"}, headers=headers)
        assert r.status_code == 400

    def test_nombre_largo(self, client, admin_headers):
        headers, _ = admin_headers
        base = {"rut": "22.222.222-2", "password": PASSWORD_TEST, "email": "n@test.com"}
        r = client.post("/api/registro", json={**base, "nombre": ""})
        assert r.status_code == 400
        r = client.post("/api/registro", json={**base, "nombre": "a" * 51})
        assert r.status_code == 400
        r = client.post("/api/admin/personal", json={**base, "nombre": "a" * 51, "sexo": "M"}, headers=headers)
        assert r.status_code == 400

    def test_sexo_requerido_solo_personal(self, client, admin_headers):
        headers, _ = admin_headers
        base = {"rut": "22.222.222-2", "nombre": "Sexo Test", "password": PASSWORD_TEST,
                "email": "sexo@test.com"}
        # Personal: obligatorio y con catálogo
        r = client.post("/api/admin/personal", json=base, headers=headers)
        assert r.status_code == 400
        r = client.post("/api/admin/personal", json={**base, "sexo": "X"}, headers=headers)
        assert r.status_code == 400
        r = client.post("/api/admin/personal", json={**base, "sexo": "M"}, headers=headers)
        assert r.status_code == 201
        # Registro de pasajero: sigue opcional
        r = client.post("/api/registro", json=base)
        assert r.status_code == 201

    def test_telefono_normalizacion(self, client, admin_headers):
        headers, _ = admin_headers
        base = {"rut": "99.999.999-9", "nombre": "Tel Test", "password": PASSWORD_TEST,
                "email": "tel@test.com", "sexo": "F"}
        # Inválidos
        r = client.post("/api/admin/personal", json={**base, "telefono": "123456789"}, headers=headers)
        assert r.status_code == 400
        r = client.post("/api/admin/personal", json={**base, "telefono": "91234567"}, headers=headers)
        assert r.status_code == 400
        # Válido sin prefijo → se normaliza a +56
        r = client.post("/api/admin/personal", json={**base, "telefono": "912345678"}, headers=headers)
        assert r.status_code == 201
        assert json.loads(r.data)["personal"]["telefono"] == "+56912345678"
        # PUT con dato viejo sin prefijo → normaliza
        r = client.put("/api/admin/personal/99.999.999-9",
                       json={"telefono": "912345678"}, headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data)["personal"]["telefono"] == "+56912345678"
        # Ya con prefijo se acepta
        r = client.put("/api/admin/personal/99.999.999-9",
                       json={"telefono": "+56912345678"}, headers=headers)
        assert r.status_code == 200
