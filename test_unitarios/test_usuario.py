# Tests de Usuario: perfil, saldo, cambio de contraseña, limites.
import json
from conftest import log_test_data, PASSWORD_TEST_NUEVA


class TestUsuarioPerfil:

    def test_obtener_usuario(self, client):
        from datos import base_datos
        import bcrypt
        bd = base_datos.bd
        pw = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("55.666.777-8", "Juan", pw, "pasajero", 1, 1),
        )
        bd._conexion.execute(
            "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            ("55.666.777-8", 0.0),
        )
        bd._conexion.commit()

        r = client.post("/api/login/pasajero", json={"rut": "55.666.777-8", "password": "test123"})
        token = json.loads(r.data).get("token", "")
        headers = {"Authorization": f"Bearer {token}"}

        r = client.get("/api/usuario/55.666.777-8", headers=headers)
        d = json.loads(r.data)
        log_test_data("obtener_usuario",
            input_data={"rut": "55.666.777-8"},
            expected={"status": 200, "nombre": "Juan"},
            actual={"status": r.status_code, "nombre": d.get("usuario", {}).get("nombre")})
        assert r.status_code == 200
        assert d["usuario"]["nombre"] == "Juan"


class TestUsuarioSaldo:

    def test_saldo(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 2500}, headers=headers)
        r = client.get("/api/saldo", headers=headers)
        log_test_data("saldo",
            input_data={"recarga": 2500},
            expected={"status": 200, "saldo": 2500.0},
            actual={"status": r.status_code, "saldo": json.loads(r.data).get("saldo")})
        assert r.status_code == 200
        assert json.loads(r.data)["saldo"] == 2500.0

    def test_saldo_sin_recarga(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/saldo", headers=headers)
        log_test_data("saldo_sin_recarga",
            input_data={"recargas": 0},
            expected={"saldo": 0.0},
            actual={"saldo": json.loads(r.data).get("saldo")})
        assert json.loads(r.data)["saldo"] == 0.0

    def test_saldo_acumula_recargas(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 3000}, headers=headers)
        client.post("/api/recarga/test", json={"monto": 2000}, headers=headers)
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        r = client.get("/api/saldo", headers=headers)
        saldo = json.loads(r.data)["saldo"]
        log_test_data("saldo_acumula_recargas",
            input_data={"recargas": [3000, 2000, 5000]},
            expected={"saldo": 10000.0},
            actual={"saldo": saldo})
        assert saldo == 10000.0


class TestUsuarioPassword:

    def test_cambiar_password(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/password", json={
            "password_actual": "test123", "password_nuevo": PASSWORD_TEST_NUEVA,
        }, headers=headers)
        log_test_data("cambiar_password",
            input_data={"password_actual": "test123", "password_nuevo": PASSWORD_TEST_NUEVA},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200
        r2 = client.post("/api/login/pasajero", json={"rut": "11.111.111-1", "password": PASSWORD_TEST_NUEVA})
        assert r2.status_code == 200

    def test_password_incorrecto(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/password", json={
            "password_actual": "wrong", "password_nuevo": PASSWORD_TEST_NUEVA,
        }, headers=headers)
        log_test_data("password_incorrecto",
            input_data={"password_actual": "wrong (incorrecto)", "password_nuevo": PASSWORD_TEST_NUEVA},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400, f"Expected 400, got {r.status_code}: {json.loads(r.data)}"

    def test_password_corto(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/password", json={
            "password_actual": "test123", "password_nuevo": "123",
        }, headers=headers)
        log_test_data("password_corto",
            input_data={"password_nuevo": "123 (3 chars, min 6)"},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400, f"Expected 400, got {r.status_code}: {json.loads(r.data)}"

    def test_password_nuevo_debil(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/password", json={
            "password_actual": "test123", "password_nuevo": "nueva456",
        }, headers=headers)
        assert r.status_code == 400


# PUT /api/usuario/perfil — edición de nombre desde la pantalla 'Mis Datos'.
class TestUsuarioPerfilActualizar:

    def test_actualizar_nombre_ok(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/perfil", json={"nombre": "María Ejemplo"}, headers=headers)
        d = json.loads(r.data)
        log_test_data("actualizar_nombre_ok",
            input_data={"nombre": "María Ejemplo"},
            expected={"status": 200, "exito": True, "nombre": "María Ejemplo"},
            actual={"status": r.status_code, "exito": d.get("exito"), "nombre": d.get("datos", {}).get("nombre")})
        assert r.status_code == 200
        assert d["exito"] is True
        assert d["datos"]["nombre"] == "María Ejemplo"
        # Persistencia en BD
        r2 = client.get("/api/usuario/11.111.111-1", headers=headers)
        assert json.loads(r2.data)["usuario"]["nombre"] == "María Ejemplo"

    def test_nombre_vacio_rechazado(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/perfil", json={"nombre": "   "}, headers=headers)
        log_test_data("actualizar_nombre_vacio",
            input_data={"nombre": "   (blanco)"},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_nombre_largo_rechazado(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.put("/api/usuario/perfil", json={"nombre": "X" * 51}, headers=headers)
        assert r.status_code == 400

    def test_sin_token_rechazado(self, client):
        r = client.put("/api/usuario/perfil", json={"nombre": "Hacker"})
        assert r.status_code == 401


class TestScanNotify:
    """scan-notify/scan-check: regresión del NameError de _scan_events."""

    def test_scan_notify_y_check(self, client, auth_headers):
        headers, _ = auth_headers

        r = client.post("/api/scan-notify", json={"rut": "11.111.111-1"}, headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

        r = client.get("/api/scan-check/11.111.111-1")
        assert r.status_code == 200
        assert json.loads(r.data)["escaneado"] is True

        # El evento se consume: el siguiente check ya no lo ve
        r = client.get("/api/scan-check/11.111.111-1")
        assert json.loads(r.data)["escaneado"] is False
