# Tests de Auth: registro, login, tokens, permisos, limites.
import json
from conftest import log_test_data, PASSWORD_TEST


class TestRegistro:

    def test_registro_ok(self, client):
        r = client.post("/api/registro", json={
            "rut": "11.111.111-1", "nombre": "Test User",
            "password": PASSWORD_TEST, "email": "test@test.com",
        })
        d = json.loads(r.data)
        log_test_data("registro_ok",
            input_data={"rut": "11.111.111-1", "nombre": "Test User"},
            expected={"status": 201, "exito": True},
            actual={"status": r.status_code, "exito": d.get("exito")})
        assert r.status_code == 201
        assert d["exito"] is True
        # El mensaje puede variar: "Revisa tu correo" (SMTP OK) o "No se pudo enviar" (SMTP no configurado)
        assert "Registro exitoso" in d.get("mensaje", "")

    def test_registro_sin_password(self, client):
        r = client.post("/api/registro", json={"rut": "11.111.111-1", "nombre": "Test"})
        log_test_data("registro_sin_password",
            input_data={"rut": "11.111.111-1", "nombre": "Test", "password": None},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_registro_duplicado(self, client):
        client.post("/api/registro", json={
            "rut": "11.111.111-1", "nombre": "Test",
            "password": PASSWORD_TEST, "email": "test@test.com",
        })
        r = client.post("/api/registro", json={
            "rut": "11.111.111-1", "nombre": "Test",
            "password": PASSWORD_TEST, "email": "test@test.com",
        })
        log_test_data("registro_duplicado",
            input_data={"rut": "11.111.111-1", "intentos": 2},
            expected={"status": 409},
            actual={"status": r.status_code})
        assert r.status_code == 409

    def test_registro_nombre_vacio(self, client):
        r = client.post("/api/registro", json={
            "rut": "22.222.222-2", "nombre": "", "password": PASSWORD_TEST,
            "email": "vacio@test.com",
        })
        log_test_data("registro_nombre_vacio",
            input_data={"rut": "22.222.222-2", "nombre": ""},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400

    def test_registro_rut_largo(self, client):
        r = client.post("/api/registro", json={
            "rut": "12345678901234567890", "nombre": "Test", "password": PASSWORD_TEST,
        })
        log_test_data("registro_rut_largo",
            input_data={"rut": "12345678901234567890 (20 chars)"},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400, f"Expected 400, got {r.status_code}"

    def test_registro_password_debil(self, client):
        r = client.post("/api/registro", json={
            "rut": "33.333.333-3", "nombre": "Debil", "password": "test123",
            "email": "debil@test.com",
        })
        assert r.status_code == 400


class TestLogin:

    def test_login_ok(self, client):
        # Alta directa en BD (el login legacy no exige email verificado)
        from datos import base_datos
        import bcrypt
        bd = base_datos.bd
        pw = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("11.111.111-1", "Test User", pw, "pasajero", 1, 1),
        )
        bd._conexion.execute(
            "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            ("11.111.111-1", 0.0),
        )
        bd._conexion.commit()

        r = client.post("/api/login/pasajero", json={"rut": "11.111.111-1", "password": "test123"})
        log_test_data("login_ok",
            input_data={"rut": "11.111.111-1", "password": "test123"},
            expected={"status": 200, "exito": True},
            actual={"status": r.status_code, "exito": json.loads(r.data).get("exito")})
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

    def test_login_password_incorrecto(self, client):
        from datos import base_datos
        import bcrypt
        bd = base_datos.bd
        pw = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("11.111.111-1", "Test User", pw, "pasajero", 1, 1),
        )
        bd._conexion.commit()

        r = client.post("/api/login/pasajero", json={"rut": "11.111.111-1", "password": "wrong"})
        log_test_data("login_password_incorrecto",
            input_data={"rut": "11.111.111-1", "password": "wrong"},
            expected={"status": 401},
            actual={"status": r.status_code})
        assert r.status_code == 401

    def test_login_no_existe(self, client):
        r = client.post("/api/login/pasajero", json={"rut": "99.999.999-9", "password": "test123"})
        log_test_data("login_no_existe",
            input_data={"rut": "99.999.999-9 (no existe)"},
            expected={"status": 401},
            actual={"status": r.status_code})
        assert r.status_code == 401

    def test_login_via_personal(self, client, chofer_headers):
        r = client.post("/api/login/chofer", json={"rut": "99.999.999-9", "password": "chofer123"})
        d = json.loads(r.data)
        log_test_data("login_via_personal",
            input_data={"rut": "99.999.999-9 (chofer en tabla personal)"},
            expected={"status": 200, "tipo_usuario": "chofer"},
            actual={"status": r.status_code, "tipo_usuario": d.get("usuario", {}).get("tipo_usuario")})
        assert r.status_code == 200
        assert d["usuario"]["tipo_usuario"] == "chofer"

    def test_login_campos_vacios(self, client):
        r = client.post("/api/login/pasajero", json={"rut": "", "password": ""})
        log_test_data("login_campos_vacios",
            input_data={"rut": "", "password": ""},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400, f"Expected 400, got {r.status_code}"


class TestToken:

    def test_auth_requerido(self, client):
        r = client.get("/api/saldo")
        log_test_data("auth_requerido",
            input_data={"endpoint": "GET /api/saldo", "token": None},
            expected={"status": 401},
            actual={"status": r.status_code})
        assert r.status_code == 401

    def test_token_invalido(self, client):
        r = client.get("/api/saldo", headers={"Authorization": "Bearer invalido"})
        d = json.loads(r.data)
        log_test_data("token_invalido",
            input_data={"token": "invalido"},
            expected={"status": 401, "codigo": "token_invalido"},
            actual={"status": r.status_code, "codigo": d.get("codigo")})
        assert r.status_code == 401
        assert d.get("codigo") == "token_invalido"

    def test_token_expirado(self, client):
        import jwt
        from config import JWT_SECRET_KEY
        from datetime import datetime, timedelta

        payload = {
            "rut": "11.111.111-1",
            "exp": datetime.utcnow() - timedelta(hours=1)
        }
        token_expirado = jwt.encode(payload, JWT_SECRET_KEY, algorithm="HS256")

        r = client.get("/api/saldo", headers={"Authorization": f"Bearer {token_expirado}"})
        d = json.loads(r.data)
        log_test_data("token_expirado",
            input_data={"token": "expirado hace 1 hora"},
            expected={"status": 401, "codigo": "token_expirado"},
            actual={"status": r.status_code, "codigo": d.get("codigo")})
        assert r.status_code == 401
        assert d.get("codigo") == "token_expirado"

    def test_token_firma_invalida(self, client):
        import jwt
        from datetime import datetime, timedelta, timezone

        payload = {
            "rut": "11.111.111-1",
            "session_id": "abc",
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token_falso = jwt.encode(payload, "otra-clave-secreta-distinta", algorithm="HS256")
        r = client.get("/api/saldo", headers={"Authorization": f"Bearer {token_falso}"})
        d = json.loads(r.data)
        assert r.status_code == 401
        assert d.get("codigo") == "token_invalido"

    def test_token_sin_session_id(self, client):
        import jwt
        from config import JWT_SECRET_KEY
        from datetime import datetime, timedelta, timezone

        payload = {
            "user_id": 1,
            "rut": "11.111.111-1",
            "tabla": "usuarios",
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token_viejo = jwt.encode(payload, JWT_SECRET_KEY, algorithm="HS256")
        r = client.get("/api/saldo", headers={"Authorization": f"Bearer {token_viejo}"})
        d = json.loads(r.data)
        log_test_data("token_sin_session_id",
            input_data={"token": "sin session_id"},
            expected={"status": 401, "codigo": "token_antiguo"},
            actual={"status": r.status_code, "codigo": d.get("codigo")})
        assert r.status_code == 401
        assert d.get("codigo") == "token_antiguo"


class TestSesionMultiDevice:

    def _crear_pasajero(self):
        from datos import base_datos
        import bcrypt
        bd = base_datos.bd
        pw = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("55.555.555-5", "Sesion Test", pw, "pasajero", 1, 1),
        )
        bd._conexion.execute(
            "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            ("55.555.555-5", 10000.0),
        )
        bd._conexion.commit()

    def test_login_duplicado_echa_al_primero(self, client):
        self._crear_pasajero()
        creds = {"rut": "55.555.555-5", "password": "test123"}

        r1 = client.post("/api/login/pasajero", json=creds)
        token_a = json.loads(r1.data)["token"]
        assert r1.status_code == 200

        r2 = client.post("/api/login/pasajero", json=creds)
        token_b = json.loads(r2.data)["token"]
        assert r2.status_code == 200
        assert token_a != token_b

        # Token del primer dispositivo ya no sirve
        r_old = client.get("/api/saldo", headers={"Authorization": f"Bearer {token_a}"})
        d_old = json.loads(r_old.data)
        log_test_data("login_duplicado_echa_al_primero",
            input_data={"rut": "55.555.555-5", "logins": 2},
            expected={"status_token_A": 401, "codigo": "sesion_reemplazada", "status_token_B": 200},
            actual={"status_token_A": r_old.status_code, "codigo": d_old.get("codigo"),
                    "status_token_B": client.get("/api/saldo", headers={"Authorization": f"Bearer {token_b}"}).status_code})
        assert r_old.status_code == 401
        assert d_old.get("codigo") == "sesion_reemplazada"

        # Token del segundo dispositivo sigue vivo
        r_new = client.get("/api/saldo", headers={"Authorization": f"Bearer {token_b}"})
        assert r_new.status_code == 200

    def test_logout_limpia_sesion(self, client):
        self._crear_pasajero()
        creds = {"rut": "55.555.555-5", "password": "test123"}
        r = client.post("/api/login/pasajero", json=creds)
        token = json.loads(r.data)["token"]

        r_logout = client.post("/api/logout", headers={"Authorization": f"Bearer {token}"})
        assert r_logout.status_code == 200
        assert json.loads(r_logout.data)["exito"] is True

        r_after = client.get("/api/saldo", headers={"Authorization": f"Bearer {token}"})
        log_test_data("logout_limpia_sesion",
            input_data={"rut": "55.555.555-5", "accion": "logout"},
            expected={"status_logout": 200, "status_after": 401},
            actual={"status_logout": r_logout.status_code, "status_after": r_after.status_code})
        assert r_after.status_code == 401


# Personal (validador): token de jornada (~10h). Usuarios (pasajero): ~24h.
class TestExpiracionPorTabla:

    def _horas_del_token(self, token: str) -> float:
        import jwt
        from config import JWT_SECRET_KEY
        datos = jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])
        return (datos["exp"] - datos["iat"]) / 3600.0

    def test_chofer_expira_en_jornada(self, client, chofer_headers):
        r = client.post("/api/login/chofer", json={"rut": "99.999.999-9", "password": "chofer123"})
        assert r.status_code == 200
        horas = self._horas_del_token(json.loads(r.data)["token"])
        log_test_data("chofer_expira_jornada",
            input_data={"login": "/api/login/chofer"},
            expected={"horas": 10},
            actual={"horas": round(horas, 2)})
        assert 9.9 <= horas <= 10.1

    def test_pasajero_expira_24h(self, client, auth_headers):
        r = client.post("/api/login/pasajero", json={"rut": "11.111.111-1", "password": "test123"})
        assert r.status_code == 200
        horas = self._horas_del_token(json.loads(r.data)["token"])
        assert 23.9 <= horas <= 24.1
