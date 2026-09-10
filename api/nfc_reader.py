"""
BipWay NFC Reader — pyscard con protocolo T=CL
Lee tags NFC del teléfono del pasajero (HCE) y procesa subida/bajada via API.

Uso:
  python nfc_reader.py [--bus-id 1] [--ruta-id 1] [--direccion IDA]

Requisitos:
  pip install pyscard requests
  Smart Card service activo: net start SCardSvr (Windows)
"""

import sys
import time
import argparse
import logging
from datetime import datetime

try:
    from smartcard.System import readers
    from smartcard.util import toHexString
    from smartcard.CardConnection import CardConnection
except ImportError:
    print("ERROR: pyscard no instalado. Ejecuta: pip install pyscard")
    sys.exit(1)

try:
    import requests
except ImportError:
    print("ERROR: requests no instalado. Ejecuta: pip install requests")
    sys.exit(1)

API_BASE = "http://localhost:5000/api"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("nfc_reader")

_token = None
_bus_id = 1
_ruta_id = 1
_direccion = "IDA"
_cooldown = 5
_last_read_time = 0
_last_rut = None


def connect_to_tag(reader):
    """Conectar al tag con protocolo T=CL (ISO 14443-4)."""
    try:
        connection = reader.createConnection()
        logger.debug("Conectando con T1 protocol...")
        connection.connect(CardConnection.T1_protocol)
        logger.debug("Conectado con T1!")
        return connection
    except Exception as e1:
        logger.debug(f"T1 fallo: {e1}")
        try:
            connection = reader.createConnection()
            logger.debug("Conectando con T0 protocol...")
            connection.connect(CardConnection.T0_protocol)
            logger.debug("Conectado con T0!")
            return connection
        except Exception as e2:
            logger.debug(f"T0 fallo: {e2}")
            # Intentar sin protocolo específico
            try:
                connection = reader.createConnection()
                logger.debug("Conectando sin protocolo...")
                connection.connect()
                logger.debug("Conectado sin protocolo!")
                return connection
            except Exception as e3:
                logger.debug(f"Sin protocolo fallo: {e3}")
                return None


def read_tag(reader):
    """Leer datos de un tag NFC."""
    connection = connect_to_tag(reader)
    if not connection:
        return None

    try:
        # 1. Obtener UID
        get_uid = [0xFF, 0xCA, 0x00, 0x00, 0x00]
        data, sw1, sw2 = connection.transmit(get_uid)
        uid = toHexString(data) if sw1 == 0x90 else "N/A"
        logger.info(f"Tag detectado - UID: {uid}")

        # 2. SELECT AID BipWay
        bipway_aid = [0xF0, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06]
        select_cmd = [0x00, 0xA4, 0x04, 0x00, len(bipway_aid)] + bipway_aid
        data, sw1, sw2 = connection.transmit(select_cmd)
        logger.debug(f"SELECT AID: SW={sw1:02X}{sw2:02X}")

        if sw1 == 0x90 and sw2 == 0x00:
            logger.info("AID BipWay seleccionado")

            # READ BINARY
            data, sw1, sw2 = connection.transmit([0x00, 0xB0, 0x00, 0x00, 0x00])
            logger.debug(f"READ: SW={sw1:02X}{sw2:02X}")

            if sw1 == 0x90 and sw2 == 0x00 and data:
                connection.disconnect()
                return parse_ndef(bytes(data))

            # GET DATA
            data, sw1, sw2 = connection.transmit([0x80, 0xCA, 0x00, 0x00, 0x00])
            logger.debug(f"GET DATA: SW={sw1:02X}{sw2:02X}")

            if sw1 == 0x90 and sw2 == 0x00 and data:
                connection.disconnect()
                return parse_ndef(bytes(data))

        # 3. NDEF estándar
        select_ndef = [0x00, 0xA4, 0x04, 0x00, 0x07,
                      0xD2, 0x76, 0x00, 0x00, 0x85, 0x01, 0x01, 0x00]
        data, sw1, sw2 = connection.transmit(select_ndef)

        if sw1 == 0x90 and sw2 == 0x00:
            logger.info("NDEF app seleccionada")
            connection.transmit([0x00, 0xA4, 0x00, 0x0C, 0x02, 0xE1, 0x03])
            connection.transmit([0x00, 0xB0, 0x00, 0x00, 0x0F])
            connection.transmit([0x00, 0xA4, 0x00, 0x0C, 0x02, 0xE1, 0x04])

            ndef_data = []
            for offset in range(0, 512, 4):
                p1 = (offset >> 8) & 0xFF
                p2 = offset & 0xFF
                data, sw1, sw2 = connection.transmit([0x00, 0xB0, p1, p2, 0x04])
                if sw1 == 0x90:
                    ndef_data.extend(data)
                else:
                    break

            if ndef_data:
                connection.disconnect()
                return parse_ndef(bytes(ndef_data))

        connection.disconnect()
        return None

    except Exception as e:
        logger.error(f"Error: {e}")
        try:
            connection.disconnect()
        except:
            pass
        return None


def parse_ndef(data):
    """Parsear datos NDEF y extraer texto."""
    try:
        if not data:
            return None

        offset = 0
        while offset < len(data):
            if offset >= len(data):
                break
            header = data[offset]
            me = (header >> 6) & 1
            sr = (header >> 4) & 1
            tnf = header & 0x07

            offset += 1
            if offset >= len(data): break
            type_length = data[offset]
            offset += 1

            if sr:
                payload_length = data[offset]
                offset += 1
            else:
                if offset + 3 >= len(data): break
                payload_length = (data[offset] << 24) | (data[offset+1] << 16) | (data[offset+2] << 8) | data[offset+3]
                offset += 4

            id_length = 0
            if (header >> 3) & 1:
                if offset >= len(data): break
                id_length = data[offset]
                offset += 1

            if offset + type_length > len(data): break
            record_type = data[offset:offset + type_length]
            offset += type_length
            if offset + id_length > len(data): break
            offset += id_length
            if offset + payload_length > len(data): break
            payload = data[offset:offset + payload_length]
            offset += payload_length

            if tnf == 0x01 and type_length == 1 and record_type[0] == 0x54:
                if len(payload) > 3:
                    lang_len = payload[0] & 0x3F
                    text = payload[1 + lang_len:].decode('utf-8', errors='ignore')
                    logger.info(f"Texto: {text}")
                    return text

            if me:
                break

        try:
            text = data.decode('utf-8', errors='ignore')
            if 'BipWay' in text or '|' in text:
                logger.info(f"Texto directo: {text}")
                return text
        except:
            pass

        return None
    except Exception as e:
        logger.error(f"Error parseando: {e}")
        return None


def process_read(text):
    global _last_read_time, _last_rut

    now = time.time()
    parts = text.split('|')
    if len(parts) < 2 or parts[0] != 'BipWay':
        logger.warning(f"No reconocido: {text}")
        return

    rut = parts[1]

    if rut == _last_rut and (now - _last_read_time) < _cooldown:
        logger.info(f"Cooldown: {rut}")
        return

    _last_read_time = now
    _last_rut = rut
    logger.info(f"Procesando: RUT={rut}")

    tiene_viaje = check_active_trip(rut)

    if tiene_viaje:
        logger.info(f"BAJADA: {rut}")
        r = register_bajada(rut)
        if r.get('exito'):
            logger.info(f"COBRO: ${r.get('tarifa', '-')} | Saldo: ${r.get('saldo_anterior', '-')} → ${r.get('saldo_nuevo', '-')}")
        else:
            logger.error(f"Error: {r.get('mensaje')}")
    else:
        logger.info(f"SUBIDA: {rut}")
        r = register_subida(rut)
        if r.get('exito'):
            logger.info(f"OK: Tramo {r.get('tramo_subida', '-')}")
        else:
            logger.error(f"Error: {r.get('mensaje')}")


def get_auth_token():
    try:
        r = requests.post(f"{API_BASE}/login", json={"rut": "99.999.999-9", "password": "test123"}, timeout=5)
        if r.status_code == 200 and r.json().get('exito'):
            return r.json().get('token')
    except Exception as e:
        logger.error(f"Token: {e}")
    return None


def check_active_trip(rut):
    try:
        r = requests.get(f"{API_BASE}/viaje/activo/{rut}", headers={"Authorization": f"Bearer {_token}"}, timeout=5)
        if r.status_code == 200:
            d = r.json()
            return d.get('exito') and d.get('viaje') is not None
    except:
        pass
    return False


def register_subida(rut):
    try:
        r = requests.post(f"{API_BASE}/viaje/subida",
            headers={"Authorization": f"Bearer {_token}", "Content-Type": "application/json"},
            json={"rut_pasajero": rut, "bus_id": _bus_id, "ruta_id": _ruta_id,
                  "direccion": _direccion, "latitud": -36.6067, "longitud": -72.1034},
            timeout=10)
        return r.json()
    except Exception as e:
        return {"exito": False, "mensaje": str(e)}


def register_bajada(rut):
    try:
        r = requests.post(f"{API_BASE}/viaje/bajada",
            headers={"Authorization": f"Bearer {_token}", "Content-Type": "application/json"},
            json={"rut_pasajero": rut, "latitud": -36.6200, "longitud": -72.1100},
            timeout=10)
        return r.json()
    except Exception as e:
        return {"exito": False, "mensaje": str(e)}


def main():
    global _token, _bus_id, _ruta_id, _direccion, _cooldown, API_BASE, _last_read_time, _last_rut

    parser = argparse.ArgumentParser(description="BipWay NFC Reader (pyscard)")
    parser.add_argument("--bus-id", type=int, default=1)
    parser.add_argument("--ruta-id", type=int, default=1)
    parser.add_argument("--direccion", default="IDA", choices=["IDA", "VUELTA"])
    parser.add_argument("--api-url", default="http://localhost:5000/api")
    parser.add_argument("--cooldown", type=int, default=5)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    _bus_id = args.bus_id
    _ruta_id = args.ruta_id
    _direccion = args.direccion
    _cooldown = args.cooldown
    API_BASE = args.api_url

    logger.info("=" * 50)
    logger.info("BipWay NFC Reader (pyscard)")
    logger.info("=" * 50)
    logger.info(f"Bus: {_bus_id} | Ruta: {_ruta_id} | Dir: {_direccion}")
    logger.info(f"API: {API_BASE} | Cooldown: {_cooldown}s")
    logger.info("=" * 50)

    reader_list = readers()
    if not reader_list:
        logger.error("No se encontró lector NFC.")
        sys.exit(1)
    logger.info(f"Lector: {reader_list[0]}")

    _token = get_auth_token()
    if not _token:
        logger.error("Token failed. Backend corriendo?")
        sys.exit(1)
    logger.info("Token OK.")

    logger.info("")
    logger.info("ESPERANDO NFC... Acerca tu teléfono al lector.")
    logger.info("Ctrl+C para salir.")
    logger.info("")

    try:
        while True:
            try:
                logger.debug("Intentando leer tag...")
                text = read_tag(reader_list[0])
                if text:
                    process_read(text)
                    time.sleep(_cooldown)
                else:
                    time.sleep(0.5)
            except Exception as e:
                logger.debug(f"Error: {e}")
                time.sleep(2)
    except KeyboardInterrupt:
        logger.info("Saliendo...")


if __name__ == "__main__":
    main()
