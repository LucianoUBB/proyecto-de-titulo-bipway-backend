# Tests de verificación de email: enlace, expiración (1h) y reenvío.
import json
from datetime import datetime, timedelta, timezone
from conftest import PASSWORD_TEST

from datos import base_datos


def _registrar(client, email="verif@test.com"):
    return client.post("/api/registro", json={
        "rut": "11.111.111-1", "nombre": "Verif Test",
        "password": PASSWORD_TEST, "email": email,
    })


def _datos_verificacion(rut="11.111.111-1"):
    bd = base_datos.bd
    fila = bd._conexion.execute(
        "SELECT email_verificacion_token, email_verificacion_expira, verificado "
        "FROM usuarios WHERE rut = %s",
        (rut,),
    ).fetchone()
    return dict(fila) if fila else None


class TestVerificacionEmail:

    def test_verificar_email_ok(self, client):
        r = _registrar(client)
        assert r.status_code == 201

        fila = _datos_verificacion()
        assert fila and fila["email_verificacion_token"]

        # Expira en ~1 hora (55-65 min)
        expira = datetime.strptime(fila["email_verificacion_expira"], "%Y-%m-%d %H:%M:%S") \
            .replace(tzinfo=timezone.utc)
        minutos = (expira - datetime.now(timezone.utc)).total_seconds() / 60
        assert 55 <= minutos <= 65, f"Expira en {minutos:.0f} min (esperado ~60)"

        r = client.get(f"/api/verificar-email/{fila['email_verificacion_token']}")
        assert r.status_code == 200
        assert b"Correo verificado" in r.data
        assert _datos_verificacion()["verificado"] == 1

    def test_verificar_email_expirado(self, client):
        r = _registrar(client)
        assert r.status_code == 201
        fila = _datos_verificacion()

        pasado = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        bd = base_datos.bd
        bd._conexion.execute(
            "UPDATE usuarios SET email_verificacion_expira = %s WHERE rut = %s",
            (pasado, "11.111.111-1"),
        )
        bd._conexion.commit()

        r = client.get(f"/api/verificar-email/{fila['email_verificacion_token']}")
        assert r.status_code == 400
        assert b"expirado" in r.data.lower() or b"inv" in r.data.lower()

    def test_verificar_email_token_invalido(self, client):
        r = client.get("/api/verificar-email/token-inexistente")
        assert r.status_code == 400

    def test_reenviar_token_nuevo(self, client):
        r = _registrar(client)
        assert r.status_code == 201
        token1 = _datos_verificacion()["email_verificacion_token"]

        r = client.post("/api/reenviar-verificacion", json={"email": "verif@test.com"})
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

        token2 = _datos_verificacion()["email_verificacion_token"]
        assert token2 != token1
