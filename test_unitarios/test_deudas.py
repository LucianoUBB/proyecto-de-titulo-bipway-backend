# Tests del sistema de deuda: tope 12.000, suspensión por deuda excedida, login siempre permitido.
import json
from conftest import log_test_data

from config import LIMITE_DEUDA
from servicios.tablet_service import generar_qr_firmado


def _bd():
    return __import__('datos.base_datos', fromlist=['bd']).bd


class TestCheckoutSaldoInsuficiente:

    def test_bajada_con_saldo_cero_crea_deuda(self, client, auth_headers):
        headers, _ = auth_headers

        # Crear viaje activo
        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r.status_code == 201

        # Bajar (saldo es 0, tarifa > 0)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)

        data = json.loads(r.data)
        log_test_data("bajada_saldo_cero",
            input_data={"saldo": 0, "esperado": "deuda_creada"},
            expected={"status": 200, "exito": True},
            actual={"status": r.status_code, "exito": data.get("exito")})
        assert r.status_code == 200
        assert data["exito"] is True

        # Verificar que el saldo quedó negativo
        r_saldo = client.get("/api/saldo", headers=headers)
        saldo = json.loads(r_saldo.data)["saldo"]
        assert saldo < 0, f"Saldo debería ser negativo, got {saldo}"

    def test_bajada_con_saldo_insuficiente_crea_deuda(self, client, auth_headers):
        headers, _ = auth_headers

        # Darle un poco de saldo (menos de lo que cuesta un viaje)
        bd = _bd()
        bd.actualizar_saldo("11.111.111-1", 100.0)

        # Crear viaje activo
        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r.status_code == 201

        # Bajar
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)

        data = json.loads(r.data)
        assert r.status_code == 200
        assert data["exito"] is True


class TestTopeDeuda:

    def test_deuda_dentro_del_tope_puede_abordar(self, client, auth_headers):
        headers, _ = auth_headers
        bd = _bd()

        bd.actualizar_saldo("11.111.111-1", -5000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")
        assert bd._obtener_suspension_deuda("11.111.111-1") is False

        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r.status_code == 201

    def test_deuda_excedida_pone_flag_y_bloquea_subida(self, client, auth_headers):
        headers, _ = auth_headers
        bd = _bd()

        bd.actualizar_saldo("11.111.111-1", -13000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")
        assert bd._obtener_suspension_deuda("11.111.111-1") is True

        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)

        data = json.loads(r.data)
        log_test_data("subida_deuda_excedida",
            input_data={"saldo": -13000.0, "limite": LIMITE_DEUDA},
            expected={"status": 402, "requiere_pago": True},
            actual={"status": r.status_code, "requiere_pago": data.get("requiere_pago")})
        assert r.status_code == 402
        assert data["requiere_pago"] is True
        assert "suspendida" in data["mensaje"].lower()

    def test_evaluar_no_quita_flag_con_pago_parcial(self, client, auth_headers):
        headers, _ = auth_headers
        bd = _bd()

        bd.actualizar_saldo("11.111.111-1", -13000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")
        assert bd._obtener_suspension_deuda("11.111.111-1") is True

        # Recarga parcial: saldo pasa a -11.000 (bajo el tope, pero no al día)
        bd.actualizar_saldo("11.111.111-1", -11000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")
        assert bd._obtener_suspension_deuda("11.111.111-1") is True, \
            "Pago parcial no debe reactivar: se exigió pagar la totalidad"

    def test_evaluar_quita_flag_al_pagar_totalidad(self, client, auth_headers):
        headers, _ = auth_headers
        bd = _bd()

        bd.actualizar_saldo("11.111.111-1", -13000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")
        assert bd._obtener_suspension_deuda("11.111.111-1") is True

        # Recarga total: saldo >= 0
        bd.actualizar_saldo("11.111.111-1", 500.0)
        bd.evaluar_suspension_deuda("11.111.111-1")
        assert bd._obtener_suspension_deuda("11.111.111-1") is False

        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r.status_code == 201


class TestLoginNuncaBloqueado:

    def test_login_ok_con_deuda(self, client):
        import bcrypt
        bd = _bd()

        password_hash = bcrypt.hashpw(b"test123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, email, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("22.222.222-2", "Deudor Test", "deudor@test.com", password_hash, "pasajero", 1, 1),
        )
        bd._conexion.execute(
            "INSERT INTO billetera (rut_usuario, saldo, suspension_deuda) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            ("22.222.222-2", -13000.0, 1),
        )
        bd._conexion.commit()

        r = client.post("/api/login/pasajero", json={"rut": "22.222.222-2", "password": "test123"})
        data = json.loads(r.data)

        log_test_data("login_con_deuda_excedida",
            input_data={"rut": "22.222.222-2", "saldo": -13000.0},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200
        assert data.get("token") is not None


class TestVerificarDeudaShape:

    def test_verificar_deuda_shape_nuevo(self, client, auth_headers):
        headers, _ = auth_headers
        bd = _bd()

        bd.actualizar_saldo("11.111.111-1", -2000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")

        r = client.get("/api/usuario/deuda", headers=headers)
        assert r.status_code == 200
        deuda = json.loads(r.data)["deuda"]
        assert deuda["tiene_deuda"] is True
        assert deuda["monto_deuda"] == 2000.0
        assert deuda["suspension_deuda"] is False
        assert "contador_deudas" not in deuda


class TestUsuariosBaneadosEndpoint:

    def test_endpoint_baneados_requiere_auth(self, client):
        r = client.get("/api/tablet/usuarios-baneados")
        assert r.status_code == 401

    def test_endpoint_baneados_retorna_lista(self, client, chofer_headers, auth_headers):
        headers_chofer, _ = chofer_headers
        bd = _bd()

        # Asignar user_id al usuario de prueba (pasajero, no chofer)
        bd._conexion.execute("UPDATE usuarios SET user_id = 1 WHERE rut = '11.111.111-1'")
        bd._conexion.commit()

        bd.actualizar_saldo("11.111.111-1", -13000.0)
        bd.evaluar_suspension_deuda("11.111.111-1")

        r = client.get("/api/tablet/usuarios-baneados", headers=headers_chofer)
        data = json.loads(r.data)

        assert r.status_code == 200
        assert data["exito"] is True
        assert data["total"] >= 1
        assert any(u["id"] == 1 for u in data["baneados"])
