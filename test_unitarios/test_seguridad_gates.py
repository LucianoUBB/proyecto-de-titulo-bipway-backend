# Tests de gates anti-IDOR (auditoría C2): solo el dueño o el personal
# (chofer/admin) pueden operar sobre el RUT indicado en el body.
import json
from datetime import datetime, timezone, timedelta
import bcrypt
from conftest import log_test_data
from servicios.tablet_service import generar_qr_firmado, parsear_qr_firmado
from datos import base_datos


class TestGatesIdor:

    def _insertar_victima(self):
        bd = base_datos.bd
        pw = bcrypt.hashpw(b"victima123", bcrypt.gensalt()).decode()
        bd._conexion.execute(
            "INSERT INTO usuarios (rut, nombre, email, password_hash, tipo_usuario, activo, verificado) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            ("77.777.777-7", "Victima", "victima@test.com", pw, "pasajero", 1, 1),
        )
        bd._conexion.execute(
            "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            ("77.777.777-7", 10000.0),
        )
        bd._conexion.commit()

    def test_pasajero_no_puede_cobrar_a_otro(self, client, auth_headers):
        headers, _ = auth_headers
        self._insertar_victima()
        r = client.post("/api/viaje/subida", json={
            "rut_pasajero": "77.777.777-7",
            "latitud": -36.6, "longitud": -72.1,
        }, headers=headers)
        log_test_data("idor_subida_otro",
            input_data={"llamante": "11.111.111-1", "victima": "77.777.777-7"},
            expected={"status": 403},
            actual={"status": r.status_code})
        assert r.status_code == 403

    def test_pasajero_puede_operar_sobre_si(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        r = client.post("/api/viaje/subida", json={
            "bus_id": 1, "ruta_id": 1, "direccion": "IDA",
            "latitud": -36.6, "longitud": -72.1,
        }, headers=headers)
        log_test_data("idor_subida_propio",
            input_data={"llamante": "11.111.111-1 (dueño)"},
            expected={"status": 201},
            actual={"status": r.status_code})
        assert r.status_code == 201

    def test_chofer_puede_operar_sobre_pasajero(self, client, chofer_headers):
        headers, _ = chofer_headers
        self._insertar_victima()
        r = client.post("/api/viaje/subida", json={
            "rut_pasajero": "77.777.777-7",
            "bus_id": 1, "ruta_id": 1, "direccion": "IDA",
            "latitud": -36.6, "longitud": -72.1,
        }, headers=headers)
        log_test_data("idor_subida_chofer",
            input_data={"llamante": "99.999.999-9 (chofer)", "pasajero": "77.777.777-7"},
            expected={"status": 201},
            actual={"status": r.status_code})
        assert r.status_code == 201

    def test_viaje_activo_dueno_chofer_y_ajeno(self, client, auth_headers, chofer_headers):
        h_p, _ = auth_headers
        h_c, _ = chofer_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=h_p)
        client.post("/api/viaje/subida", json={
            "bus_id": 1, "ruta_id": 1, "direccion": "IDA",
            "latitud": -36.6, "longitud": -72.1,
        }, headers=h_p)

        r_dueno = client.get("/api/viaje/activo/11.111.111-1", headers=h_p)
        r_chofer = client.get("/api/viaje/activo/11.111.111-1", headers=h_c)

        self._insertar_victima()
        r_login = client.post("/api/login/pasajero", json={"rut": "77.777.777-7", "password": "victima123"})
        tok_ajeno = json.loads(r_login.data).get("token", "")
        r_ajeno = client.get(
            "/api/viaje/activo/11.111.111-1",
            headers={"Authorization": f"Bearer {tok_ajeno}"},
        )

        log_test_data("idor_viaje_activo",
            input_data={"dueno": "11.111.111-1", "chofer": "99.999.999-9", "ajeno": "77.777.777-7"},
            expected={"dueno": 200, "chofer": 200, "ajeno": 403},
            actual={"dueno": r_dueno.status_code, "chofer": r_chofer.status_code, "ajeno": r_ajeno.status_code})
        assert r_dueno.status_code == 200
        assert r_chofer.status_code == 200
        assert r_ajeno.status_code == 403


# Auditoría C1/C2 del validador — backend rechaza QRs sin firma y expira futuros.
class TestQrLegacyYExpiracion:

    def test_qr_legacy_sin_firma_rechazado(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/viaje/subida", json={
            "token_qr": "B1|1|I|T1793000000",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("qr_legacy_rechazado",
            input_data={"token_qr": "B1|1|I|T1793000000 (sin firma)"},
            expected={"status": 400, "exito": False, "menciona_firma": True},
            actual={"status": r.status_code, "exito": d.get("exito"),
                    "menciona_firma": "firma" in (d.get("mensaje") or "").lower()})
        assert r.status_code == 400
        assert d["exito"] is False
        assert "firma" in (d.get("mensaje") or "").lower()

    def test_qr_firmado_aceptado_y_futuro_expira(self, client, auth_headers):
        ok = parsear_qr_firmado(generar_qr_firmado(1, 1, "IDA"))
        assert ok["exito"] is True
        assert ok["firmado"] is True

        futuro = (datetime.now(timezone.utc) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        exp = parsear_qr_firmado(generar_qr_firmado(1, 1, "IDA", timestamp=futuro))
        log_test_data("qr_futuro_expira",
            input_data={"futuro": "+10min (ventana 300s)"},
            expected={"exito": False, "mensaje": "QR expirado"},
            actual={"exito": exp.get("exito"), "mensaje": exp.get("mensaje")})
        assert exp["exito"] is False
        assert exp["mensaje"] == "QR expirado"
