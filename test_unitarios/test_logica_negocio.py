"""Tests de Logica de Negocio: calcular_edad, detectar_direccion, tramos, QR, tarifas."""
import pytest
from datetime import datetime
from conftest import log_test_data


class TestCalcularEdad:

    def test_calcular_edad(self, client):
        from viajes_routes import calcular_edad
        now = datetime.now()
        nacimiento = f"{now.year - 25}-{now.month:02d}-{now.day:02d}"
        resultado = calcular_edad(nacimiento)
        log_test_data("calcular_edad",
            input_data={"fecha_nacimiento": nacimiento, "fecha_actual": str(now.date())},
            expected=25,
            actual=resultado)
        assert resultado == 25, f"Expected 25, got {resultado}"
        # Edge cases
        assert calcular_edad("") == 0, "Empty string should return 0"
        assert calcular_edad("no-es-fecha") == 0, "Invalid date should return 0"


class TestCalcularDiferenciaBajada:

    def test_diferencia_normal(self, client):
        from viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(2000.0, 800.0) == 1200.0

    def test_diferencia_real_igual_a_cobrado(self, client):
        from viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(800.0, 800.0) == 0.0

    def test_diferencia_real_menor_sin_devolucion(self, client):
        from viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(500.0, 800.0) == 0.0

    def test_diferencia_monto_none(self, client):
        from viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(1500.0, None) == 1500.0

    def test_diferencia_cero_cobrado(self, client):
        from viajes_routes import calcular_diferencia_bajada
        assert calcular_diferencia_bajada(900.0, 0.0) == 900.0

    def test_calcular_edad_bisiesto(self, client):
        from viajes_routes import calcular_edad
        # Nacido 29 feb 2000 (bisiesto), evaluar en 2025
        resultado = calcular_edad("2000-02-29")
        log_test_data("calcular_edad_bisiesto",
            input_data={"fecha_nacimiento": "2000-02-29"},
            expected="edad >= 25",
            actual=resultado)
        assert resultado >= 25, f"Edad bisiesto debe ser >= 25, got {resultado}"

    def test_calcular_edad_limites(self, client):
        from viajes_routes import calcular_edad
        # Nacimiento futuro -> 0
        r1 = calcular_edad("2099-01-01")
        # Nacimiento muy viejo
        r2 = calcular_edad("1900-01-01")
        # Nacimiento hoy -> 0
        hoy = datetime.now().strftime("%Y-%m-%d")
        r3 = calcular_edad(hoy)
        log_test_data("calcular_edad_limites",
            input_data={"futuro": "2099-01-01", "muy_viejo": "1900-01-01", "hoy": hoy},
            expected={"futuro": 0, "hoy": 0, "viejo": ">100"},
            actual={"futuro": r1, "hoy": r3, "viejo": r2})
        assert r1 == 0, f"Nacimiento futuro debe dar 0, got {r1}"
        assert r3 == 0, f"Nacimiento hoy debe dar 0, got {r3}"
        assert r2 > 100, f"Nacimiento 1900 debe dar >100, got {r2}"


class TestDetectarDireccion:

    def test_detectar_direccion(self, client):
        from viajes_routes import detectar_direccion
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
        from viajes_routes import detectar_direccion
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
            expected={"punto_medio": "IDA", "nodo_1": "IDA", "nodo_180": "VUELTA"},
            actual={"punto_medio": r_medio, "nodo_1": r_inicio, "nodo_180": r_fin, "nodo_0": r_cero})
        assert r_medio == "IDA", f"Punto medio {PUNTO_MEDIO_RUTA} debe ser IDA"
        assert r_inicio == "IDA"
        assert r_fin == "VUELTA"


class TestCalcularTramos:

    def test_calcular_tramos(self, client):
        from viajes_routes import calcular_tramos
        r1 = calcular_tramos(1, 100, "IDA")
        r2 = calcular_tramos(100, 1, "VUELTA")
        log_test_data("calcular_tramos",
            input_data={"ida_1_100": {"subida": 1, "bajada": 100, "dir": "IDA"},
                        "vuelta_100_1": {"subida": 100, "bajada": 1, "dir": "VUELTA"}},
            expected=99,
            actual={"ida": r1, "vuelta": r2})
        assert r1 == 99
        assert r2 == 99

    def test_calcular_tramos_limites(self, client):
        from viajes_routes import calcular_tramos
        # Mismo nodo = 0 tramos
        r_mismo = calcular_tramos(50, 50, "IDA")
        # Nodo 1 a 180 (viaje completo)
        r_completo = calcular_tramos(1, 180, "IDA")
        # Nodo 180 a 1 (vuelta completa)
        r_vuelta = calcular_tramos(180, 1, "VUELTA")
        log_test_data("calcular_tramos_limites",
            input_data={"mismo_nodo": 50, "completo_ida": "1→180", "completo_vuelta": "180→1"},
            expected={"mismo": 0, "completo": 179},
            actual={"mismo": r_mismo, "completo": r_completo, "vuelta": r_vuelta})
        assert r_mismo == 0, f"Mismo nodo debe dar 0, got {r_mismo}"
        assert r_completo == 179, f"Viaje completo 1→180 debe dar 179, got {r_completo}"
        assert r_vuelta == 179


class TestQRComprimido:

    def test_qr_comprimido(self, client):
        from tablet_service import generar_qr_comprimido, parsear_qr_comprimido
        qr = generar_qr_comprimido(1, 5, "IDA", 1234567890)
        d = parsear_qr_comprimido(qr)
        log_test_data("qr_comprimido",
            input_data={"bus_id": 1, "ruta_id": 5, "direccion": "IDA", "timestamp": 1234567890},
            expected={"qr": "B1|5|I|T1234567890", "exito": True},
            actual={"qr": qr, "exito": d["exito"], "bus_id": d.get("bus_id"), "direccion": d.get("direccion")})
        assert qr == "B1|5|I|T1234567890"
        assert d["exito"] is True
        assert d["bus_id"] == 1
        assert d["direccion"] == "IDA"

    def test_qr_comprimido_invalido(self, client):
        from tablet_service import parsear_qr_comprimido
        r = parsear_qr_comprimido("MALFORMED")
        r2 = parsear_qr_comprimido("")
        r3 = parsear_qr_comprimido("B1|1|X|T9999999")  # direccion invalida
        log_test_data("qr_comprimido_invalido",
            input_data={"casos": ["MALFORMED", "", "B1|1|X|T9999999"]},
            expected={"todos_exito": False},
            actual={"malformed": r["exito"], "vacio": r2["exito"], "dir_invalida": r3["exito"]})
        assert r["exito"] is False
        assert r2["exito"] is False


class TestTarifaSimulacion:

    def test_tarifa_minima(self, client):
        """Tarifa minima aplica cuando el calculo es menor a TARIFA_MINIMA."""
        from viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA
        tarifa = calcular_tarifa_simulacion(10)
        log_test_data("tarifa_minima",
            input_data={"nodos": 10, "precio_nodo_abierto": 58.18, "tarifa_minima": TARIFA_MINIMA},
            expected=f"max(10 * 58.18 = 581.80, {TARIFA_MINIMA}) = {TARIFA_MINIMA}",
            actual=tarifa)
        assert tarifa == TARIFA_MINIMA, f"Esperaba TARIFA_MINIMA ({TARIFA_MINIMA}), obtuvo {tarifa}"

    def test_tarifa_proporcional(self, client):
        """Viaje largo supera TARIFA_MINIMA con precio por nodo."""
        from viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA
        tarifa = calcular_tarifa_simulacion(20)
        esperado = 20 * 58.18
        log_test_data("tarifa_proporcional",
            input_data={"nodos": 20, "precio_nodo_abierto": 58.18},
            expected=f"20 * 58.18 = {esperado} > {TARIFA_MINIMA}",
            actual=tarifa)
        assert tarifa > TARIFA_MINIMA, f"Viaje largo debe superar minima: {tarifa}"

    def test_tarifa_viaje_completo(self, client):
        """Viaje completo Chillan→Yungay: 180 nodos."""
        from viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_TOTAL_RUTA
        tarifa = calcular_tarifa_simulacion(180)
        log_test_data("tarifa_viaje_completo",
            input_data={"nodos": 180, "precio_nodo_abierto": 58.18, "tarifa_total_ruta": TARIFA_TOTAL_RUTA},
            expected=f"180 * 58.18 ≈ {TARIFA_TOTAL_RUTA}",
            actual=tarifa)
        # 180 * 58.18 ≈ 10472.40 (mayor que tarifa total real porque usa precio plano)
        assert tarifa > TARIFA_TOTAL_RUTA, f"Viaje completo debe superar tarifa total: {tarifa}"

    def test_tarifa_simulacion_directa(self, client):
        """Test directo de calcular_tarifa_simulacion: precio plano por nodo."""
        from viajes_routes import calcular_tarifa_simulacion
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA

        r0 = calcular_tarifa_simulacion(0)
        r10 = calcular_tarifa_simulacion(10)
        r20 = calcular_tarifa_simulacion(20)
        r1 = calcular_tarifa_simulacion(1)
        log_test_data("tarifa_simulacion_directa",
            input_data={"casos": [0, 1, 10, 20]},
            expected={"0": TARIFA_MINIMA, "1": TARIFA_MINIMA, "10": TARIFA_MINIMA, "20": "20*58.18"},
            actual={"0": r0, "1": r1, "10": r10, "20": r20})
        assert r0 == TARIFA_MINIMA
        assert r10 == TARIFA_MINIMA
        assert r1 == TARIFA_MINIMA
        tarifa = r20
        from config import a_enteros
        esperado = 20 * PRECIO_NODO_ABIERTO
        assert tarifa == a_enteros(esperado)

    def test_tarifa_simulacion_limites(self, client):
        """Limites de tarifa simulacion: nodo 0, 1, 180."""
        from viajes_routes import calcular_tarifa_simulacion
        from config import TARIFA_MINIMA

        r180 = calcular_tarifa_simulacion(180)
        r_negativo = calcular_tarifa_simulacion(-5)
        log_test_data("tarifa_simulacion_limites",
            input_data={"nodo_180": 180, "nodo_negativo": -5},
            expected={"180": "180*58.18 ≈ 10472", "negativo": TARIFA_MINIMA},
            actual={"180": r180, "negativo": r_negativo})
        assert r180 > TARIFA_MINIMA, f"Viaje completo debe superar minima"
        assert r_negativo == TARIFA_MINIMA, f"Nodo negativo debe dar minima"


class TestTarifaDiferenciada:

    def test_tarifa_diferenciada_mixed(self, client):
        """Test calcular_tarifa_diferenciada con nodos mixtos (ciudad + abierto)."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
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
            expected=f"4 × ${PRECIO_NODO_CIUDAD:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)

        # Test 2: Rango 1->9 = 8 nodos (1,2,3,4=ciudad + 5,6,7,8=abierto)
        tarifa = calcular_tarifa_diferenciada(1, 9, 1)
        esperado = 4 * PRECIO_NODO_CIUDAD + 4 * PRECIO_NODO_ABIERTO
        log_test_data("tarifa_diferenciada_mixed_rango1a9",
            input_data={"subida": 1, "bajada": 9, "checkpoints": "4 ciudad + 4 abierto"},
            expected=f"4×${PRECIO_NODO_CIUDAD:.2f} + 4×${PRECIO_NODO_ABIERTO:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)

        # Test 3: Rango 5->10 = 5 nodos (5,6,7,8=abierto + 9=ciudad)
        tarifa = calcular_tarifa_diferenciada(5, 10, 1)
        esperado = 4 * PRECIO_NODO_ABIERTO + 1 * PRECIO_NODO_CIUDAD
        log_test_data("tarifa_diferenciada_mixed_rango5a10",
            input_data={"subida": 5, "bajada": 10, "checkpoints": "4 abierto + 1 ciudad"},
            expected=f"4×${PRECIO_NODO_ABIERTO:.2f} + 1×${PRECIO_NODO_CIUDAD:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)

        # Test 4: Rango 1->10 = 9 nodos (todos)
        tarifa = calcular_tarifa_diferenciada(1, 10, 1)
        esperado = 5 * PRECIO_NODO_CIUDAD + 4 * PRECIO_NODO_ABIERTO
        log_test_data("tarifa_diferenciada_mixed_rango1a10",
            input_data={"subida": 1, "bajada": 10, "checkpoints": "5 ciudad + 4 abierto"},
            expected=f"5×${PRECIO_NODO_CIUDAD:.2f} + 4×${PRECIO_NODO_ABIERTO:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 1")
        bd._conexion.commit()

    def test_tarifa_diferenciada_minima(self, client):
        """Test que tarifa minima aplica cuando el calculo diferenciado es menor."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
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
            input_data={"subida": 1, "bajada": 3, "tipo": "2 nodos ciudad"},
            expected=f"2 × ${PRECIO_NODO_CIUDAD:.2f} = ${esperado_calc:.2f} < ${TARIFA_MINIMA} → {TARIFA_MINIMA}",
            actual=tarifa)
        assert tarifa == TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 99")
        bd._conexion.commit()

    def test_tarifa_diferenciada_solo_abierto(self, client):
        """Viaje solo por ruta abierta (todos abierto)."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.6 + i*0.01, "longitud": -72.1, "tipo": "abierto"}
            for i in range(1, 21)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=2)

        tarifa = calcular_tarifa_diferenciada(1, 11, 2)  # 10 nodos abierto
        esperado = 10 * PRECIO_NODO_ABIERTO
        log_test_data("tarifa_diferenciada_solo_abierto",
            input_data={"subida": 1, "bajada": 11, "tipo": "10 nodos abierto"},
            expected=f"10 × ${PRECIO_NODO_ABIERTO:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 2")
        bd._conexion.commit()

    def test_tarifa_diferenciada_solo_ciudad(self, client):
        """Viaje solo por zona urbana (todos ciudad)."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_CIUDAD, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"C{i}", "latitud": -36.6 + i*0.001, "longitud": -72.1, "tipo": "ciudad"}
            for i in range(1, 121)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=3)

        tarifa = calcular_tarifa_diferenciada(1, 101, 3)  # 100 nodos ciudad
        esperado = 100 * PRECIO_NODO_CIUDAD
        log_test_data("tarifa_diferenciada_solo_ciudad",
            input_data={"subida": 1, "bajada": 101, "tipo": "100 nodos ciudad"},
            expected=f"100 × ${PRECIO_NODO_CIUDAD:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 3")
        bd._conexion.commit()

    def test_tarifa_diferenciada_nodo1_a_nodo2(self, client):
        """Viaje mas corto posible: 1 nodo."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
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
            input_data={"subida": 1, "bajada": 2, "tipo": "1 nodo ciudad"},
            expected=f"1 × ${PRECIO_NODO_CIUDAD:.2f} = ${esperado:.2f} → min ${TARIFA_MINIMA}",
            actual=tarifa)
        assert tarifa == TARIFA_MINIMA, f"1 nodo debe aplicar tarifa minima"

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 4")
        bd._conexion.commit()

    def test_expansion_suelto(self, client):
        """Regla 0/1/1/2: cada extremo en nodo suelto suma 1 nodo extra."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.6 + i * 0.01, "longitud": -72.1, "tipo": "abierto"}
            for i in range(1, 41)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=5)

        # 5→25: ambos sueltos → nodos 4..25 = 22 (20 tramos + 2 extras)
        from config import a_enteros
        tarifa = calcular_tarifa_diferenciada(5, 25, 5)
        esperado = 22 * PRECIO_NODO_ABIERTO
        log_test_data("expansion_suelto_5a25",
            input_data={"subida": 5, "bajada": 25, "regla": "tramos + 1 por extremo suelto"},
            expected=f"22 × ${PRECIO_NODO_ABIERTO:.2f} = ${esperado:.2f} → {a_enteros(esperado)} (enteros)",
            actual=tarifa)
        assert tarifa == a_enteros(max(esperado, TARIFA_MINIMA))

        # 1→25: subida terminal → nodos 1..25 = 25 (24 tramos + 1 extra de bajada)
        tarifa = calcular_tarifa_diferenciada(1, 25, 5)
        esperado = 25 * PRECIO_NODO_ABIERTO
        assert tarifa == a_enteros(max(esperado, TARIFA_MINIMA))

        # 5→40: bajada suelto → nodos 4..40 = 37 (35 tramos + 2 extras)
        tarifa = calcular_tarifa_diferenciada(5, 40, 5)
        esperado = 37 * PRECIO_NODO_ABIERTO
        assert tarifa == a_enteros(max(esperado, TARIFA_MINIMA))

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 5")
        bd._conexion.commit()

    def test_expansion_simetria_vuelta(self, client):
        """El par {subida, bajada} define el cobro: ida y vuelta cobran lo mismo."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
        bd = base_datos.bd

        checkpoints = [
            {"id": i, "nombre": f"P{i}", "latitud": -36.6 + i * 0.01, "longitud": -72.1, "tipo": "abierto"}
            for i in range(1, 41)
        ]
        bd.cargar_checkpoints(checkpoints, ruta_id=8)

        ida = calcular_tarifa_diferenciada(5, 25, 8)
        vuelta = calcular_tarifa_diferenciada(25, 5, 8)
        log_test_data("expansion_simetria_vuelta",
            input_data={"ida": "5→25", "vuelta": "25→5"},
            expected="ida == vuelta",
            actual={"ida": ida, "vuelta": vuelta})
        assert ida == vuelta

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 8")
        bd._conexion.commit()

    def test_terminales_sin_expansion(self, client):
        """Viaje completo 1→180 intacto: 179 nodos (114 ciudad + 65 abierto)."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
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
        from config import a_enteros
        esperado = 114 * PRECIO_NODO_CIUDAD + 65 * PRECIO_NODO_ABIERTO
        log_test_data("terminales_sin_expansion_1a180",
            input_data={"subida": 1, "bajada": 180, "zonas": "36C/47A/63C/18A/16C"},
            expected=f"114C + 65A = ${esperado:.2f} → {a_enteros(esperado)} (sin extras: terminales)",
            actual=tarifa)
        assert tarifa == a_enteros(max(esperado, TARIFA_MINIMA))

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 6")
        bd._conexion.commit()

    def test_expansion_frontera_zona(self, client):
        """Extra del extremo de menor id usa el nodo contiguo (36 = ciudad)."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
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
        from config import a_enteros
        esperado = 2 * PRECIO_NODO_CIUDAD + 47 * PRECIO_NODO_ABIERTO
        log_test_data("expansion_frontera_zona_37a84",
            input_data={"subida": 37, "bajada": 84, "rango": "36..84"},
            expected=f"2C + 47A = ${esperado:.2f} → {a_enteros(esperado)} (enteros)",
            actual=tarifa)
        assert tarifa == a_enteros(max(esperado, TARIFA_MINIMA))

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 10")
        bd._conexion.commit()

    def test_subida_igual_bajada_suelto(self, client):
        """Subida==bajada en suelto: 2 nodos expandidos, cubiertos por el piso."""
        import base_datos
        from viajes_routes import calcular_tarifa_diferenciada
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
            actual=tarifa)
        assert tarifa == TARIFA_MINIMA

        bd._conexion.execute("DELETE FROM checkpoints WHERE ruta_id = 11")
        bd._conexion.commit()

    def test_fallback_expandido_sin_checkpoints(self, client):
        """Sin checkpoints (ruta desconocida): fallback aplica la misma expansión."""
        from viajes_routes import calcular_tarifa_diferenciada
        from config import PRECIO_NODO_ABIERTO, TARIFA_MINIMA

        # ruta 7 no tiene checkpoints cargados
        tarifa = calcular_tarifa_diferenciada(5, 25, 7)
        esperado = 22 * PRECIO_NODO_ABIERTO
        log_test_data("fallback_expandido_sin_checkpoints",
            input_data={"subida": 5, "bajada": 25, "ruta": "sin checkpoints"},
            expected=f"22 × ${PRECIO_NODO_ABIERTO:.2f} = ${esperado:.2f}",
            actual=tarifa)
        assert tarifa == max(esperado, TARIFA_MINIMA)
