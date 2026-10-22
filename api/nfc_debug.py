"""
BipWay NFC Debug Monitor
Monitorea las peticiones NFC en el backend en tiempo real.

Uso:
  python nfc_debug.py

Muestra en tiempo real cuando el validador envía subidas/bajadas NFC.
"""

import sys
import time
import requests
import logging
from datetime import datetime

API_BASE = "http://localhost:5000/api"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("nfc_debug")


def get_token():
    nfc_rut = os.environ.get("NFC_RUT", "99.999.999-9")
    nfc_password = os.environ.get("NFC_PASSWORD", "test123")
    try:
        r = requests.post(f"{API_BASE}/login", json={
            "rut": nfc_rut, "password": nfc_password
        }, timeout=5)
        if r.status_code == 200 and r.json().get('exito'):
            return r.json().get('token')
    except Exception as e:
        logger.error(f"Token error: {e}")
    return None


def test_subida(token):
    """Probar endpoint de subida NFC."""
    logger.info("Probando POST /api/viaje/subida...")
    try:
        r = requests.post(f"{API_BASE}/viaje/subida",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "rut_pasajero": "11.111.111-1",
                "bus_id": 1,
                "ruta_id": 1,
                "direccion": "IDA",
                "latitud": -36.6067,
                "longitud": -72.1034,
            }, timeout=10)
        logger.info(f"Respuesta: {r.status_code} {r.text[:200]}")
        return r.json()
    except Exception as e:
        logger.error(f"Error: {e}")
        return None


def test_bajada(token):
    """Probar endpoint de bajada NFC."""
    logger.info("Probando POST /api/viaje/bajada...")
    try:
        r = requests.post(f"{API_BASE}/viaje/bajada",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "rut_pasajero": "11.111.111-1",
                "latitud": -36.6200,
                "longitud": -72.1100,
            }, timeout=10)
        logger.info(f"Respuesta: {r.status_code} {r.text[:200]}")
        return r.json()
    except Exception as e:
        logger.error(f"Error: {e}")
        return None


def test_viaje_activo(token, rut):
    """Verificar viaje activo."""
    try:
        r = requests.get(f"{API_BASE}/viaje/activo/{rut}",
            headers={"Authorization": f"Bearer {token}"}, timeout=5)
        logger.info(f"Viaje activo para {rut}: {r.json()}")
        return r.json()
    except Exception as e:
        logger.error(f"Error: {e}")
        return None


def test_nfc_read(token):
    """Probar endpoint NFC read."""
    logger.info("Probando POST /api/nfc/read...")
    try:
        r = requests.post(f"{API_BASE}/nfc/read",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"rut_pasajero": "11.111.111-1", "bus_id": 1, "ruta_id": 1, "direccion": "IDA"},
            timeout=10)
        logger.info(f"Respuesta: {r.status_code} {r.text[:200]}")
        return r.json()
    except Exception as e:
        logger.error(f"Error: {e}")
        return None


def main():
    logger.info("=" * 50)
    logger.info("BipWay NFC Debug Monitor")
    logger.info("=" * 50)

    token = get_token()
    if not token:
        logger.error("No se pudo obtener token. ¿Backend corriendo?")
        sys.exit(1)
    logger.info("Token OK")

    while True:
        logger.info("")
        logger.info("--- Comandos ---")
        logger.info("1. Probar subida NFC")
        logger.info("2. Probar bajada NFC")
        logger.info("3. Ver viaje activo")
        logger.info("4. Probar nfc/read")
        logger.info("5. Ver saldo")
        logger.info("q. Salir")
        logger.info("")

        try:
            cmd = input("Comando: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if cmd == '1':
            test_subida(token)
        elif cmd == '2':
            test_bajada(token)
        elif cmd == '3':
            test_viaje_activo(token, "11.111.111-1")
        elif cmd == '4':
            test_nfc_read(token)
        elif cmd == '5':
            try:
                r = requests.get(f"{API_BASE}/saldo",
                    headers={"Authorization": f"Bearer {token}"}, timeout=5)
                logger.info(f"Saldo: {r.json()}")
            except Exception as e:
                logger.error(f"Error: {e}")
        elif cmd == 'q':
            break
        else:
            logger.info("Comando no válido")


if __name__ == "__main__":
    main()
