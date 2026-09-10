"""Tests de Logica de Negocio: calcular_edad, detectar_direccion, tramos, QR, tarifas."""
from datetime import datetime
from test_base import _clean_db, run_category, save_results


def run():
    tests = [
        ("calcular_edad", test_calcular_edad),
        ("detectar_direccion", test_detectar_direccion),
        ("calcular_tramos", test_calcular_tramos),
        ("qr_comprimido", test_qr_comprimido),
        ("tarifa_minima", test_tarifa_minima),
        ("tarifa_proporcional", test_tarifa_proporcional),
    ]
    import time
    start = time.time()
    p, f, e = run_category("Logica Negocio", tests)
    elapsed = time.time() - start
    save_results("Logica Negocio", p, f, e, elapsed)
    return p, f, e


def test_calcular_edad():
    from viajes_routes import calcular_edad
    now = datetime.now()
    nacimiento = f"{now.year - 25}-{now.month:02d}-{now.day:02d}"
    assert calcular_edad(nacimiento) == 25, f"Expected 25, got {calcular_edad(nacimiento)}"
    assert calcular_edad("") == 0, "Empty string should return 0"
    assert calcular_edad("no-es-fecha") == 0, "Invalid date should return 0"


def test_detectar_direccion():
    from viajes_routes import detectar_direccion
    assert detectar_direccion(500) == "IDA"
    assert detectar_direccion(1000) == "VUELTA"
    assert detectar_direccion(500, "VUELTA") == "VUELTA"


def test_calcular_tramos():
    from viajes_routes import calcular_tramos
    assert calcular_tramos(1, 100, "IDA") == 99
    assert calcular_tramos(100, 1, "VUELTA") == 99


def test_qr_comprimido():
    from tablet_service import generar_qr_comprimido, parsear_qr_comprimido
    qr = generar_qr_comprimido(1, 5, "IDA", 1234567890)
    assert qr == "B1|5|I|T1234567890"
    d = parsear_qr_comprimido(qr)
    assert d["exito"] is True
    assert d["bus_id"] == 1
    assert d["direccion"] == "IDA"
    assert parsear_qr_comprimido("MALFORMED")["exito"] is False


def test_tarifa_minima():
    from config import PRECIO_TRAMO, TARIFA_MINIMA
    nodos = 100
    tarifa = max(nodos * PRECIO_TRAMO, TARIFA_MINIMA)
    assert tarifa == TARIFA_MINIMA


def test_tarifa_proporcional():
    from config import PRECIO_TRAMO
    nodos = 400
    assert nodos * PRECIO_TRAMO > 800.0


if __name__ == "__main__":
    run()
