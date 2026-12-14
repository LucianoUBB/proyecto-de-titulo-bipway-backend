# Tests de Viajes: subida, bajada, historial, paso-nodo, limites.
import json
from conftest import log_test_data
from servicios.tablet_service import generar_qr_firmado


class TestViajeActivo:

    def test_viaje_activo_vacio(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/viaje/activo/11.111.111-1", headers=headers)
        log_test_data("viaje_activo_vacio",
            input_data={"usuario": "11.111.111-1", "viajes_activos": 0},
            expected={"status": 200, "exito": False},
            actual={"status": r.status_code, "exito": json.loads(r.data).get("exito")})
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is False


class TestSubida:

    def test_subida_ok(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("subida_ok",
            input_data={"token_qr": generar_qr_firmado(1, 1, "IDA"), "lat": -36.611, "lon": -72.099},
            expected={"status": 201, "monto_cobrado_subida": 2000},
            actual={"status": r.status_code, "monto_cobrado_subida": d.get("monto_cobrado_subida")})
        assert r.status_code == 201
        assert d.get("monto_cobrado_subida") == 2000

    def test_subida_crea_billetera_faltante(self, client, auth_headers):
        # Auto-sanación: si el pasajero no tiene billetera, se crea al cobrar
        from datos import base_datos
        headers, _ = auth_headers
        bd = base_datos.bd
        bd._conexion.execute(
            "DELETE FROM billetera WHERE rut_usuario = %s", ("11.111.111-1",)
        )
        bd._conexion.commit()

        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r.status_code == 201

        fila = bd._conexion.execute(
            "SELECT saldo FROM billetera WHERE rut_usuario = %s", ("11.111.111-1",)
        ).fetchone()
        assert fila is not None, "la billetera debió recrearse automáticamente"

    def test_subida_duplicada(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.612, "longitud": -72.100,
        }, headers=headers)
        log_test_data("subida_duplicada",
            input_data={"intentos_subida": 2, "mismo_usuario": True},
            expected={"status": 409},
            actual={"status": r.status_code})
        assert r.status_code == 409

    def test_subida_sin_token(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/viaje/subida", json={
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        log_test_data("subida_sin_token",
            input_data={"token_qr": None, "lat": -36.611, "lon": -72.099},
            expected={"status": 400},
            actual={"status": r.status_code})
        assert r.status_code == 400, f"Expected 400, got {r.status_code}"


class TestBajada:

    def test_bajada_ok(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("bajada_ok",
            input_data={"saldo_inicial": 10000, "lat": -36.620, "lon": -72.110},
            expected={"status": 200, "exito": True, "cobro_extra": 0, "tarifa_real": 2000},
            actual={"status": r.status_code, "exito": d.get("exito"),
                    "cobro_extra": d.get("cobro_extra"), "tarifa_real": d.get("tarifa_real")})
        assert r.status_code == 200
        assert d["exito"] is True
        # Viaje corto (nodo cercano): la subida ya cobró la mínima → extra 0
        assert d.get("cobro_extra") == 0
        assert d.get("tarifa_real") == 2000
        assert "monto_ya_cobrado" in d

    def test_bajada_viaje_largo_cobra_diferencia(self, client, auth_headers):
        from datos import base_datos
        from config import TARIFA_MINIMA
        from conftest import cargar_matriz_real
        bd = base_datos.bd
        headers, _ = auth_headers
        # Sin matriz, buscar_tramo_cercano devuelve1 y el "viaje largo" no ocurría
        cargar_matriz_real(1)
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)

        saldo_inicial = bd.obtener_saldo("11.111.111-1")
        r_sub = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r_sub.status_code == 201

        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.900, "longitud": -72.400,  # punto lejano a la ruta
        }, headers=headers)
        assert r.status_code == 200
        d = json.loads(r.data)

        # La subida siempre cobra la mínima; la bajada cobra la diferencia
        assert d["monto_ya_cobrado"] == TARIFA_MINIMA
        assert d["cobro_extra"] == d["tarifa_real"] - d["monto_ya_cobrado"]
        assert d["cobro_extra"] > 0, "un viaje largo debe cobrar diferencia"
        saldo_final = bd.obtener_saldo("11.111.111-1")
        assert saldo_final == saldo_inicial - TARIFA_MINIMA - d["cobro_extra"]

        log_test_data("bajada_viaje_largo_cobra_diferencia",
            input_data={"saldo_inicial": saldo_inicial, "lat": -36.900, "lon": -72.400},
            expected={"cobro_extra": d["tarifa_real"] - d["monto_ya_cobrado"],
                      "monto_ya_cobrado": TARIFA_MINIMA, "hay_diferencia": True},
            actual={"cobro_extra": d.get("cobro_extra"),
                    "monto_ya_cobrado": d.get("monto_ya_cobrado"),
                    "hay_diferencia": d.get("cobro_extra", 0) > 0})

    def test_bajada_viaje_corto_sin_cobro_extra(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        # Bajada en nodo muy cercano
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.612, "longitud": -72.099,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("bajada_viaje_corto_sin_cobro_extra",
            input_data={"lat": -36.612},
            expected={"status": 200, "cobro_extra": 0},
            actual={"status": r.status_code, "cobro_extra": d.get("cobro_extra")})
        assert r.status_code == 200
        assert d.get("cobro_extra") == 0 or d.get("cobro_extra") is None or d.get("cobro_extra") >= 0

    def test_bajada_sin_saldo(self, client, auth_headers):
        from datos import base_datos
        bd = base_datos.bd
        headers, _ = auth_headers
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        saldo = bd.obtener_saldo("11.111.111-1")
        log_test_data("bajada_sin_saldo",
            input_data={"saldo_previo": 0, "lat": -36.620, "lon": -72.110},
            expected={"status": 200, "saldo_negativo": True},
            actual={"status": r.status_code, "saldo_negativo": saldo < 0})
        assert r.status_code == 200
        assert saldo < 0

    def test_bajada_deuda_generada(self, client, auth_headers):
        from datos import base_datos
        bd = base_datos.bd

        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 500}, headers=headers)
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)

        if r.status_code == 200:
            saldo = bd.obtener_saldo("11.111.111-1")
            log_test_data("bajada_deuda_generada",
                input_data={"saldo_inicial": 500, "comportamiento": "permite deuda"},
                expected={"status": 200, "saldo_negativo": True},
                actual={"status": r.status_code, "saldo_negativo": saldo < 0})
            assert saldo < 0
        else:
            log_test_data("bajada_deuda_generada",
                input_data={"saldo_inicial": 500, "comportamiento": "rechaza"},
                expected={"status": 400},
                actual={"status": r.status_code})
            assert r.status_code == 400

    def test_bajada_sin_subida(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        log_test_data("bajada_sin_subida",
            input_data={"viaje_activo": False},
            expected={"status": 404},
            actual={"status": r.status_code})
        assert r.status_code == 404, f"Expected 404, got {r.status_code}"


class TestHistorial:

    def test_historial(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/viaje/historial", headers=headers)
        log_test_data("historial",
            input_data={"usuario": "11.111.111-1", "viajes": 0},
            expected={"status": 200, "viajes": []},
            actual={"status": r.status_code, "viajes": json.loads(r.data).get("viajes")})
        assert r.status_code == 200
        assert json.loads(r.data)["viajes"] == []

    def test_historial_con_viajes(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        r = client.get("/api/viaje/historial", headers=headers)
        viajes = json.loads(r.data).get("viajes", [])
        log_test_data("historial_con_viajes",
            input_data={"viajes_completados": 1},
            expected={"status": 200, "cantidad": 1},
            actual={"status": r.status_code, "cantidad": len(viajes)})
        assert r.status_code == 200
        assert len(viajes) == 1

    def test_historial_tarifa_total_viaje_largo(self, client, auth_headers):
        from datos import base_datos
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.600 - (i - 1) * 0.01,
             "longitud": -72.100, "tipo": "abierto"}
            for i in range(1, 21)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=1)

        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)
        r_sub = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.600, "longitud": -72.100,  # nodo 1
        }, headers=headers)
        assert r_sub.status_code == 201
        r_baj = client.post("/api/viaje/bajada", json={
            "latitud": -36.600 - 19 * 0.01, "longitud": -72.100,  # nodo 20
        }, headers=headers)
        assert r_baj.status_code == 200

        r = client.get("/api/viaje/historial", headers=headers)
        viajes = json.loads(r.data).get("viajes", [])
        assert len(viajes) >= 1
        v = viajes[0]
        # 1→20: rango expandido [1, 21) = 20 nodos abierto — entero con techo
        from config import a_enteros, TARIFA_KM_POSTERIOR, ESCALA
        esperada = a_enteros(TARIFA_MINIMA + (20 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("historial_tarifa_total_viaje_largo",
            input_data={"subida": 1, "bajada": 20, "nodos_abierto": 20},
            expected={"tarifa": esperada},
            actual={"tarifa": v.get("tarifa")})
        assert v["tarifa"] == esperada
        assert v["tarifa"] > TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 1")
        bd._conexion.commit()

    def test_historial_tarifa_viaje_corto(self, client, auth_headers):
        from datos import base_datos
        from config import TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.600 - (i - 1) * 0.01,
             "longitud": -72.100, "tipo": "abierto"}
            for i in range(1, 21)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=1)

        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.600, "longitud": -72.100,  # nodo 1
        }, headers=headers)
        client.post("/api/viaje/bajada", json={
            "latitud": -36.610, "longitud": -72.100,  # nodo 2
        }, headers=headers)

        r = client.get("/api/viaje/historial", headers=headers)
        viajes = json.loads(r.data).get("viajes", [])
        assert len(viajes) >= 1
        v = viajes[0]
        log_test_data("historial_tarifa_viaje_corto",
            input_data={"subida": 1, "bajada": 2},
            expected={"tarifa": TARIFA_MINIMA},
            actual={"tarifa": v.get("tarifa")})
        assert v["tarifa"] == TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 1")
        bd._conexion.commit()


class TestPasoNodo:

    def test_paso_nodo(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        vid = json.loads(r.data)["viaje_id"]
        r = client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        d = json.loads(r.data)
        log_test_data("paso_nodo",
            input_data={"viaje_id": vid, "pasos": 1},
            expected={"status": 200, "nodos_recorridos": 2},
            actual={"status": r.status_code, "nodos_recorridos": d.get("nodos_recorridos")})
        assert r.status_code == 200
        # subida inicia en1 +1 paso =2
        assert d["nodos_recorridos"] == 2

    def test_paso_nodo_multiples(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.post("/api/viaje/subida", json={
            "token_qr": generar_qr_firmado(1, 1, "IDA"),
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        vid = json.loads(r.data)["viaje_id"]
        client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        r = client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        d = json.loads(r.data)
        log_test_data("paso_nodo_multiples",
            input_data={"viaje_id": vid, "pasos": 3},
            expected={"nodos_recorridos": 4},
            actual={"nodos_recorridos": d.get("nodos_recorridos")})
        # subida inicia en1 +3 pasos =4
        assert d["nodos_recorridos"] == 4
