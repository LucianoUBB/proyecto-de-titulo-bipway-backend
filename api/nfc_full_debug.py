"""
BipWay NFC Full Debug
Muestra logs del backend en tiempo real + monitorea actividad.

Uso:
  python nfc_full_debug.py

Este script:
1. Se conecta al backend y muestra logs en tiempo real
2. Monitorea cambios de saldo y viajes
3. Muestra qué endpoints se llaman cuando alguien interactúa con NFC
"""

import sys
import time
import requests
import json
from datetime import datetime

API_BASE = "http://localhost:5000/api"


def get_token():
    nfc_rut = os.environ.get("NFC_RUT", "99.999.999-9")
    nfc_password = os.environ.get("NFC_PASSWORD", "test123")
    try:
        r = requests.post(f"{API_BASE}/login", json={
            "rut": nfc_rut, "password": nfc_password
        }, timeout=5)
        if r.status_code == 200 and r.json().get('exito'):
            return r.json().get('token')
    except:
        pass
    return None


def test_subida(token):
    print("\n[TEST] Subida NFC...")
    try:
        r = requests.post(f"{API_BASE}/viaje/subida",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "rut_pasajero": "11.111.111-1",
                "bus_id": 1, "ruta_id": 1,
                "direccion": "IDA",
                "latitud": -36.6067, "longitud": -72.1034
            }, timeout=10)
        data = r.json()
        if data.get('exito'):
            print(f"[OK] SUBIDA: tramo={data.get('tramo_subida')}")
        else:
            print(f"[ERROR] {data.get('mensaje')}")
        return data
    except Exception as e:
        print(f"[ERROR] {e}")
        return None


def test_bajada(token):
    print("\n[TEST] Bajada NFC...")
    try:
        r = requests.post(f"{API_BASE}/viaje/bajada",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "rut_pasajero": "11.111.111-1",
                "latitud": -36.6200, "longitud": -72.1100
            }, timeout=10)
        data = r.json()
        if data.get('exito'):
            print(f"[OK] BAJADA: tarifa=${data.get('tarifa')}, saldo={data.get('saldo_anterior')}→{data.get('saldo_nuevo')}")
        else:
            print(f"[ERROR] {data.get('mensaje')}")
        return data
    except Exception as e:
        print(f"[ERROR] {e}")
        return None


def show_status(token):
    print("\n[ESTADO]")
    # Saldo
    try:
        r = requests.get(f"{API_BASE}/saldo",
            headers={"Authorization": f"Bearer {token}"}, timeout=3)
        if r.status_code == 200:
            print(f"  Saldo: ${r.json().get('saldo', '?')}")
    except:
        print("  Saldo: error")

    # Viaje activo
    try:
        r = requests.get(f"{API_BASE}/viaje/activo/11.111.111-1",
            headers={"Authorization": f"Bearer {token}"}, timeout=3)
        data = r.json()
        if data.get('exito') and data.get('viaje'):
            v = data['viaje']
            print(f"  Viaje: ID={v['id']}, tramo_subida={v.get('tramo_subida')}, nodos={v.get('nodos_recorridos')}")
        else:
            print("  Viaje: ninguno activo")
    except:
        print("  Viaje: error")


def monitor(token):
    """Monitoreo continuo de actividad NFC."""
    print("\n[MONITOR] Monitoreando... (Ctrl+C para salir)")
    print("  Esperando actividad NFC...\n")

    saldo_prev = None
    viaje_prev = None

    while True:
        try:
            # Check saldo
            try:
                r = requests.get(f"{API_BASE}/saldo",
                    headers={"Authorization": f"Bearer {token}"}, timeout=3)
                if r.status_code == 200:
                    saldo = r.json().get('saldo')
                    if saldo_prev is not None and saldo != saldo_prev:
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] SALDO: ${saldo_prev} → ${saldo}")
                    saldo_prev = saldo
            except:
                pass

            # Check viaje
            try:
                r = requests.get(f"{API_BASE}/viaje/activo/11.111.111-1",
                    headers={"Authorization": f"Bearer {token}"}, timeout=3)
                data = r.json()
                if data.get('exito') and data.get('viaje'):
                    viaje = data['viaje']
                    if viaje_prev is None:
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] VIAJE INICIADO: ID={viaje['id']}, tramo={viaje.get('tramo_subida')}")
                    viaje_prev = viaje
                elif viaje_prev is not None:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] VIAJE FINALIZADO")
                    viaje_prev = None
            except:
                pass

            time.sleep(2)

        except KeyboardInterrupt:
            break


def main():
    print("=" * 50)
    print("BipWay NFC Full Debug")
    print("=" * 50)

    token = get_token()
    if not token:
        print("ERROR: Backend no disponible")
        sys.exit(1)
    print("Backend conectado OK\n")

    while True:
        print("1. Test subida NFC")
        print("2. Test bajada NFC")
        print("3. Ver estado")
        print("4. Monitorear actividad")
        print("q. Salir")

        cmd = input("\n> ").strip()

        if cmd == '1':
            test_subida(token)
        elif cmd == '2':
            test_bajada(token)
        elif cmd == '3':
            show_status(token)
        elif cmd == '4':
            monitor(token)
        elif cmd == 'q':
            break


if __name__ == "__main__":
    main()
