#!/usr/bin/env python3
# Tests basicos de la API BipWay
# Usa fixtures de conftest (app unica + BD de prueba).
import json
from conftest import PASSWORD_TEST


def _registrar_usuario(client, rut="11.111.111-1", nombre="Test User", password=PASSWORD_TEST):
    resp = client.post("/api/registro", json={
        "rut": rut, "nombre": nombre, "password": password, "email": "test@test.com",
    })
    # login_pasajero exige correo verificado; simular la verificación de email
    from datos import base_datos
    bd = base_datos.bd
    bd._conexion.execute("UPDATE usuarios SET verificado = 1 WHERE rut = %s", (rut,))
    bd._conexion.commit()
    return resp


def _login(client, rut="11.111.111-1", password=PASSWORD_TEST):
    return client.post("/api/login/pasajero", json={"rut": rut, "password": password})


def _token_admin(client):
    from datos import base_datos
    from models import Usuario
    import bcrypt
    bd = base_datos.bd
    admin = Usuario(
        rut="00.000.000-0", nombre="Admin Test", tipo_usuario="admin",
        password_hash=bcrypt.hashpw("admin123".encode(), bcrypt.gensalt()).decode(),
        verificado=1,
    )
    bd.crear_usuario(admin)
    bd.crear_billetera(admin.rut, 0.0)
    resp = _login(client, "00.000.000-0", "admin123")
    return json.loads(resp.data)["token"]


class TestAuth:
    def test_registro_ok(self, client):
        resp = _registrar_usuario(client)
        assert resp.status_code == 201
        data = json.loads(resp.data)
        assert data["exito"] is True
        # Registro NO devuelve token (solo exito/mensaje); el token viene del login
        assert "token" not in data
        assert "Registro exitoso" in data.get("mensaje", "")

    def test_registro_password_debil(self, client):
        resp = _registrar_usuario(client, password="test123")
        assert resp.status_code == 400

    def test_registro_sin_password(self, client):
        resp = client.post("/api/registro", json={"rut": "11.111.111-1", "nombre": "Test"})
        assert resp.status_code == 400

    def test_registro_duplicado(self, client):
        _registrar_usuario(client)
        resp = _registrar_usuario(client)
        assert resp.status_code == 409

    def test_login_ok(self, client):
        _registrar_usuario(client)
        resp = _login(client)
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["exito"] is True
        assert "token" in data

    def test_login_password_incorrecto(self, client):
        _registrar_usuario(client)
        resp = _login(client, password="wrong")
        assert resp.status_code == 401

    def test_login_usuario_no_existe(self, client):
        resp = _login(client, rut="99.999.999-9")
        assert resp.status_code == 401

    def test_login_sin_password(self, client):
        _registrar_usuario(client)
        resp = client.post("/api/login/pasajero", json={"rut": "11.111.111-1"})
        assert resp.status_code == 400


class TestUsuario:
    def test_obtener_usuario(self, client):
        resp = _registrar_usuario(client, rut="55.666.777-2", nombre="Juan Test")
        assert resp.status_code == 201
        token = json.loads(_login(client, rut="55.666.777-2").data)["token"]
        resp = client.get("/api/usuario/55.666.777-2", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["usuario"]["nombre"] == "Juan Test"

    def test_obtener_usuario_sin_auth(self, client):
        resp = client.get("/api/usuario/11.111.111-1")
        assert resp.status_code == 401

    def test_obtener_saldo(self, client):
        _registrar_usuario(client)
        token = json.loads(_login(client).data)["token"]
        resp = client.get("/api/saldo", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["saldo"] == 0.0


class TestAdmin:
    def test_crear_chofer(self, client):
        token = _token_admin(client)
        resp = client.post("/api/admin/chofer", json={
            "rut": "88.777.666-0", "nombre": "Chofer Test", "password": PASSWORD_TEST,
            "email": "chofer@test.com",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 201

    def test_crear_chofer_password_debil(self, client):
        token = _token_admin(client)
        resp = client.post("/api/admin/chofer", json={
            "rut": "88.777.666-0", "nombre": "Chofer Debil", "password": "chofer123",
            "email": "chofer@test.com",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 400

    def test_crear_chofer_sin_admin(self, client):
        _registrar_usuario(client, rut="77.666.555-K")
        token = json.loads(_login(client, rut="77.666.555-K").data)["token"]
        resp = client.post("/api/admin/chofer", json={
            "rut": "88.777.666-0", "nombre": "Chofer Test", "password": PASSWORD_TEST,
            "email": "chofer@test.com",
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 403

    def test_listar_choferes(self, client):
        token = _token_admin(client)
        resp = client.get("/api/admin/choferes", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["exito"] is True


class TestViajes:
    def test_viaje_activo_no_tiene(self, client):
        _registrar_usuario(client)
        token = json.loads(_login(client).data)["token"]
        resp = client.get("/api/viaje/activo/11.111.111-1", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["exito"] is False

    def test_subida_qr_invalido(self, client):
        _registrar_usuario(client)
        token = json.loads(_login(client).data)["token"]
        resp = client.post("/api/viaje/subida", json={
            "token_qr": "MALFORMADO", "latitud": -36.611, "longitud": -72.099,
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 400

    def test_subida_qr_expirado(self, client):
        _registrar_usuario(client)
        token = json.loads(_login(client).data)["token"]
        resp = client.post("/api/viaje/subida", json={
            "token_qr": "BUS_001|5|1000000000", "latitud": -36.611, "longitud": -72.099,
        }, headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 400

    def test_historial_vacio(self, client):
        _registrar_usuario(client)
        token = json.loads(_login(client).data)["token"]
        resp = client.get("/api/viaje/historial", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = json.loads(resp.data)
        assert data["viajes"] == []


class TestWebhook:
    def test_webhook_payload_vacio(self, client):
        resp = client.post("/api/webhook/fintoc", json={})
        assert resp.status_code == 400

    def test_webhook_firma_invalida(self, client):
        resp = client.post("/api/webhook/fintoc",
            json={"type": "test", "data": {}},
            headers={"Fintoc-Signature": "invalida"},
            content_type="application/json",
        )
        assert resp.status_code == 401


class TestRoutes:
    def test_swagger_ui(self, client):
        resp = client.get("/docs/")
        assert resp.status_code == 200

    def test_health_check(self, client):
        resp = client.get("/api/saldo")
        assert resp.status_code == 401
