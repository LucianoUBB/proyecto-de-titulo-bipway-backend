"""
ACR1552U IV NFC initialization test.
Sends ACS-specific pseudo-APDU commands to enable NFC card reading.

ACS pseudo-APDU format: FF [INS] [P1] [P2] [Le] [Data...]
- FF 00 40 0D 04 XX YY ZZ WW  → Set PICC operating parameters
- FF 00 52 XX 00              → Buzzer / LED control
- FF C1 01 00                 → Get firmware version (ANSI)
- FF CA 01 00                 → Get UID via PICC

Usage:
  python nfc_acr1552_init.py
"""

import sys
import struct
import time
import usb.core
import usb.util
import usb.backend.libusb1 as libusb1
import os

_dll_path = None
for _path in [
    os.path.join(os.path.expanduser('~'), 'AppData', 'Local', 'Programs', 'Python',
                 f'Python{sys.version_info.major}{sys.version_info.minor}',
                 'Lib', 'site-packages', 'libusb', '_platform', 'windows', 'x86_64', 'libusb-1.0.dll'),
]:
    if os.path.exists(_path):
        _dll_path = os.path.abspath(_path)
        break

_backend = libusb1.get_backend(find_library=lambda x: _dll_path) if _dll_path else None
if _backend is None:
    print("ERROR: libusb no encontrado")
    sys.exit(1)

ACS_VENDOR_ID = 0x072F
PC_TO_RDR = 0x6F
RDR_TO_PC_DATA = 0x80
ICC_POWERON = 0x62
XFR_BLOCK = 0x6F


def _send_ccid(ep_out, ep_in, data, timeout=5000):
    ep_out.write(data, timeout=timeout)
    return bytes(ep_in.read(512, timeout=timeout))


def ccid_cmd(ep_out, ep_in, cmd_byte, payload=b"", seq=0):
    cmd = bytearray(10)
    cmd[0:4] = struct.pack('<I', len(payload))
    cmd[4] = 0x00
    cmd[5] = seq & 0xFF
    cmd[6] = cmd_byte
    # cmd[7:10] = RFU (3 bytes, auto-zeroed)
    return _send_ccid(ep_out, ep_in, bytes(cmd) + payload)


def apdu(ep_out, ep_in, apdu_data, seq=0):
    return ccid_cmd(ep_out, ep_in, XFR_BLOCK, bytes(apdu_data), seq)


def hex_str(data):
    return ":".join(f"{b:02X}" for b in data)


def main():
    print("=" * 50)
    print("ACR1552U IV — NFC Initialization Test")
    print("=" * 50)

    # Find device
    dev = None
    for d in usb.core.find(find_all=True, backend=_backend):
        if d.idVendor == ACS_VENDOR_ID:
            dev = d
            break
    if dev is None:
        print("ACR1552 no encontrado")
        sys.exit(1)
    print(f"Dispositivo: VID={hex(dev.idVendor)} PID={hex(dev.idProduct)}")

    # Open CCID interface
    try:
        for cfg in dev:
            for intf in cfg:
                try:
                    if dev.is_kernel_driver_active(intf.bInterfaceNumber):
                        dev.detach_kernel_driver(intf.bInterfaceNumber)
                except:
                    pass
    except:
        pass
    try:
        dev.set_configuration()
    except:
        pass

    cfg = dev.get_active_configuration()
    ep_in = ep_out = None
    for intf in cfg:
        if intf.bInterfaceClass == 11:
            for ep in intf:
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                    if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK:
                        ep_in = ep
                elif usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                    if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK:
                        ep_out = ep
            if ep_in and ep_out:
                break

    if not ep_in or not ep_out:
        print("No se encontraron endpoints CCID")
        sys.exit(1)
    print(f"Endpoints: OUT={hex(ep_out.bEndpointAddress)} IN={hex(ep_in.bEndpointAddress)}")

    try:
        usb.util.claim_interface(dev, intf)
    except:
        pass

    seq = 0

    # Step 1: Get firmware version
    print("\n[1] Get Firmware Version (FF C1 01 00)")
    fw_apdu = [0xFF, 0xC1, 0x01, 0x00]
    resp = apdu(ep_out, ep_in, fw_apdu, seq); seq += 1
    print(f"    RX: {hex_str(resp)}")
    if resp:
        sw1, sw2 = resp[-2], resp[-1]
        print(f"    SW: {sw1:02X}{sw2:02X}")
        if len(resp) > 2:
            print(f"    Firmware: {bytes(resp[:-2]).decode('ascii', errors='replace')}")

    # Step 2: Set PICC operating parameters for ISO 14443-4
    # FF 00 40 P1 P2 [Len] [Data...]
    # P1 = PICC operating parameter:
    #   Bit 0-1: baud rate (00=106k, 01=212k, 10=424k, 11=848k)
    #   Bit 2: frame size (0=254, 1=255 bytes)
    #   Bit 3: PICC reset (0=no, 1=yes)
    #   Bit 4: PICC auto power down (0=no, 1=yes)
    #   Bit 5: infinite PS-on (0=no, 1=yes)
    #   Bit 6-7: T=CL protocol type
    print("\n[2] Set PICC Operating Parameters")
    # P1 = 0x08 = infinite PS-on + auto detect
    # Actually for ISO14443-4: P1=0x00, P2=0x00 (default), then set T=CL params
    picc_params = [0xFF, 0x00, 0x40, 0x08, 0x00]  # infinite PS-on
    resp = apdu(ep_out, ep_in, picc_params, seq); seq += 1
    print(f"    RX: {hex_str(resp)}")
    if resp:
        print(f"    SW: {resp[-2]:02X}{resp[-1]:02X}")

    # Step 3: Power on field / activate PICC
    print("\n[3] Activate Field (FF 00 40 xx 00)")
    activate = [0xFF, 0x00, 0x40, 0x0E, 0x04, 0x00, 0x00, 0x00, 0x00]  # RF field ON
    resp = apdu(ep_out, ep_in, activate, seq); seq += 1
    print(f"    RX: {hex_str(resp)}")
    if resp:
        print(f"    SW: {resp[-2]:02X}{resp[-1]:02X}")

    # Step 4: Get PICC type (poll for NFC)
    print("\n[4] Get PICC Info (FF CA xx xx 00)")
    get_picc = [0xFF, 0xCA, 0x00, 0x00, 0x00]  # Get UID
    resp = apdu(ep_out, ep_in, get_picc, seq); seq += 1
    print(f"    RX: {hex_str(resp)}")
    if resp:
        print(f"    SW: {resp[-2]:02X}{resp[-1]:02X}")
        if resp[-2:] == [0x90, 0x00]:
            print(f"    UID: {hex_str(resp[:-2])}")

    # Step 5: Standard SELECT AID BipWay
    print("\n[5] SELECT AID BipWay (standard)")
    bipway_aid = [0xF0, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06]
    select_apdu = [0x00, 0xA4, 0x04, 0x00, len(bipway_aid)] + bipway_aid + [0x00]
    resp = apdu(ep_out, ep_in, select_apdu, seq); seq += 1
    print(f"    RX: {hex_str(resp)}")
    if resp:
        print(f"    SW: {resp[-2]:02X}{resp[-1]:02X}")

    # Step 6: Try transparent mode / T=CL direct
    print("\n[6] T=CL Transparent (FF 00 xx xx)")
    # Try to set protocol to T=CL
    set_protocol = [0xFF, 0x00, 0x41, 0x00, 0x00]  # Set T=CL protocol
    resp = apdu(ep_out, ep_in, set_protocol, seq); seq += 1
    print(f"    RX: {hex_str(resp)}")
    if resp:
        print(f"    SW: {resp[-2]:02X}{resp[-1]:02X}")

    # Step 7: Wait for card and try SELECT
    print("\n[7] Esperando tag... Acerca tu telefono (5s)")
    for i in range(10):
        try:
            select_apdu = [0x00, 0xA4, 0x04, 0x00, len(bipway_aid)] + bipway_aid + [0x00]
            resp = apdu(ep_out, ep_in, select_apdu, seq); seq += 1
            sw = (resp[-2], resp[-1]) if resp else (0, 0)
            if sw != (0x6F, 0x42) and sw != (0x6F, 0x41):  # Skip common errors
                print(f"    [{i}] SW: {sw[0]:02X}{sw[1]:02X} RX: {hex_str(resp)}")
            if sw == (0x90, 0x00):
                # Got response! Try READ BINARY
                read_apdu = [0x00, 0xB0, 0x00, 0x00, 0x00]
                r = apdu(ep_out, ep_in, read_apdu, seq); seq += 1
                print(f"    READ: {hex_str(r)} SW: {r[-2]:02X}{r[-1]:02X}")
                if r[-2:] == [0x90, 0x00] and len(r) > 2:
                    print(f"    DATA: {bytes(r[:-2]).decode('utf-8', errors='replace')}")
                break
        except Exception as e:
            print(f"    [{i}] Error: {e}")
        time.sleep(0.5)

    print("\n" + "=" * 50)
    print("Test completado.")
    print("=" * 50)


if __name__ == "__main__":
    main()
