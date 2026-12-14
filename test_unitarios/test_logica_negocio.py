# Tests de Logica de Negocio: calcular_edad, detectar_direccion, tramos, QR, tarifas.
from datetime import datetime
from conftest import log_test_data


class TestCalcularEdad:

    def test_calcular_edad(self, client):
        from rutas.viajes_routes import calcular_edad
        now = datetime.now()
        nacimiento = f"{now.year - 25}-{now.month:02d}-{now.day:02d}"
        resultado = calcular_edad(nacimiento)
        log_test_data("calcular_edad",
            input_data={"fecha_nacimiento": nacimiento, "fecha_actual": str(now.date())},
            expected={"edad": 25},
            actual={"edad": resultado})
        assert resultado == 25, f"Expected 25, got {resultado}"
        # Edge cases
        assert calcular_edad("") == 0, "Empty string should return 0"
        assert calcular_edad("no-es-fecha") == 0, "Invalid date should return 0"


class TestCalcularDiferenciaBajada:

    def test_diferencia_normal(self, client):
        from rutas.viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(2000.0, 800.0) == 1200.0

    def test_diferencia_real_igual_a_cobrado(self, client):
        from rutas.viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(800.0, 800.0) == 0.0

    def test_diferencia_real_menor_sin_devolucion(self, client):
        from rutas.viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(500.0, 800.0) == 0.0

    def test_diferencia_monto_none(self, client):
        from rutas.viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(1500.0, None) == 1500.0

    def test_diferencia_cero_cobrado(self, client):
        from rutas.viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(900.0, 0.0) == 900.0

    def test_calcular_edad_bisiesto(self, client):
        from rutas.viajes_routes import calcular_edad
        # Nacido 29 feb 2000 (bisiesto), evaluar en 2025
        resultado = calcular_edad("2000-02-29")
        log_test_data("calcular_edad_bisiesto",
            input_data={"fecha_nacimiento": "2000-02-29", "edad_resultado": resultado},
            expected={"edad_min_25": True},
            actual={"edad_min_25": resultado >= 25})
        assert resultado >= 25, f"Edad bisiesto debe ser >= 25, got {resultado}"

    def test_calcular_edad_limites(self, client):
        from rutas.viajes_routes import calcular_edad
        # Nacimiento futuro -> 0
        r1 = calcular_edad("2099-01-01")
        # Nacimiento muy viejo
        r2 = calcular_edad("1900-01-01")
        # Nacimiento hoy -> 0
        hoy = datetime.now().strftime("%Y-%m-%d")
        r3 = calcular_edad(hoy)
        log_test_data("calcular_edad_limites",
            input_data={"futuro": "2099-01-01", "muy_viejo": "1900-01-01", "hoy": hoy, "edad_viejo": r2},
            expected={"futuro": 0, "hoy": 0, "viejo_mayor_100": True},
            actual={"futuro": r1, "hoy": r3, "viejo_mayor_100": r2 > 100})
        assert r1 == 0, f"Nacimiento futuro debe dar 0, got {r1}"
        assert r3 == 0, f"Nacimiento hoy debe dar 0, got {r3}"
        assert r2 > 100, f"Nacimiento 1900 debe dar >100, got {r2}"


class TestDetectarDireccion:

    def test_detectar_direccion(self, client):
        from rutas.viajes_routes import detectar_direccion
        r1 = detectar_direccion(50)
        r2 = detectar_direccion(150)
        r3 = detectar_direccion(50, "VUELTA")
        log_test_data("detectar_direccion",
            input_data={"nodo_50": 50, "nodo_150": 150, "nodo_50_con_vuelta": "VUELTA"},
            expected={"nodo_50": "IDA", "nodo_150": "VUELTA", "nodo_50_vuelta": "VUELTA"},
            actual={"nodo_50": r1, "nodo_150": r2, "nodo_50_vuelta": r3})
        assert r1 == "IDA"
        assert r2 == "VUELTA"
        assert r3 == "VUELTA"

    def test_detectar_direccion_limites(self, client):
        from rutas.viajes_routes import detectar_direccion
        from config import PUNTO_MEDIO_RUTA
        # Nodo exacto del medio
        r_medio = detectar_direccion(PUNTO_MEDIO_RUTA)
        # Nodo 1 (inicio)
        r_inicio = detectar_direccion(1)
        # Nodo 180 (fin)
        r_fin = detectar_direccion(180)
        # Nodo 0 (invalido)
        r_cero = detectar_direccion(0)
        log_test_data("detectar_direccion_limites",
            input_data={"punto_medio": PUNTO_MEDIO_RUTA, "nodo_1": 1, "nodo_180": 180, "nodo_0": 0},
            expected={"punto_medio": "IDA", "nodo_1": "IDA", "nodo_180": "VUELTA", "nodo_0": "IDA"},
            actual={"punto_medio": r_medio, "nodo_1": r_inicio, "nodo_180": r_fin, "nodo_0": r_cero})
        assert r_medio == "IDA", f"Punto medio {PUNTO_MEDIO_RUTA} debe ser IDA"
        assert r_inicio == "IDA"
        assert r_fin == "VUELTA"
        assert r_cero == "IDA", "Nodo 0 (inválido) queda bajo el punto medio → IDA"


class TestCalcularTramos:

    def test_calcular_tramos(self, client):
        from rutas.viajes_routes import calcular_tramos
        r1 = calcular_tramos(1, 100, "IDA")
        r2 = calcular_tramos(100, 1, "VUELTA")
        log_test_data("calcular_tramos",
            input_data={"ida_1_100": {"subida": 1, "bajada": 100, "dir": "IDA"},
                        "vuelta_100_1": {"subida": 100, "bajada": 1, "dir": "VUELTA"}},
            expected={"ida": 99, "vuelta": 99},
            actual={"ida": r1, "vuelta": r2})
        assert r1 == 99
        assert r2 == 99

    def test_calcular_tramos_limites(self, client):
        from rutas.viajes_routes import calcular_tramos
        # Mismo nodo = 0 tramos
        r_mismo = calcular_tramos(50, 50, "IDA")
        # Nodo 1 a 180 (viaje completo)
        r_completo = calcular_tramos(1, 180, "IDA")
        # Nodo 180 a 1 (vuelta completa)
        r_vuelta = calcular_tramos(180, 1, "VUELTA")
        log_test_data("calcular_tramos_limites",
            input_data={"mismo_nodo": 50, "completo_ida": "1→180", "completo_vuelta": "180→1"},
            expected={"mismo": 0, "completo": 179, "vuelta": 179},
            actual={"mismo": r_mismo, "completo": r_completo, "vuelta": r_vuelta})
        assert r_mismo == 0, f"Mismo nodo debe dar 0, got {r_mismo}"
        assert r_completo == 179, f"Viaje completo 1→180 debe dar 179, got {r_completo}"
        assert r_vuelta == 179


class TestQRComprimido:

    def test_qr_comprimido(self, client):
        from servicios.tablet_service import generar_qr_comprimido, parsear_qr_comprimido
        qr = generar_qr_comprimido(1, 5, "IDA", 1234567890)
        d = parsear_qr_comprimido(qr)
        log_test_data("qr_comprimido",
            input_data={"bus_id": 1, "ruta_id": 5, "direccion": "IDA", "timestamp": 1234567890},
            expected={"qr": "B1|5|I|T1234567890", "exito": True, "bus_id": 1, "direccion": "IDA"},
            actual={"qr": qr, "exito": d["exito"], "bus_id": d.get("bus_id"), "direccion": d.get("direccion")})
        assert qr == "B1|5|I|T1234567890"
        assert d["exito"] is True
        assert d["bus_id"] == 1
        assert d["direccion"] == "IDA"

    def test_qr_comprimido_invalido(self, client):
        from servicios.tablet_service import parsear_qr_comprimido
        r = parsear_qr_comprimido("MALFORMED")
        r2 = parsear_qr_comprimido("")
        log_test_data("qr_comprimido_invalido",
            input_data={"casos": ["MALFORMED", ""]},
            expected={"malformed": False, "vacio": False},
            actual={"malformed": r["exito"], "vacio": r2["exito"]})
        assert r["exito"] is False
        assert r2["exito"] is False


class TestTarifaSimulacion:

    def test_tarifa_minima(self, client):
        from rutas.viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA
        tarifa = calcular_tarifa_simulacion(10)
        log_test_data("tarifa_minima",
            input_data={"nodos": 10, "tarifa_minima": TARIFA_MINIMA},
            expected={"tarifa": TARIFA_MINIMA},
            actual={"tarifa": tarifa})
        assert tarifa == TARIFA_MINIMA, f"Esperaba TARIFA_MINIMA ({TARIFA_MINIMA}), obtuvo {tarifa}"

    def test_tarifa_proporcional(self, client):
        from rutas.viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA, TARIFA_KM_POSTERIOR, a_enteros
        tarifa = calcular_tarifa_simulacion(20)
        esperado = a_enteros(TARIFA_MINIMA + (20 - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("tarifa_proporcional",
            input_data={"nodos": 20},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado, f"Viaje20 nodos debe dar {esperado}: {tarifa}"

    def test_tarifa_viaje_completo(self, client):
        from rutas.viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_TOTAL_RUTA, TARIFA_MINIMA, TARIFA_KM_POSTERIOR, a_enteros
        tarifa = calcular_tarifa_simulacion(180)
        esperado = a_enteros(TARIFA_MINIMA + (180 - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("tarifa_simulacion_viaje_completo",
            input_data={"nodos": 180, "tarifa_total_ruta": TARIFA_TOTAL_RUTA},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado, f"Viaje completo180 nodos debe dar {esperado}: {tarifa}"

    def test_tarifa_simulacion_directa(self, client):
        from rutas.viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA, TARIFA_KM_POSTERIOR, a_enteros

        r0 = calcular_tarifa_simulacion(0)
        r10 = calcular_tarifa_simulacion(10)
        r20 = calcular_tarifa_simulacion(20)
        r1 = calcular_tarifa_simulacion(1)
        esperado20 = a_enteros(TARIFA_MINIMA + (20 - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("tarifa_simulacion_directa",
            input_data={"casos": [0, 1, 10, 20]},
            expected={"0": TARIFA_MINIMA, "1": TARIFA_MINIMA, "10": TARIFA_MINIMA, "20": esperado20},
            actual={"0": r0, "1": r1, "10": r10, "20": r20})
        assert r0 == TARIFA_MINIMA
        assert r10 == TARIFA_MINIMA
        assert r1 == TARIFA_MINIMA
        assert r20 == esperado20, f"20 nodos → {esperado20}, obtuvo {r20}"

    def test_tarifa_simulacion_limites(self, client):
        from rutas.viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA, TARIFA_KM_POSTERIOR, a_enteros

        r180 = calcular_tarifa_simulacion(180)
        r_negativo = calcular_tarifa_simulacion(-5)
        esperado180 = a_enteros(TARIFA_MINIMA + (180 - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("tarifa_simulacion_limites",
            input_data={"nodo_180": 180, "nodo_negativo": -5},
            expected={"180": esperado180, "negativo": TARIFA_MINIMA},
            actual={"180": r180, "negativo": r_negativo})
        assert r180 == esperado180, f"180 nodos → {esperado180}, obtuvo {r180}"
        assert r_negativo == TARIFA_MINIMA, f"Nodo negativo debe dar minima"


class TestTarifaDiferenciada:

    def test_tarifa_diferenciada_mixed(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_CIUDAD, PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": 1, "nombre": "Terminal", "latitud": -36.6, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 2, "nombre": "Calle 1", "latitud": -36.61, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 3, "nombre": "Calle 2", "latitud": -36.62, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 4, "nombre": "Salida", "latitud": -36.63, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 5, "nombre": "Ruta 1", "latitud": -36.64, "longitud": -72.1, "tipo": "abierto"},
            {"id": 6, "nombre": "Ruta 2", "latitud": -36.65, "longitud": -72.1, "tipo": "abierto"},
            {"id": 7, "nombre": "Ruta 3", "latitud": -36.66, "longitud": -72.1, "tipo": "abierto"},
            {"id": 8, "nombre": "Entrada Pemuco", "latitud": -36.67, "longitud": -72.1, "tipo": "abierto"},
            {"id": 9, "nombre": "Pemuco", "latitud": -36.68, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 10, "nombre": "Fin", "latitud": -36.69, "longitud": -72.1, "tipo": "ciudad"},
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=1)

        # Test 1: Rango 1->5 = 4 nodos (1,2,3,4 = todos ciudad)
        tarifa = calcular_tarifa_diferenciada(1, 5, 1)
        esperado = 4 * PRECIO_NODO_CIUDAD
        log_test_data("tarifa_diferenciada_mixed_rango1a5",
            input_data={"subida": 1, "bajada": 5, "checkpoints": "4 ciudad, 0 abierto"},
            expected={"tarifa": max(esperado, TARIFA_MINIMA)},
            actual={"tarifa": tarifa})
        assert tarifa == max(esperado, TARIFA_MINIMA)

        # Test 2: Rango 1->9 = 8 nodos (1,2,3,4=ciudad + 5,6,7,8=abierto)
        tarifa = calcular_tarifa_diferenciada(1, 9, 1)
        esperado = 4 * PRECIO_NODO_CIUDAD + 4 * PRECIO_NODO_ABIERTO
        log_test_data("tarifa_diferenciada_mixed_rango1a9",
            input_data={"subida": 1, "bajada": 9, "checkpoints": "4 ciudad + 4 abierto"},
            expected={"tarifa": max(esperado, TARIFA_MINIMA)},
            actual={"tarifa": tarifa})
        assert tarifa == max(esperado, TARIFA_MINIMA)

        # Test 3: Rango 5->10 = 5 nodos (5,6,7,8=abierto + 9=ciudad)
        tarifa = calcular_tarifa_diferenciada(5, 10, 1)
        esperado = 4 * PRECIO_NODO_ABIERTO + 1 * PRECIO_NODO_CIUDAD
        log_test_data("tarifa_diferenciada_mixed_rango5a10",
            input_data={"subida": 5, "bajada": 10, "checkpoints": "4 abierto + 1 ciudad"},
            expected={"tarifa": max(esperado, TARIFA_MINIMA)},
            actual={"tarifa": tarifa})
        assert tarifa == max(esperado, TARIFA_MINIMA)

        # Test 4: Rango 1->10 = 9 nodos (todos)
        tarifa = calcular_tarifa_diferenciada(1, 10, 1)
        esperado = 5 * PRECIO_NODO_CIUDAD + 4 * PRECIO_NODO_ABIERTO
        log_test_data("tarifa_diferenciada_mixed_rango1a10",
            input_data={"subida": 1, "bajada": 10, "checkpoints": "5 ciudad + 4 abierto"},
            expected={"tarifa": max(esperado, TARIFA_MINIMA)},
            actual={"tarifa": tarifa})
        assert tarifa == max(esperado, TARIFA_MINIMA)

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 1")
        bd._conexion.commit()

    def test_tarifa_diferenciada_minima(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import TARIFA_MINIMA, PRECIO_NODO_CIUDAD
        bd = base_datos.bd

        checkpoints = [
            {"id": 1, "nombre": "A", "latitud": -36.6, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 2, "nombre": "B", "latitud": -36.61, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 3, "nombre": "C", "latitud": -36.62, "longitud": -72.1, "tipo": "ciudad"},
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=99)

        tarifa = calcular_tarifa_diferenciada(1, 3, 99)
        esperado_calc = 2 * PRECIO_NODO_CIUDAD
        log_test_data("tarifa_diferenciada_minima",
            input_data={"subida": 1, "bajada": 3, "tipo": "2 nodos ciudad", "calculo_previo": round(esperado_calc, 2)},
            expected={"tarifa": TARIFA_MINIMA},
            actual={"tarifa": tarifa})
        assert tarifa == TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 99")
        bd._conexion.commit()

    def test_tarifa_diferenciada_solo_abierto(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.6 + i*0.01, "longitud": -72.1, "tipo": "abierto"}
            for i in range(1, 21)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=2)

        tarifa = calcular_tarifa_diferenciada(1, 11, 2)  # rango 1..11 = 11 nodos abierto (11 km)
        from config import TARIFA_KM_POSTERIOR, ESCALA, a_enteros
        esperado = a_enteros(TARIFA_MINIMA + max(0.0, 11 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("tarifa_diferenciada_solo_abierto",
            input_data={"subida": 1, "bajada": 11, "tipo": "11 nodos abierto (11 km)"},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 2")
        bd._conexion.commit()

    def test_tarifa_diferenciada_solo_ciudad(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_CIUDAD, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"C{i}", "latitud": -36.6 + i*0.001, "longitud": -72.1, "tipo": "ciudad"}
            for i in range(1, 121)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=3)

        tarifa = calcular_tarifa_diferenciada(1, 101, 3)  # rango 1..101 = 101 nodos ciudad (12.625 km)
        from config import TARIFA_KM_POSTERIOR, ESCALA, a_enteros
        esperado = a_enteros(TARIFA_MINIMA + (12.625 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("tarifa_diferenciada_solo_ciudad",
            input_data={"subida": 1, "bajada": 101, "tipo": "101 nodos ciudad (12.625 km)"},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 3")
        bd._conexion.commit()

    def test_tarifa_diferenciada_nodo1_a_nodo2(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_CIUDAD, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": 1, "nombre": "A", "latitud": -36.6, "longitud": -72.1, "tipo": "ciudad"},
            {"id": 2, "nombre": "B", "latitud": -36.61, "longitud": -72.1, "tipo": "ciudad"},
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=4)

        tarifa = calcular_tarifa_diferenciada(1, 2, 4)  # 1 nodo
        esperado = 1 * PRECIO_NODO_CIUDAD
        log_test_data("tarifa_diferenciada_nodo1_a_nodo2",
            input_data={"subida": 1, "bajada": 2, "tipo": "1 nodo ciudad", "calculo_previo": round(esperado, 2)},
            expected={"tarifa": TARIFA_MINIMA},
            actual={"tarifa": tarifa})
        assert tarifa == TARIFA_MINIMA, f"1 nodo debe aplicar tarifa minima"

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 4")
        bd._conexion.commit()

    def test_expansion_suelto(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.6 + i * 0.01, "longitud": -72.1, "tipo": "abierto"}
            for i in range(1, 41)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=5)

        # 5→25: ambos sueltos → nodos 4..25 = 22 (20 tramos + 2 extras) = 22 km
        from config import a_enteros, TARIFA_KM_POSTERIOR, ESCALA
        tarifa = calcular_tarifa_diferenciada(5, 25, 5)
        esperado = a_enteros(TARIFA_MINIMA + (22 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("expansion_suelto_5a25",
            input_data={"subida": 5, "bajada": 25, "regla": "tramos + 1 por extremo suelto"},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado

        # 1→25: subida terminal → nodos 1..25 = 25 km
        tarifa = calcular_tarifa_diferenciada(1, 25, 5)
        esperado = a_enteros(TARIFA_MINIMA + (25 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        assert tarifa == esperado

        # 5→40: bajada suelto → nodos 4..40 = 37 km
        tarifa = calcular_tarifa_diferenciada(5, 40, 5)
        esperado = a_enteros(TARIFA_MINIMA + (37 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        assert tarifa == esperado

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 5")
        bd._conexion.commit()

    def test_expansion_simetria_vuelta(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.6 + i * 0.01, "longitud": -72.1, "tipo": "abierto"}
            for i in range(1, 41)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=8)

        ida = calcular_tarifa_diferenciada(5, 25, 8)
        vuelta = calcular_tarifa_diferenciada(25, 5, 8)
        log_test_data("expansion_simetria_vuelta",
            input_data={"ida": "5→25", "vuelta": "25→5", "tarifa_ida": ida},
            expected={"vuelta_igual_ida": True},
            actual={"vuelta_igual_ida": ida == vuelta})
        assert ida == vuelta

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 8")
        bd._conexion.commit()

    def test_terminales_sin_expansion(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_CIUDAD, PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        zonas = [(1, 36, "ciudad"), (37, 83, "abierto"), (84, 146, "ciudad"),
                 (147, 164, "abierto"), (165, 180, "ciudad")]
        checkpoints = []
        for ini, fin, tipo in zonas:
            for i in range(ini, fin + 1):
                checkpoints.append({
                    "id": i, "nombre": f"N{i}",
                    "latitud": -36.6 + i * 0.001, "longitud": -72.1, "tipo": tipo,
                })
        bd.cargar_checkpoints(checkpoints, ruta_id=6)

        tarifa = calcular_tarifa_diferenciada(1, 180, 6)
        from config import a_enteros, TARIFA_KM_POSTERIOR, ESCALA
        d_km = 114 * 0.125 + 65 * 1.0  # 79.25 km según la matriz de nodos
        esperado = a_enteros(TARIFA_MINIMA + (d_km * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("terminales_sin_expansion_1a180",
            input_data={"subida": 1, "bajada": 180, "zonas": "36C/47A/63C/18A/16C", "km_matriz": d_km},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 6")
        bd._conexion.commit()

    def test_expansion_frontera_zona(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_CIUDAD, PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        zonas = [(1, 36, "ciudad"), (37, 83, "abierto"), (84, 146, "ciudad"),
                 (147, 164, "abierto"), (165, 180, "ciudad")]
        checkpoints = []
        for ini, fin, tipo in zonas:
            for i in range(ini, fin + 1):
                checkpoints.append({
                    "id": i, "nombre": f"N{i}",
                    "latitud": -36.6 + i * 0.001, "longitud": -72.1, "tipo": tipo,
                })
        bd.cargar_checkpoints(checkpoints, ruta_id=10)

        # 37→84: rango expandido 36..84 = 36(ciudad) + 37-83(47 abierto) + 84(ciudad)
        tarifa = calcular_tarifa_diferenciada(37, 84, 10)
        from config import a_enteros, TARIFA_KM_POSTERIOR, ESCALA
        d_km = 2 * 0.125 + 47 * 1.0  # 47.25 km
        esperado = a_enteros(TARIFA_MINIMA + (d_km * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("expansion_frontera_zona_37a84",
            input_data={"subida": 37, "bajada": 84, "rango": "36..84", "km_matriz": d_km},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 10")
        bd._conexion.commit()

    def test_subida_igual_bajada_suelto(self, client):
        from datos import base_datos
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"N{i}", "latitud": -36.6 + i * 0.001, "longitud": -72.1, "tipo": "ciudad"}
            for i in range(1, 181)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=11)

        tarifa = calcular_tarifa_diferenciada(10, 10, 11)
        log_test_data("subida_igual_bajada_suelto",
            input_data={"subida": 10, "bajada": 10},
            expected={"tarifa": TARIFA_MINIMA},
            actual={"tarifa": tarifa})
        assert tarifa == TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 11")
        bd._conexion.commit()

    def test_fallback_expandido_sin_checkpoints(self, client):
        from rutas.viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA

        # ruta 7 no tiene checkpoints cargados (fallback: nodos como km)
        tarifa = calcular_tarifa_diferenciada(5, 25, 7)
        from config import TARIFA_KM_POSTERIOR, ESCALA, a_enteros
        esperado = a_enteros(TARIFA_MINIMA + (22 * ESCALA - 10) * TARIFA_KM_POSTERIOR)
        log_test_data("fallback_expandido_sin_checkpoints",
            input_data={"subida": 5, "bajada": 25, "ruta": "sin checkpoints"},
            expected={"tarifa": esperado},
            actual={"tarifa": tarifa})
        assert tarifa == esperado
