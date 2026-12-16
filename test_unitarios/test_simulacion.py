# Tests de Simulacion: subida/bajada simulada, tarifa minima, limites.
import json
from conftest import log_test_data


class TestSimulacion:

    def test_sim_subida(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        log_test_data("sim_subida",
            input_data={"rut": "11.111.111-1", "tramo_subida": 1},
            expected={"status": 200},
            actual={"status": r.status_code})
        assert r.status_code == 200

    def test_sim_subida_crea_billetera_faltante(self, client, auth_headers):
        # Auto-sanación: usuario sin billetera (caso raro) → se crea al cobrar
        from datos import base_datos
        headers, _ = auth_headers
        bd = base_datos.bd
        bd._conexion.execute(
            "DELETE FROM billetera WHERE rut_usuario = %s", ("11.111.111-1",)
        )
        bd._conexion.commit()

        r = client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        assert r.status_code == 200

        fila = bd._conexion.execute(
            "SELECT saldo FROM billetera WHERE rut_usuario = %s", ("11.111.111-1",)
        ).fetchone()
        assert fila is not None, "la billetera debió recrearse automáticamente"

    def test_sim_subida_user_id_personal_fallback(self, client, auth_headers):
        # El QR de simulación podía mandar un id que pertenece a personal
        # (admin): se cae al pasajero de prueba en vez de fallar con billetera.
        from datos import base_datos
        headers, _ = auth_headers
        bd = base_datos.bd
        bd._conexion.execute("UPDATE personal SET user_id = 1 WHERE rol = 'admin'")
        bd._conexion.execute("UPDATE usuarios SET user_id = NULL WHERE user_id = 1")
        bd._conexion.commit()

        r = client.post("/api/simular/subida", json={
            "user_id_pasajero": 1, "tramo_subida": 1,
        }, headers=headers)
        assert r.status_code == 200
        d = json.loads(r.data)
        assert d.get("monto_cobrado_subida") == 2000.0

    def test_sim_subida_user_id_de_pasajero_real(self, client, auth_headers):
        # Con el id real del pasajero (campo U del QR) se resuelve SU cuenta.
        from datos import base_datos
        headers, _ = auth_headers
        bd = base_datos.bd
        bd._conexion.execute(
            "UPDATE usuarios SET user_id = 7 WHERE rut = %s", ("11.111.111-1",)
        )
        bd._conexion.commit()

        r = client.post("/api/simular/subida", json={
            "user_id_pasajero": 7, "tramo_subida": 1,
        }, headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data).get("monto_cobrado_subida") == 2000.0

    def test_sim_bajada(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 400,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_bajada",
            input_data={"tramo_subida": 1, "tramo_bajada": 400},
            expected={"status": 200, "tramos_recorridos": 399},
            actual={"status": r.status_code, "tramos_recorridos": d.get("tramos_recorridos")})
        assert r.status_code == 200
        assert d["tramos_recorridos"] == 399

    def test_sim_tarifa_minima(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        r_sub = client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        d_sub = json.loads(r_sub.data)
        assert d_sub.get("monto_cobrado_subida") == 2000.0
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 10,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_tarifa_minima",
            input_data={"subida": 1, "bajada": 10, "tramos": 9, "saldo_previo": 5000},
            expected={"cobro_extra": 0.0, "saldo_nuevo": 3000.0},
            actual={"cobro_extra": d.get("tarifa"), "saldo_nuevo": d.get("saldo_nuevo")})
        # Viaje corto: total = mínima (2000); ya cobrada en subida → extra = 0
        # y el saldo solo descontó los2000 de la subida (5000 -2000 =3000)
        assert d.get("tarifa") == 0.0
        assert d.get("saldo_nuevo") == 3000.0

    def test_sim_sin_saldo(self, client, auth_headers):
        from datos import base_datos
        bd = base_datos.bd
        headers, _ = auth_headers
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1",
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 400,
        }, headers=headers)
        saldo = bd.obtener_saldo("11.111.111-1")
        log_test_data("sim_sin_saldo",
            input_data={"saldo_previo": 0, "tramo_bajada": 400},
            expected={"status": 200, "saldo_negativo": True},
            actual={"status": r.status_code, "saldo_negativo": saldo < 0})
        assert r.status_code == 200
        assert saldo < 0

    def test_sim_bajada_larga(self, client, auth_headers):
        from conftest import cargar_matriz_real
        headers, _ = auth_headers
        # Matriz real: ruta completa1→180 (terminal Yungay) = $4.800 (2000 en subida +2800 en bajada)
        cargar_matriz_real(1)
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 1,
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 180,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_bajada_larga",
            input_data={"subida": 1, "bajada": 180, "saldo": 50000, "matriz": "180 nodos reales"},
            expected={"tramos_recorridos": 179, "cobro_extra": 2800},
            actual={"tramos_recorridos": d.get("tramos_recorridos"), "cobro_extra": d.get("tarifa")})
        assert d["tramos_recorridos"] == 179
        assert d.get("tarifa") == 2800, f"Ruta completa debe cobrar2800 de diferencia, obtuvo {d.get('tarifa')}"

    def test_sim_tramos_exactos(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        client.post("/api/simular/subida", json={
            "rut_pasajero": "11.111.111-1", "tramo_subida": 50,
        }, headers=headers)
        r = client.post("/api/simular/bajada", json={
            "rut_pasajero": "11.111.111-1", "tramo_bajada": 51,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("sim_tramos_exactos",
            input_data={"subida": 50, "bajada": 51},
            expected={"tramos_recorridos": 1},
            actual={"tramos_recorridos": d.get("tramos_recorridos")})
        assert d["tramos_recorridos"] == 1


# POST /api/simular/tarifa — estimación con la fórmula real (enteros).
class TestSimularTarifaEstimada:

    def test_estimacion_entero_sin_checkpoints(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/simular/tarifa", json={
            "nodo_subida": 1, "nodo_bajada": 20, "ruta_id": 99,
        }, headers=headers)
        d = json.loads(r.data)
        #1 terminal → inicio1;20 suelto → fin21 →20 unidades × ESCALA ≈17.19 km → tramo:2000 +7.19 ×48.19 =2346.3 → techo2347
        log_test_data("simular_tarifa_estimada",
            input_data={"subida": 1, "bajada": 20, "ruta_id": 99},
            expected={"status": 200, "tarifa": 2347, "tipo": "int"},
            actual={"status": r.status_code, "tarifa": d.get("datos", {}).get("tarifa"),
                    "tipo": type(d.get("datos", {}).get("tarifa")).__name__})
        assert r.status_code == 200
        assert d["exito"] is True
        assert d["datos"]["tarifa"] == 2347
        assert isinstance(d["datos"]["tarifa"], int)

    def test_estimacion_datos_faltantes(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/simular/tarifa", json={"nodo_subida": 5}, headers=headers)
        assert r.status_code == 400

    def test_estimacion_sin_token(self, client):
        r = client.post("/api/simular/tarifa", json={"nodo_subida": 1, "nodo_bajada": 20})
        assert r.status_code == 401
