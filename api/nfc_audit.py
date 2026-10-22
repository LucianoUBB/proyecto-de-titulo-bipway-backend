"""
BipWay NFC Audit Monitor
Monitorea automáticamente las interacciones NFC en el backend.

Uso:
  python nfc_audit.py

Detecta automáticamente:
- Subidas/bajadas NFC
- Intentos de login
- Errores de conexión
- Actividad del validador
"""

import sys
import time
import requests
import threading
from datetime import datetime

API_BASE = "http://localhost:5000/api"
_check_interval = 2  # segundos entre checks


class NfcAuditMonitor:
    def __init__(self, token):
        self.token = token
        self.last_checks = {}
        self.running = True

    def log(self, msg, level="INFO"):
        ts = datetime.now().strftime("%H:%M:%S")
        colors = {
            "INFO": "\033[36m",
            "OK": "\033[32m",
            "WARN": "\033[33m",
            "ERROR": "\033[31m",
            "RESET": "\033[0m",
        }
        color = colors.get(level, colors["INFO"])
        print(f"{color}[{ts}] [{level}] {msg}{colors['RESET']}")

    def check_saldo(self):
        try:
            r = requests.get(f"{API_BASE}/saldo",
                headers={"Authorization": f"Bearer {self.token}"}, timeout=3)
            if r.status_code == 200:
                data = r.json()
                saldo = data.get('saldo', '?')
                return saldo
        except:
            pass
        return None

    def check_viaje_activo(self):
        try:
            r = requests.get(f"{API_BASE}/viaje/activo/11.111.111-1",
                headers={"Authorization": f"Bearer {self.token}"}, timeout=3)
            if r.status_code == 200:
                data = r.json()
                if data.get('exito') and data.get('viaje'):
                    return data['viaje']
        except:
            pass
        return None

    def check_activity(self):
        try:
            r = requests.get(f"{API_BASE}/tablet/actividad?bus_id=1",
                headers={"Authorization": f"Bearer {self.token}"}, timeout=3)
            if r.status_code == 200:
                data = r.json()
                return data.get('actividad', False)
        except:
            pass
        return False

    def monitor(self):
        self.log("Monitoreando actividad NFC... (Ctrl+C para salir)", "INFO")
        self.log("", "INFO")

        saldo_anterior = self.check_saldo()
        viaje_anterior = self.check_viaje_activo()
        activity_anterior = False

        while self.running:
            try:
                # Check saldo
                saldo_actual = self.check_saldo()
                if saldo_actual is not None and saldo_actual != saldo_anterior:
                    self.log(f"SALDO CAMBIÓ: ${saldo_anterior} → ${saldo_actual}", "OK")
                    saldo_anterior = saldo_actual

                # Check viaje activo
                viaje_actual = self.check_viaje_activo()
                if viaje_actual and not viaje_anterior:
                    self.log(f"VIAJE INICIADO: ID={viaje_actual.get('id')}, tramo_subida={viaje_actual.get('tramo_subida')}", "OK")
                    viaje_actual_state = viaje_actual
                elif not viaje_actual and viaje_anterior:
                    self.log("VIAJE FINALIZADO", "OK")
                    viaje_actual = None

                # Check activity
                activity = self.check_activity()
                if activity and not activity_anterior:
                    self.log("ACTIVIDAD DETECTADA en el bus", "WARN")
                activity_anterior = activity

                time.sleep(_check_interval)

            except KeyboardInterrupt:
                break
            except Exception as e:
                self.log(f"Error en monitor: {e}", "ERROR")
                time.sleep(5)

    def start(self):
        try:
            while True:
                print("\n" + "=" * 50)
                print("BipWay NFC Audit Monitor")
                print("=" * 50)
                print("1. Monitorear actividad NFC")
                print("2. Ver estado actual")
                print("3. Verificar conexión")
                print("q. Salir")
                print()

                cmd = input("Opción: ").strip()

                if cmd == '1':
                    self.monitor()
                elif cmd == '2':
                    self.show_status()
                elif cmd == '3':
                    self.check_connection()
                elif cmd == 'q':
                    break
        except (EOFError, KeyboardInterrupt):
            pass

    def show_status(self):
        self.log("Estado actual:", "INFO")
        saldo = self.check_saldo()
        self.log(f"  Saldo: ${saldo}", "INFO")
        viaje = self.check_viaje_activo()
        if viaje:
            self.log(f"  Viaje activo: ID={viaje.get('id')}, tramo={viaje.get('tramo_subida')}", "INFO")
        else:
            self.log("  Viaje activo: Ninguno", "INFO")

    def check_connection(self):
        try:
            r = requests.get(f"{API_BASE}/saldo",
                headers={"Authorization": f"Bearer {self.token}"}, timeout=3)
            if r.status_code == 200:
                self.log("Conexión OK", "OK")
            else:
                self.log(f"Error HTTP {r.status_code}", "ERROR")
        except Exception as e:
            self.log(f"Sin conexión: {e}", "ERROR")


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


def main():
    token = get_token()
    if not token:
        print("ERROR: No se pudo obtener token. ¿Backend corriendo?")
        sys.exit(1)

    monitor = NfcAuditMonitor(token)
    monitor.start()


if __name__ == "__main__":
    main()
