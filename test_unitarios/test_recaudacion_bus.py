# Tests de Recaudacion por Bus: independencia por bus, reportes, seleccion de buses.
import json
from datos import base_datos
import bcrypt
from datetime import datetime, timedelta
from conftest import log_test_data, PASSWORD_TEST, registrar_y_login_pasajero


# =====================================================
# Helpers
# =====================================================

# Crea chofer y bus en la BD de prueba, retorna (headers, token).
def _setup_chofer_y_bus(client, chofer_rut="99.999.999-9", bus_id=1):
    bd = base_datos.bd
    password_hash = bcrypt.hashpw(b"chofer123", bcrypt.gensalt()).decode()
    bd._conexion.execute(
        "INSERT INTO personal (rut, nombre, password_hash, rol) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (chofer_rut, "Chofer Test", password_hash, "chofer"),
    )
    bd._conexion.execute(
        "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
        (bus_id, f"TEST-{bus_id:03d}", 40),
    )
    bd._conexion.commit()
    r = client.post("/api/login/chofer", json={"rut": chofer_rut, "password": "chofer123"})
    token = json.loads(r.data).get("token", "")
    return {"Authorization": f"Bearer {token}"}, token


# Crea un viaje completado con bus_id y tarifa asociada.
def _crear_viaje_con_bus(client, bus_id, ruta_id=1, monto=800.0):
    bd = base_datos.bd
    rut = "11.111.111-1"
    registrar_y_login_pasajero(client, rut, PASSWORD_TEST)
    r = client.post("/api/login/pasajero", json={"rut": rut, "password": PASSWORD_TEST})
    token = json.loads(r.data).get("token", "")
    client.post("/api/recarga/test", json={"monto": 10000},
                headers={"Authorization": f"Bearer {token}"})
    viaje_id = bd.insertar_viaje(
        rut_usuario=rut, id_ruta=ruta_id, token_qr=f"B{bus_id}|{ruta_id}|I|T0",
        tramo_subida=1, bus_id=bus_id,
    )
    bd.finalizar_viaje(viaje_id, tramo_bajada=10, nodos_recorridos=10)
    if monto:
        bd.crear_tarifa(id_viaje=viaje_id, tramos_recorridos=10, costo_tramo=monto)
    return viaje_id


# Viaje completado en un bus SIN tarifa (cuenta en conteo, suma 0).
def _crear_viaje_sin_tarifa(client, bus_id, ruta_id=1, token_qr=None):
    bd = base_datos.bd
    rut = "11.111.111-1"
    registrar_y_login_pasajero(client, rut, PASSWORD_TEST)
    viaje_id = bd.insertar_viaje(
        rut_usuario=rut, id_ruta=ruta_id,
        token_qr=token_qr or f"B{bus_id}|{ruta_id}|I|T1",
        tramo_subida=1, bus_id=bus_id,
    )
    bd.finalizar_viaje(viaje_id, tramo_bajada=10, nodos_recorridos=10)
    return viaje_id


# Registra un pasajero, lo loguea y le hace recarga. Retorna headers + token.
def _registrar_y_recargar(client, rut="11.111.111-1", monto=50000):
    headers, token = registrar_y_login_pasajero(client, rut, PASSWORD_TEST)
    if monto > 0:
        client.post("/api/recarga/test", json={"monto": monto}, headers=headers)
    return headers, token


# =====================================================
# Suite 1: Recaudacion independiente por bus
# =====================================================

class TestRecaudacionPorBus:

    def test_recaudacion_por_bus(self, client):
        h1, _ = _setup_chofer_y_bus(client, "99.999.999-9", bus_id=1)
        h2, _ = _setup_chofer_y_bus(client, "88.888.888-8", bus_id=2)

        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=h1)
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 2}, headers=h2)

        bus_1_monto = 800.0
        bus_2_monto = 1600.0
        # Bus 1: 2 viajes completados (1 con tarifa $800, 1 sin tarifa → suma $800)
        _crear_viaje_con_bus(client, bus_id=1, monto=bus_1_monto)
        _crear_viaje_sin_tarifa(client, bus_id=1)
        # Bus 2: 1 viaje con tarifa $1600
        _crear_viaje_con_bus(client, bus_id=2, monto=bus_2_monto)

        bd = base_datos.bd
        rec1 = bd.recaudacion_jornada("99.999.999-9")
        rec2 = bd.recaudacion_jornada("88.888.888-8")
        log_test_data("recaudacion_por_bus",
            input_data={"bus_1_monto": bus_1_monto, "bus_2_monto": bus_2_monto},
            expected={"bus_1": bus_1_monto, "bus_2": bus_2_monto},
            actual={"bus_1": rec1, "bus_2": rec2})
        assert rec1 == bus_1_monto, f"Bus 1 esperaba ${bus_1_monto}, got ${rec1}"
        assert rec2 == bus_2_monto, f"Bus 2 esperaba ${bus_2_monto}, got ${rec2}"

    def test_conteo_por_bus(self, client):
        h1, _ = _setup_chofer_y_bus(client, "99.999.999-9", bus_id=1)
        h2, _ = _setup_chofer_y_bus(client, "88.888.888-8", bus_id=2)

        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=h1)
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 2}, headers=h2)

        _crear_viaje_con_bus(client, bus_id=1, monto=400.0)
        _crear_viaje_con_bus(client, bus_id=1, monto=400.0)
        _crear_viaje_con_bus(client, bus_id=2, monto=1600.0)

        bd = base_datos.bd
        cnt1 = bd.contar_viajes_jornada("99.999.999-9")
        cnt2 = bd.contar_viajes_jornada("88.888.888-8")
        log_test_data("conteo_por_bus",
            input_data={"bus_1_viajes": 2, "bus_2_viajes": 1},
            expected={"bus_1": 2, "bus_2": 1},
            actual={"bus_1": cnt1, "bus_2": cnt2})
        assert cnt1 == 2, f"Bus 1 esperaba 2 viajes, got {cnt1}"
        assert cnt2 == 1, f"Bus 2 esperaba 1 viaje, got {cnt2}"

    def test_viaje_sin_bus_id(self, client):
        ct, _ = _setup_chofer_y_bus(client, "99.999.999-9", bus_id=1)
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=ct)

        bd = base_datos.bd
        rut = "11.111.111-1"
        r = client.post("/api/registro", json={
            "rut": rut, "nombre": "Test User", "password": PASSWORD_TEST,
            "email": "111111111@test.com",
        })
        assert r.status_code == 201
        bd._conexion.execute("UPDATE usuarios SET verificado=1 WHERE rut=%s", (rut,))
        bd._conexion.commit()
        r = client.post("/api/login/pasajero", json={"rut": rut, "password": PASSWORD_TEST})
        token = json.loads(r.data).get("token", "")
        client.post("/api/recarga/test", json={"monto": 10000},
                    headers={"Authorization": f"Bearer {token}"})

        viaje_id = bd.insertar_viaje(
            rut_usuario=rut, id_ruta=1, token_qr="legacy",
            tramo_subida=1, bus_id=None,
        )
        bd.finalizar_viaje(viaje_id, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje_id, tramos_recorridos=10, costo_tramo=800.0)

        rec = bd.recaudacion_jornada("99.999.999-9")
        log_test_data("viaje_sin_bus_id",
            input_data={"bus_id": None},
            expected={"recaudacion": 0.0},
            actual={"recaudacion": rec})
        assert rec == 0.0, f"Esperaba $0 (viaje sin bus_id excluido), got ${rec}"


# =====================================================
# Suite 2: Reportes de recaudacion por bus
# =====================================================

class TestReportesRecaudacion:

    def test_recaudacion_diaria_por_bus(self, client):
        bd = base_datos.bd
        bd._conexion.execute(
            "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (1, "TEST-001", 40),
        )
        bd._conexion.commit()
        h, _ = _registrar_y_recargar(client, monto=50000)

        viaje1 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T0",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje1, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje1, tramos_recorridos=10, costo_tramo=800.0)

        ayer = datetime.now() - timedelta(days=1)
        viaje2 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T1",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje2, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje2, tramos_recorridos=10, costo_tramo=1200.0)
        inicio_ayer = ayer.strftime("%Y-%m-%d") + "T10:00:00"
        bd._conexion.execute(
            "UPDATE viajes SET fecha_hora_inicio = %s WHERE id = %s",
            (inicio_ayer, viaje2),
        )
        bd._conexion.commit()

        inicio = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        fin = datetime.now().strftime("%Y-%m-%d")
        datos = bd.recaudacion_diaria_por_bus(inicio, fin)
        log_test_data("recaudacion_diaria_por_bus",
            input_data={"rango": f"{inicio}..{fin}"},
            expected={"dias": 2},
            actual={"dias": len(datos)})
        assert len(datos) == 2, f"Esperaba 2 dias, got {len(datos)}"

    def test_recaudacion_mensual_por_bus(self, client):
        bd = base_datos.bd
        bd._conexion.execute(
            "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (1, "TEST-001", 40),
        )
        bd._conexion.commit()
        h, _ = _registrar_y_recargar(client, monto=50000)

        viaje1 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T0",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje1, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje1, tramos_recorridos=10, costo_tramo=1200.0)

        mes_pasado = datetime.now() - timedelta(days=30)
        viaje2 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T1",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje2, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje2, tramos_recorridos=10, costo_tramo=800.0)
        bd._conexion.execute(
            "UPDATE viajes SET fecha_hora_inicio = %s WHERE id = %s",
            (mes_pasado.strftime("%Y-%m-%d") + "T10:00:00", viaje2),
        )
        bd._conexion.commit()

        anio = datetime.now().strftime("%Y")
        datos = bd.recaudacion_mensual_por_bus(anio)
        log_test_data("recaudacion_mensual_por_bus",
            input_data={"anio": anio},
            expected={"meses": 2},
            actual={"meses": len(datos)})
        # Exactamente2 meses: el viaje de este mes y el del mes pasado (BD limpia)
        assert len(datos) == 2, f"Esperaba2 meses, got {len(datos)}"

    def test_recaudacion_anual_por_bus(self, client):
        bd = base_datos.bd
        bd._conexion.execute(
            "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (1, "TEST-001", 40),
        )
        bd._conexion.commit()
        h, _ = _registrar_y_recargar(client, monto=50000)

        anio_actual = str(datetime.now().year)
        viaje1 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T0",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje1, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje1, tramos_recorridos=10, costo_tramo=2000.0)
        bd._conexion.execute(
            "UPDATE viajes SET fecha_hora_inicio = %s WHERE id = %s",
            (anio_actual + "-06-15T10:00:00", viaje1),
        )

        anio_anterior = str(datetime.now().year - 1)
        viaje2 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T1",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje2, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje2, tramos_recorridos=10, costo_tramo=1500.0)
        bd._conexion.execute(
            "UPDATE viajes SET fecha_hora_inicio = %s WHERE id = %s",
            (anio_anterior + "-06-15T10:00:00", viaje2),
        )
        bd._conexion.commit()

        datos = bd.recaudacion_anual_por_bus(anio_anterior, anio_actual)
        log_test_data("recaudacion_anual_por_bus",
            input_data={"rango": f"{anio_anterior}..{anio_actual}"},
            expected={"anios": 2},
            actual={"anios": len(datos)})
        assert len(datos) == 2, f"Esperaba 2 anios, got {len(datos)}"

    def test_recaudacion_filtro_bus(self, client):
        bd = base_datos.bd
        bd._conexion.execute(
            "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (1, "TEST-001", 40),
        )
        bd._conexion.execute(
            "INSERT INTO buses (id, patente, pasajeros) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (2, "TEST-002", 40),
        )
        bd._conexion.commit()
        h, _ = _registrar_y_recargar(client, monto=50000)

        viaje1 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B1|1|I|T0",
            tramo_subida=1, bus_id=1,
        )
        bd.finalizar_viaje(viaje1, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje1, tramos_recorridos=10, costo_tramo=800.0)

        viaje2 = bd.insertar_viaje(
            rut_usuario="11.111.111-1", id_ruta=1, token_qr="B2|1|I|T1",
            tramo_subida=1, bus_id=2,
        )
        bd.finalizar_viaje(viaje2, tramo_bajada=10, nodos_recorridos=10)
        bd.crear_tarifa(id_viaje=viaje2, tramos_recorridos=10, costo_tramo=1600.0)
        bd._conexion.commit()

        hoy = datetime.now().strftime("%Y-%m-%d")
        todos = bd.recaudacion_diaria_por_bus(hoy, hoy)
        solo_bus1 = bd.recaudacion_diaria_por_bus(hoy, hoy, bus_id=1)
        log_test_data("recaudacion_filtro_bus",
            input_data={"bus_id": 1},
            expected={"todos": 2, "solo_bus1": 1},
            actual={"todos": len(todos), "solo_bus1": len(solo_bus1)})
        assert len(todos) == 2, f"Esperaba 2 buses, got {len(todos)}"
        assert len(solo_bus1) == 1, f"Esperaba 1 bus, got {len(solo_bus1)}"
        assert solo_bus1[0]["bus_id"] == 1
        assert solo_bus1[0]["ingresos"] == 800.0


# =====================================================
# Suite 3: Seleccion de buses y pasajeros a bordo
# =====================================================

class TestSeleccionBuses:

    def test_listar_buses_con_jornada(self, client):
        h, _ = _setup_chofer_y_bus(client, "99.999.999-9", bus_id=1)
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=h)
        r = client.get("/api/tablet/buses", headers=h)
        assert r.status_code == 200
        d = json.loads(r.data)
        assert d["exito"] is True
        buses = d["buses"]
        bus1 = next(b for b in buses if b["id"] == 1)
        assert bus1["en_jornada"] == 1

    def test_listar_buses_libres(self, client):
        h, _ = _setup_chofer_y_bus(client, "99.999.999-9", bus_id=1)
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=h)
        client.post("/api/chofer/jornada/cerrar", headers=h)
        r = client.get("/api/tablet/buses", headers=h)
        assert r.status_code == 200
        d = json.loads(r.data)
        buses = d["buses"]
        bus1 = next(b for b in buses if b["id"] == 1)
        assert bus1["en_jornada"] == 0

    def test_pasajeros_a_bordo_por_bus(self, client):
        h, _ = _setup_chofer_y_bus(client, "99.999.999-9", bus_id=1)
        client.post("/api/chofer/jornada/iniciar", json={"id_bus": 1}, headers=h)

        bd = base_datos.bd
        rut = "11.111.111-1"
        r = client.post("/api/registro", json={
            "rut": rut, "nombre": "Test User", "password": PASSWORD_TEST,
            "email": "111111111@test.com",
        })
        assert r.status_code == 201
        bd._conexion.execute("UPDATE usuarios SET verificado=1 WHERE rut=%s", (rut,))
        bd._conexion.commit()
        r = client.post("/api/login/pasajero", json={"rut": rut, "password": PASSWORD_TEST})
        token = json.loads(r.data).get("token", "")
        viaje_id = bd.insertar_viaje(
            rut_usuario=rut, id_ruta=1, token_qr="B1|1|I|T0",
            tramo_subida=1, bus_id=1,
        )

        r = client.get("/api/chofer/jornada/actual", headers=h)
        assert r.status_code == 200
        d = json.loads(r.data)
        assert d["pasajeros_a_bordo"] >= 1
