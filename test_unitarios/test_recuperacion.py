# Tests de recuperación de contraseña: solicitud, código, expiración, cambio.
import json
from datetime import datetime, timedelta, timezone
from conftest import PASSWORD_TEST

from datos import base_datos

NUEVA_PASSWORD = "OtraClave1!"


def _registrar(client, email="recupera@test.com"):
    return client.post("/api/registro", json={
        "rut": "11.111.111-1", "nombre": "Recupera Test",
        "password": PASSWORD_TEST, "email": email,
    })


def _datos_reset(rut="11.111.111-1"):
    bd = base_datos.bd
    fila = bd._conexion.execute(
        "SELECT password_reset_token, password_reset_expira FROM usuarios WHERE rut = %s",
        (rut,),
    ).fetchone()
    return dict(fila) if fila else None


class TestRecuperacionPassword:

    def test_solicitud_crea_token(self, client):
        r = _registrar(client)
        assert r.status_code == 201

        r = client.post("/api/recuperar-password", json={"email": "recupera@test.com"})
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

        fila = _datos_reset()
        assert fila and fila["password_reset_token"]

        # Expira en ~60 minutos (55-65)
        expira = datetime.strptime(fila["password_reset_expira"], "%Y-%m-%d %H:%M:%S") \
            .replace(tzinfo=timezone.utc)
        minutos = (expira - datetime.now(timezone.utc)).total_seconds() / 60
        assert 55 <= minutos <= 65, f"Expira en {minutos:.0f} min (esperado ~60)"

    def test_respuesta_generica_sin_enumeracion(self, client):
        _registrar(client)
        r_ok = client.post("/api/recuperar-password", json={"email": "recupera@test.com"})
        r_no = client.post("/api/recuperar-password", json={"email": "nadie@test.com"})
        assert r_ok.status_code == 200 and r_no.status_code == 200
        # Mismo mensaje exista o no el correo (no revela cuentas)
        assert json.loads(r_ok.data)["mensaje"] == json.loads(r_no.data)["mensaje"]

    def test_restablecer_ok_y_login(self, client):
        _registrar(client)
        client.post("/api/recuperar-password", json={"email": "recupera@test.com"})
        token = _datos_reset()["password_reset_token"]

        r = client.post("/api/restablecer-password", json={"token": token, "password": NUEVA_PASSWORD})
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

        # Token de un solo uso: queda limpio
        assert _datos_reset()["password_reset_token"] is None

        # Login con la contraseña nueva (el usuario queda verificado para poder entrar)
        bd = base_datos.bd
        bd._conexion.execute(
            "UPDATE usuarios SET verificado = 1 WHERE rut = %s", ("11.111.111-1",)
        )
        bd._conexion.commit()
        r = client.post("/api/login/pasajero", json={
            "rut": "11.111.111-1", "password": NUEVA_PASSWORD,
        })
        assert r.status_code == 200

    def test_token_invalido(self, client):
        r = client.post("/api/restablecer-password", json={
            "token": "token-que-no-existe", "password": NUEVA_PASSWORD,
        })
        assert r.status_code == 400
        assert b"no es v" in r.data or b"inv" in r.data.lower()

    def test_token_expirado(self, client):
        _registrar(client)
        client.post("/api/recuperar-password", json={"email": "recupera@test.com"})
        token = _datos_reset()["password_reset_token"]

        pasado = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
        bd = base_datos.bd
        bd._conexion.execute(
            "UPDATE usuarios SET password_reset_expira = %s WHERE rut = %s",
            (pasado, "11.111.111-1"),
        )
        bd._conexion.commit()

        r = client.post("/api/restablecer-password", json={"token": token, "password": NUEVA_PASSWORD})
        assert r.status_code == 400

    def test_password_debil_rechazada(self, client):
        _registrar(client)
        client.post("/api/recuperar-password", json={"email": "recupera@test.com"})
        token = _datos_reset()["password_reset_token"]

        r = client.post("/api/restablecer-password", json={"token": token, "password": "123"})
        assert r.status_code == 400

    def test_cambio_password_con_sesion(self, client, auth_headers):
        headers, _ = auth_headers

        # El fixture auth_headers crea el usuario con password "test123"
        r = client.put("/api/usuario/password", json={
            "password_actual": "test123", "password_nuevo": NUEVA_PASSWORD,
        }, headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

        # Login con la contraseña nueva
        r = client.post("/api/login/pasajero", json={
            "rut": "11.111.111-1", "password": NUEVA_PASSWORD,
        })
        assert r.status_code == 200

    def test_cambio_password_actual_incorrecto(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/password", json={
            "password_actual": "ClaveQueNoEs1!", "password_nuevo": NUEVA_PASSWORD,
        }, headers=headers)
        assert r.status_code == 400
