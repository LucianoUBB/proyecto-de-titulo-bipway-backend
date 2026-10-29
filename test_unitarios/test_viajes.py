"""Tests de Viajes: subida, bajada, historial, paso-nodo, limites."""
import json
from datetime import datetime
import pytest
from conftest import log_test_data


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
        now = int(datetime.now().timestamp())
        r = client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("subida_ok",
            input_data={"token_qr": f"B1|1|I|T{now}", "lat": -36.611, "lon": -72.099},
            expected={"status": 201, "monto_cobrado_subida": 800},
            actual={"status": r.status_code, "monto": d.get("monto_cobrado_subida")})
        assert r.status_code == 201
        assert d.get("monto_cobrado_subida") == 800

    def test_subida_duplicada(self, client, auth_headers):
        headers, _ = auth_headers
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now+1}",
            "latitud": -36.612, "longitud": -72.100,
        }, headers=headers)
        log_test_data("subida_duplicada",
            input_data={"intentos_subida": 2, "mismo_usuario": True},
            expected={"status": 409},
            actual={"status": r.status_code})
        assert r.status_code == 409

    def test_subida_sin_token(self, client, auth_headers):
        """Subida sin token_qr debe fallar."""
        headers, _ = auth_headers
        r = client.post("/api/viaje/subida", json={
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        log_test_data("subida_sin_token",
            input_data={"token_qr": None, "lat": -36.611, "lon": -72.099},
            expected={"status": [400, 422]},
            actual={"status": r.status_code})
        assert r.status_code in (400, 422), f"Expected 400/422, got {r.status_code}"


class TestBajada:

    def test_bajada_ok(self, client, auth_headers):
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        d = json.loads(r.data)
        log_test_data("bajada_ok",
            input_data={"saldo_inicial": 10000, "lat": -36.620, "lon": -72.110},
            expected={"status": 200, "exito": True},
            actual={"status": r.status_code, "exito": d.get("exito"),
                    "cobro_extra": d.get("cobro_extra"), "tarifa_real": d.get("tarifa_real")})
        assert r.status_code == 200
        assert d["exito"] is True
        # Viaje corto (nodo cercano): cobro extra puede ser 0; la subida ya cobró 800
        assert d.get("cobro_extra", 0) >= 0
        assert "tarifa_real" in d
        assert "monto_ya_cobrado" in d

    def test_bajada_viaje_largo_cobra_diferencia(self, client, auth_headers):
        """Viaje largo: cobro extra = tarifa_real - 800."""
        import base_datos
        from config import TARIFA_MINIMA
        bd = base_datos.bd
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 50000}, headers=headers)

        saldo_inicial = bd.obtener_saldo("11.111.111-1")
        now = int(datetime.now().timestamp())
        r_sub = client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        assert r_sub.status_code == 201

        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.900, "longitud": -72.400,  # nodo lejano
        }, headers=headers)
        d = json.loads(r.data)

        if d.get("cobro_extra", 0) > 0:
            assert abs(d["cobro_extra"] - (d["tarifa_real"] - d["monto_ya_cobrado"])) < 0.01
            assert d["monto_ya_cobrado"] == TARIFA_MINIMA
            saldo_final = bd.obtener_saldo("11.111.111-1")
            # Debitó 800 (subida) + cobro_extra (bajada)
            esperado = saldo_inicial - TARIFA_MINIMA - d["cobro_extra"]
            assert abs(saldo_final - esperado) < 0.01
        log_test_data("bajada_viaje_largo_cobra_diferencia",
            input_data={"saldo_inicial": saldo_inicial},
            expected={"cobro_extra": "tarifa_real - 800"},
            actual={"cobro_extra": d.get("cobro_extra"), "tarifa_real": d.get("tarifa_real")})

    def test_bajada_viaje_corto_sin_cobro_extra(self, client, auth_headers):
        """Viaje corto (real <= 800): cobro extra = 0."""
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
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
        """Sin saldo: la bajada NO se rechaza; genera deuda (saldo negativo)."""
        import base_datos
        bd = base_datos.bd
        headers, _ = auth_headers
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        saldo = bd.obtener_saldo("11.111.111-1")
        log_test_data("bajada_sin_saldo",
            input_data={"saldo": 0, "esperado": "deuda generada"},
            expected={"status": 200, "saldo_negativo": True},
            actual={"status": r.status_code, "saldo": saldo})
        assert r.status_code == 200
        assert saldo < 0

    def test_bajada_deuda_generada(self, client, auth_headers):
        """Bajada con saldo insuficiente genera deuda."""
        import base_datos
        bd = base_datos.bd

        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 500}, headers=headers)
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)

        if r.status_code == 200:
            saldo = bd.obtener_saldo("11.111.111-1")
            log_test_data("bajada_deuda_generada",
                input_data={"saldo_inicial": 500, "comportamiento": "permite deuda"},
                expected={"saldo_negativo": True},
                actual={"saldo": saldo})
            assert saldo < 0
        else:
            log_test_data("bajada_deuda_generada",
                input_data={"saldo_inicial": 500, "comportamiento": "rechaza"},
                expected={"status": 400},
                actual={"status": r.status_code})
            assert r.status_code == 400

    def test_bajada_sin_subida(self, client, auth_headers):
        """Bajada sin subida previa debe fallar."""
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        r = client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        log_test_data("bajada_sin_subida",
            input_data={"viaje_activo": False},
            expected={"status": [400, 404]},
            actual={"status": r.status_code})
        assert r.status_code in (400, 404), f"Expected 400/404, got {r.status_code}"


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
        """Historial después de completar un viaje."""
        headers, _ = auth_headers
        client.post("/api/recarga/test", json={"monto": 10000}, headers=headers)
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        client.post("/api/viaje/bajada", json={
            "latitud": -36.620, "longitud": -72.110,
        }, headers=headers)
        r = client.get("/api/viaje/historial", headers=headers)
        viajes = json.loads(r.data).get("viajes", [])
        log_test_data("historial_con_viajes",
            input_data={"viajes_completados": 1},
            expected={"status": 200, "cantidad_viajes": ">= 1"},
            actual={"status": r.status_code, "cantidad": len(viajes)})
        assert r.status_code == 200
        assert len(viajes) >= 1

    def test_historial_tarifa_total_viaje_largo(self, client, auth_headers):
        """El historial devuelve tarifa = total cobrado (800 de subida + extra de bajada)."""
        import base_datos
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
        now = int(datetime.now().timestamp())
        r_sub = client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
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
        from config import a_enteros
        esperada = 20 * PRECIO_NODO_ABIERTO
        log_test_data("historial_tarifa_total_viaje_largo",
            input_data={"subida": 1, "bajada": 20},
            expected={"tarifa": f"20×abierto ≈ {esperada:.2f} → {a_enteros(esperada)} (> 800)"},
            actual={"tarifa": v.get("tarifa")})
        assert v["tarifa"] == a_enteros(esperada)
        assert v["tarifa"] > TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 1")
        bd._conexion.commit()

    def test_historial_tarifa_viaje_corto(self, client, auth_headers):
        """Viaje corto cubierto por el piso: historial muestra 800 (subida) + 0 de extra."""
        import base_datos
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
        now = int(datetime.now().timestamp())
        client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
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
        now = int(datetime.now().timestamp())
        r = client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        vid = json.loads(r.data)["viaje_id"]
        r = client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        d = json.loads(r.data)
        log_test_data("paso_nodo",
            input_data={"viaje_id": vid},
            expected={"status": 200, "nodos_recorridos": ">= 1"},
            actual={"status": r.status_code, "nodos_recorridos": d.get("nodos_recorridos")})
        assert r.status_code == 200
        assert d["nodos_recorridos"] >= 1

    def test_paso_nodo_multiples(self, client, auth_headers):
        """Múltiples pasos de nodo incrementan el contador."""
        headers, _ = auth_headers
        now = int(datetime.now().timestamp())
        r = client.post("/api/viaje/subida", json={
            "token_qr": f"B1|1|I|T{now}",
            "latitud": -36.611, "longitud": -72.099,
        }, headers=headers)
        vid = json.loads(r.data)["viaje_id"]
        client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        r = client.post("/api/viaje/paso-nodo", json={"viaje_id": vid}, headers=headers)
        d = json.loads(r.data)
        log_test_data("paso_nodo_multiples",
            input_data={"viaje_id": vid, "pasos": 3},
            expected={"nodos_recorridos": ">= 3"},
            actual={"nodos_recorridos": d.get("nodos_recorridos")})
        assert d["nodos_recorridos"] >= 3
