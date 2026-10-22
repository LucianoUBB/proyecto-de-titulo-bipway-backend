"""
BipWay NFC Reader — pyusb con protocolo CCID via WinUSB
Lee tags NFC del telefono del pasajero (HCE) y procesa subida/bajada via API.

Compatible con ACR1552U IV (driver WinUSB instalado via Zadig).

Uso:
  python nfc_reader.py [--bus-id 1] [--ruta-id 1] [--direccion IDA]
  python nfc_reader.py --test-only --debug    # Solo lee e imprime, sin API
  python nfc_reader.py --cooldown 2 --debug  # Cooldown reducido para testing

Requisitos:
  pip install pyusb libusb requests
  Driver WinUSB instalado en ACR1552 (via Zadig)
"""

import sys
import time
import argparse
import logging
import struct

try:
    import usb.core
    import usb.util
    import usb.backend.libusb1 as libusb1
except ImportError:
    print("ERROR: pyusb no instalado. Ejecuta: pip install pyusb libusb")
    sys.exit(1)

try:
    import requests
except ImportError:
    print("ERROR: requests no instalado. Ejecuta: pip install requests")
    sys.exit(1)

# Buscar libusb DLL
import os
_dll_path = None
for _path in [
    os.path.join(os.path.expanduser('~'), 'AppData', 'Local', 'Programs', 'Python',
                 f'Python{sys.version_info.major}{sys.version_info.minor}',
                 'Lib', 'site-packages', 'libusb', '_platform', 'windows', 'x86_64', 'libusb-1.0.dll'),
    os.path.join(os.path.dirname(__file__), 'libusb-1.0.dll'),
]:
    if os.path.exists(_path):
        _dll_path = os.path.abspath(_path)
        break

_backend = libusb1.get_backend(find_library=lambda x: _dll_path) if _dll_path else None

ACS_VENDOR_ID = 0x072F
PC_TO_RDR = 0x6F
RDR_TO_PC_DATA = 0x80
ICC_POWERON = 0x62
XFR_BLOCK = 0x6F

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


class ACR1552Reader:
    """Comunicacion USB directa con ACR1552U IV via protocolo CCID + WinUSB."""

    def __init__(self):
        self.dev = None
        self.ep_in = None
        self.ep_out = None
        self.sequence = 0

    def find_and_open(self):
        if _backend is None:
            logger.error("No se pudo cargar libusb backend.")
            return False

        # Buscar ACR1552
        self.dev = None
        for d in usb.core.find(find_all=True, backend=_backend):
            if d.idVendor == ACS_VENDOR_ID:
                self.dev = d
                break

        if self.dev is None:
            logger.error("ACR1552 no encontrado. Verifica conexion USB.")
            return False

        logger.info("ACR1552 encontrado")
        logger.debug(f"VID={hex(self.dev.idVendor)} PID={hex(self.dev.idProduct)}")

        # Detach kernel driver
        try:
            for cfg in self.dev:
                for intf in cfg:
                    try:
                        if self.dev.is_kernel_driver_active(intf.bInterfaceNumber):
                            self.dev.detach_kernel_driver(intf.bInterfaceNumber)
                    except:
                        pass
        except:
            pass

        try:
            self.dev.set_configuration()
        except:
            pass

        # Encontrar interfaz CCID (class 11) - usar endpoints BULK (no interrupt)
        cfg = self.dev.get_active_configuration()
        for intf in cfg:
            if intf.bInterfaceClass == 11:
                for ep in intf:
                    if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                        if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK:
                            self.ep_in = ep
                    elif usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                        if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK:
                            self.ep_out = ep
                if self.ep_in and self.ep_out:
                    try:
                        usb.util.claim_interface(self.dev, intf)
                    except:
                        pass
                    logger.info("ACR1552 abierto correctamente")
                    return True

        logger.error("No se encontro interfaz CCID")
        return False

    def _send_ccid(self, data):
        try:
            self.ep_out.write(data, timeout=5000)
        except Exception as e:
            logger.error(f"USB send failed: {e}")
            return None

        try:
            response = bytes(self.ep_in.read(512, timeout=5000))
        except Exception as e:
            logger.error(f"USB receive failed: {e}")
            return None

        if len(response) < 10:
            logger.error(f"Respuesta CCID corta: {len(response)} bytes")
            return None

        # RDR_to_PC_DataBlock: [0:4]=dwLength [4]=slot [5]=seq [6]=status [7]=msgType [10:]=data
        resp_len = struct.unpack('<I', response[0:4])[0]
        msg_type = response[7]

        # Log para debug
        logger.debug(f"CCID response: len={resp_len} msgType={hex(msg_type)}")

        # 0x80 = DataBlock, 0x81 = SlotStatus
        if msg_type == 0x80:  # DataBlock
            return response[10:10 + resp_len]
        elif msg_type == 0x81:  # SlotStatus
            logger.debug("Got SlotStatus response")
            return None
        else:
            logger.error(f"Unexpected CCID msg type: {hex(msg_type)}")
            return None

    def power_on(self):
        # PC_to_RDR_XfrBlock: [0:4]=dwLength [4]=slot [5]=seq [6]=msgType [7:10]=RFU
        cmd = bytearray(10)
        cmd[0:4] = struct.pack('<I', 0)  # length = 0
        cmd[4] = 0x00  # slot
        cmd[5] = self.sequence & 0xFF
        self.sequence += 1
        cmd[6] = ICC_POWERON
        # cmd[7:10] = RFU (3 bytes, auto-zeroed)

        response = self._send_ccid(bytes(cmd))
        if response is None:
            logger.error("ICC Power On failed")
            return False

        logger.info(f"ICC Power On OK - ATR: {self._hex(response)}")
        return True

    def transceive_apdu(self, apdu):
        # PC_to_RDR_XfrBlock: [0:4]=dwLength [4]=slot [5]=seq [6]=msgType [7:10]=RFU
        cmd = bytearray(10)
        cmd[0:4] = struct.pack('<I', len(apdu))
        cmd[4] = 0x00  # slot
        cmd[5] = self.sequence & 0xFF
        self.sequence += 1
        cmd[6] = XFR_BLOCK
        # cmd[7:10] = RFU (3 bytes, auto-zeroed)

        response = self._send_ccid(bytes(cmd) + bytes(apdu))
        return response

    # ============================================================
    # Transparent Session Protocol (FF C2 00 xx ...)
    # Segun Reference Manual ACR1552U v1.09, paginas 47-57
    # ============================================================

    def _transparent_exchange(self, cmd_tlvs):
        """Enviar comando Transparent Exchange [FF C2 00 01 ...] con TLVs."""
        apdu = bytes([0xFF, 0xC2, 0x00, 0x01]) + cmd_tlvs
        return self.transceive_apdu(apdu)

    def _transparent_session_control(self, control_byte):
        """Enviar comando de control de Transparent Session [FF C2 00 00 02 ...]."""
        apdu = bytes([0xFF, 0xC2, 0x00, 0x00, 0x02, control_byte, 0x00])
        return self.transceive_apdu(apdu)

    def start_transparent_session(self):
        """Iniciar Transparent Session (Tag 81h)."""
        logger.debug("Starting Transparent Session...")
        resp = self._transparent_session_control(0x81)
        if resp and len(resp) >= 2 and resp[-2] == 0x90:
            logger.debug("Transparent Session started OK")
            return True
        logger.error(f"Start Transparent Session failed: {self._hex(resp) if resp else 'None'}")
        return False

    def end_transparent_session(self):
        """Finalizar Transparent Session (Tag 82h)."""
        logger.debug("Ending Transparent Session...")
        resp = self._transparent_session_control(0x82)
        if resp and len(resp) >= 2 and resp[-2] == 0x90:
            logger.debug("Transparent Session ended OK")
            return True
        logger.debug(f"End Transparent Session: {self._hex(resp) if resp else 'None'}")
        return False

    def turn_off_rf(self):
        """Apagar campo RF (Tag 83h)."""
        logger.debug("Turning off RF field...")
        resp = self._transparent_session_control(0x83)
        return resp is not None

    def turn_on_rf(self):
        """Encender campo RF (Tag 84h)."""
        logger.debug("Turning on RF field...")
        resp = self._transparent_session_control(0x84)
        return resp is not None

    def activate_iso14443_4a(self):
        """Activar ISO 14443-4 Type A [FF C2 00 02 04 8F 02 00 04]."""
        logger.debug("Activating ISO 14443-4A...")
        apdu = bytes([0xFF, 0xC2, 0x00, 0x02, 0x04, 0x8F, 0x02, 0x00, 0x04])
        resp = self.transceive_apdu(apdu)
        if resp is None:
            logger.error("Activate ISO 14443-4A failed - no response")
            return None

        logger.debug(f"Activate ISO 14443-4A response: {self._hex(resp)}")

        # Parsear respuesta: buscar ATR en TLV 5F51
        # Formato: C0 [len] [status] 90 00 5F 51 [atr_len] [ATR...] 90 00
        if len(resp) >= 2 and resp[-2] == 0x90 and resp[-1] == 0x00:
            # Buscar TLV 5F51 (ATR)
            i = 0
            while i < len(resp) - 1:
                if resp[i] == 0x5F and resp[i+1] == 0x51:
                    atr_len = resp[i+2] if i+2 < len(resp) else 0
                    atr = resp[i+3:i+3+atr_len]
                    if atr:
                        logger.info(f"ATR: {self._hex(atr)}")
                        return atr
                i += 1
            logger.debug("No ATR found in response (tag may not be present yet)")
            return b''

        return None

    def set_transparent_pcb(self, pcb=0x0A):
        """Configurar PCB para transparent exchange con CRC, parity, protocol prologue.
        PCB 0x0A = I-block with chaining, CRC enabled, parity enabled, prologue enabled.
        [FF C2 00 01 0A 90 02 00 00 FF 6E 03 07 01 {PCB}]
        """
        logger.debug(f"Setting transparent PCB to {hex(pcb)}...")
        cmd_tlvs = bytes([
            0x90, 0x02, 0x00, 0x00,  # Transceive Flag: enable all (CRC, parity, prologue)
            0xFF, 0x6E, 0x03, 0x07, 0x01, pcb  # FWTI: set frame waiting time
        ])
        resp = self._transparent_exchange(cmd_tlvs)
        if resp and len(resp) >= 2 and resp[-2] == 0x90:
            logger.debug("PCB set OK")
            return True
        logger.error(f"Set PCB failed: {self._hex(resp) if resp else 'None'}")
        return False

    def transparent_transceive(self, data, timeout_ms=5000):
        """Enviar y recibir datos via Transparent Exchange.
        TLV: 5F 46 04 [timeout_bytes] 95 [len] [data]
        """
        # Timer TLV: 5F 46 04 [timeout in microseconds, LSB first]
        timeout_us = timeout_ms * 1000  # ms a us
        timer_tlv = bytes([0x5F, 0x46, 0x04]) + struct.pack('<I', timeout_us)

        # Transceive TLV: 95 [len] [data]
        if len(data) < 0x80:
            transceive_tlv = bytes([0x95, len(data)]) + bytes(data)
        else:
            transceive_tlv = bytes([0x95, 0x81, len(data)]) + bytes(data)

        cmd_tlvs = timer_tlv + transceive_tlv
        resp = self._transparent_exchange(cmd_tlvs)

        if resp is None:
            logger.debug("Transparent transceive: no response")
            return None

        logger.debug(f"Transparent response: {self._hex(resp)}")

        # Parsear TLV de respuesta
        # Buscar TLV 97 (Response Data)
        i = 0
        while i < len(resp) - 1:
            if resp[i] == 0x97:
                data_len = resp[i+1]
                if data_len < 0x80:
                    response_data = resp[i+2:i+2+data_len]
                elif resp[i+1] == 0x81 and i+2 < len(resp):
                    data_len = resp[i+2]
                    response_data = resp[i+3:i+3+data_len]
                else:
                    response_data = resp[i+2:i+2+data_len]
                logger.debug(f"Response data: {self._hex(response_data)}")
                return response_data
            elif resp[i] == 0x96:
                # Response Status
                if i+2 < len(resp):
                    status = resp[i+1]
                    logger.debug(f"Response status: {hex(status)}")
                    if status & 0x01:  # CRC error
                        logger.warning("CRC error in response")
            i += 1

        # Si no hay TLV 97, retornar toda la respuesta
        return resp

    def read_bipway_tag(self):
        # SELECT AID BipWay
        bipway_aid = [0xF0, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06]
        select_apdu = bytes([0x00, 0xA4, 0x04, 0x00, len(bipway_aid)] + bipway_aid + [0x00])
        resp = self.transceive_apdu(select_apdu)

        if resp is None or len(resp) < 2:
            return None

        sw1, sw2 = resp[-2], resp[-1]
        logger.debug(f"SELECT AID: SW={sw1:02X}{sw2:02X}")

        if sw1 != 0x90 or sw2 != 0x00:
            return None

        # READ BINARY
        read_apdu = bytes([0x00, 0xB0, 0x00, 0x00, 0x00])
        read_resp = self.transceive_apdu(read_apdu)
        if read_resp and len(read_resp) >= 2:
            if read_resp[-2] == 0x90 and read_resp[-1] == 0x00:
                text = parse_ndef(read_resp[:-2])
                if text:
                    return text

        # GET DATA
        getdata_apdu = bytes([0x80, 0xCA, 0x00, 0x00, 0x00])
        getdata_resp = self.transceive_apdu(getdata_apdu)
        if getdata_resp and len(getdata_resp) >= 2:
            if getdata_resp[-2] == 0x90 and getdata_resp[-1] == 0x00:
                text = parse_ndef(getdata_resp[:-2])
                if text:
                    return text

        return None

    def read_bipway_tag_transparent(self):
        """Leer tag BipWay usando Transparent Session protocol.
        Flujo segun reference manual:
        1. Start Transparent Session
        2. Turn Off RF
        3. Turn On RF
        4. Activate ISO 14443-4A
        5. Set PCB
        6. Send SELECT AID via Transparent Exchange
        7. Send READ BINARY via Transparent Exchange
        8. End Transparent Session
        """
        # Paso 1: Iniciar Transparent Session
        if not self.start_transparent_session():
            logger.error("Failed to start transparent session")
            return None

        try:
            # Paso 2-3: Reciclar campo RF
            self.turn_off_rf()
            time.sleep(0.1)
            self.turn_on_rf()
            time.sleep(0.2)

            # Paso 4: Activar ISO 14443-4A
            atr = self.activate_iso14443_4a()
            if atr is None:
                logger.debug("No se pudo activar ISO 14443-4A (tag puede no estar presente)")
                return None

            # Paso 5: Configurar PCB
            if not self.set_transparent_pcb(0x0A):
                logger.warning("PCB setup failed, continuing anyway...")

            # Paso 6: SELECT AID BipWay
            bipway_aid = bytes([0xF0, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06])
            select_apdu = bytes([0x00, 0xA4, 0x04, 0x00, len(bipway_aid)]) + bipway_aid + bytes([0x00])

            logger.debug(f"SELECT AID via transparent: {self._hex(select_apdu)}")
            resp = self.transparent_transceive(select_apdu, timeout_ms=2000)

            if resp is None or len(resp) < 2:
                logger.debug("SELECT AID: no response or too short")
                return None

            sw1, sw2 = resp[-2], resp[-1]
            logger.info(f"SELECT AID: SW={sw1:02X}{sw2:02X}")

            if sw1 != 0x90 or sw2 != 0x00:
                logger.debug(f"SELECT AID failed: {hex(sw1)}{hex(sw2)}")
                return None

            # Paso 7: READ BINARY
            read_apdu = bytes([0x00, 0xB0, 0x00, 0x00, 0x00])
            logger.debug(f"READ BINARY via transparent: {self._hex(read_apdu)}")
            read_resp = self.transparent_transceive(read_apdu, timeout_ms=2000)

            if read_resp and len(read_resp) >= 2:
                if read_resp[-2] == 0x90 and read_resp[-1] == 0x00:
                    text = parse_ndef(read_resp[:-2])
                    if text:
                        logger.info(f"READ BINARY OK: {text}")
                        return text

            # Intentar GET DATA
            getdata_apdu = bytes([0x80, 0xCA, 0x00, 0x00, 0x00])
            logger.debug(f"GET DATA via transparent: {self._hex(getdata_apdu)}")
            getdata_resp = self.transparent_transceive(getdata_apdu, timeout_ms=2000)

            if getdata_resp and len(getdata_resp) >= 2:
                if getdata_resp[-2] == 0x90 and getdata_resp[-1] == 0x00:
                    text = parse_ndef(getdata_resp[:-2])
                    if text:
                        logger.info(f"GET DATA OK: {text}")
                        return text

            return None

        finally:
            # Paso 8: Siempre finalizar Transparent Session
            self.end_transparent_session()

    def close(self):
        if self.dev:
            try:
                usb.util.dispose_resources(self.dev)
            except:
                pass
        self.dev = None

    def _hex(self, data):
        return ":".join(f"{b:02X}" for b in data)


def parse_ndef(data):
    try:
        if not data:
            return None
        offset = 0
        while offset < len(data):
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
                    logger.info(f"Texto NDEF: {text}")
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
        logger.error(f"Error parseando NDEF: {e}")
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
            logger.info(f"COBRO: ${r.get('tarifa', '-')} | Saldo: ${r.get('saldo_anterior', '-')} -> ${r.get('saldo_nuevo', '-')}")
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
    # Usar variables de entorno o valores por defecto para testing
    nfc_rut = os.environ.get("NFC_RUT", "99.999.999-9")
    nfc_password = os.environ.get("NFC_PASSWORD", "test123")
    try:
        r = requests.post(f"{API_BASE}/login", json={"rut": nfc_rut, "password": nfc_password}, timeout=5)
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

    parser = argparse.ArgumentParser(description="BipWay NFC Reader (pyusb + CCID)")
    parser.add_argument("--bus-id", type=int, default=1)
    parser.add_argument("--ruta-id", type=int, default=1)
    parser.add_argument("--direccion", default="IDA", choices=["IDA", "VUELTA"])
    parser.add_argument("--api-url", default="http://localhost:5000/api")
    parser.add_argument("--cooldown", type=int, default=5)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--test-only", action="store_true",
                        help="Solo leer e imprimir NFC, sin llamar a la API")
    parser.add_argument("--transparent", action="store_true",
                        help="Usar Transparent Session protocol (FF C2) para HCE")
    args = parser.parse_args()

    if args.debug:
        logging.getLogger().setLevel(logging.DEBUG)

    _bus_id = args.bus_id
    _ruta_id = args.ruta_id
    _direccion = args.direccion
    _cooldown = args.cooldown
    API_BASE = args.api_url

    logger.info("=" * 50)
    logger.info("BipWay NFC Reader (pyusb + CCID)")
    if args.test_only:
        logger.info("MODO TEST - sin llamadas a API")
    if args.transparent:
        logger.info("MODO TRANSPARENT SESSION (FF C2)")
    logger.info("=" * 50)
    logger.info(f"Bus: {_bus_id} | Ruta: {_ruta_id} | Dir: {_direccion}")
    logger.info(f"API: {API_BASE} | Cooldown: {_cooldown}s")
    logger.info("=" * 50)

    reader = ACR1552Reader()
    if not reader.find_and_open():
        sys.exit(1)

    if not reader.power_on():
        logger.warning("No se pudo encender chip ICC (puede ser normal sin tarjeta)")

    if not args.test_only:
        _token = get_auth_token()
        if not _token:
            logger.error("Token failed. Backend corriendo?")
            reader.close()
            sys.exit(1)
        logger.info("Token OK.")
    else:
        logger.info("Saltando autenticacion (modo test)")

    logger.info("")
    logger.info("ESPERANDO NFC... Acerca tu telefono al lector.")
    logger.info("Ctrl+C para salir.")
    logger.info("")

    try:
        while True:
            try:
                logger.debug("Intentando leer tag...")
                if args.transparent:
                    text = reader.read_bipway_tag_transparent()
                else:
                    text = reader.read_bipway_tag()
                if text:
                    if args.test_only:
                        logger.info(f"{'='*40}")
                        logger.info(f"PAYLOAD: {text}")
                        parts = text.split('|')
                        if parts[0] == 'BipWay' and len(parts) >= 2:
                            logger.info(f"  RUT: {parts[1]}")
                            if len(parts) >= 3:
                                logger.info(f"  Timestamp: {parts[2]}")
                        logger.info(f"{'='*40}")
                    else:
                        process_read(text)
                    time.sleep(_cooldown)
                else:
                    time.sleep(0.5)
            except Exception as e:
                logger.debug(f"Error: {e}")
                time.sleep(2)
    except KeyboardInterrupt:
        logger.info("Saliendo...")
    finally:
        reader.close()


if __name__ == "__main__":
    main()
