import requests
import json
import sys
from datetime import datetime
from pathlib import Path


class Tee:
    """Escribe en stdout y en un archivo simultáneamente."""
    def __init__(self, archivo):
        self.terminal = sys.stdout
        self.archivo = archivo

    def write(self, mensaje):
        self.terminal.write(mensaje)
        self.archivo.write(mensaje)

    def flush(self):
        self.terminal.flush()
        self.archivo.flush()


BASE = 'http://127.0.0.1:5000'

# Guardar output en archivo
pruebas_dir = Path(__file__).parent / "pruebas"
pruebas_dir.mkdir(exist_ok=True)
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
_log_file = open(pruebas_dir / f"tests_{timestamp}.txt", "w", encoding="utf-8")
sys.stdout = Tee(_log_file)

passed = 0
failed = 0

def test(name, result, expected=True):
    global passed, failed
    ok = result == expected
    status = "PASS" if ok else "FAIL"
    if ok:
        passed += 1
    else:
        failed += 1
    print(f"  [{status}] {name}")
    return ok

# Login admin
print("=== TEST 1: Login Admin ===")
r = requests.post(f'{BASE}/api/login', json={'rut': '00.000.000-0', 'password': 'admin123'})
data = r.json()
test("Login admin", data.get('exito'))
admin_token = data.get('token', '')
admin_h = {'Authorization': f'Bearer {admin_token}'}

# Login pasajero
print("\n=== TEST 2: Login Pasajero ===")
r = requests.post(f'{BASE}/api/login', json={'rut': '11.111.111-1', 'password': 'test123'})
data = r.json()
test("Login pasajero", data.get('exito'))
pasajero_token = data.get('token', '')
pasajero_h = {'Authorization': f'Bearer {pasajero_token}'}

# Login chofer
print("\n=== TEST 3: Login Chofer ===")
r = requests.post(f'{BASE}/api/login', json={'rut': '99.999.999-9', 'password': 'test123'})
data = r.json()
test("Login chofer", data.get('exito'))
chofer_token = data.get('token', '')
chofer_h = {'Authorization': f'Bearer {chofer_token}'}

# Estadisticas
print("\n=== TEST 4: Estadisticas Usuario ===")
r = requests.get(f'{BASE}/api/usuario/estadisticas', headers=pasajero_h)
data = r.json()
test("Estadisticas", data.get('exito'))
stats = data.get('estadisticas', {})
print(f"  viajes_totales={stats.get('viajes_totales')}, tramos_totales={stats.get('tramos_totales')}")

# Estado tablet
print("\n=== TEST 5: Estado Tablet ===")
r = requests.get(f'{BASE}/api/tablet/estado', headers=chofer_h)
data = r.json()
test("Estado tablet", data.get('exito'))
estado = data.get('estado', {})
print(f"  direccion={estado.get('direccion_actual')}, jornada={estado.get('jornada_activa')}")

# Iniciar jornada tablet
print("\n=== TEST 6: Iniciar Jornada Tablet ===")
r = requests.post(f'{BASE}/api/tablet/iniciar-jornada', headers=chofer_h, json={'bus_id': 'BUS_001', 'direccion': 'IDA'})
data = r.json()
test("Iniciar jornada", data.get('exito'))
print(f"  mensaje={data.get('mensaje')}")

# Habilitar auto-detect (jornada inició con selección manual)
print("\n=== TEST 7: Habilitar Auto-Detect ===")
r = requests.post(f'{BASE}/api/tablet/auto-detect', headers=chofer_h, json={'activar': True})
data = r.json()
test("Auto-detect activado", data.get('auto_detect') == True)
print(f"  auto_detect={data.get('auto_detect')}")

# Detectar direccion
print("\n=== TEST 8: Detectar Direccion (tramo 500 = IDA) ===")
r = requests.post(f'{BASE}/api/tablet/detectar', headers=chofer_h, json={'tramo': 500})
data = r.json()
test("Detectar IDA", data.get('direccion') == 'IDA')
print(f"  direccion={data.get('direccion')}")

print("\n=== TEST 9: Detectar Direccion (tramo 1000 = VUELTA) ===")
r = requests.post(f'{BASE}/api/tablet/detectar', headers=chofer_h, json={'tramo': 1000})
data = r.json()
test("Detectar VUELTA", data.get('direccion') == 'VUELTA')
print(f"  direccion={data.get('direccion')}")

# Generar QR comprimido
print("\n=== TEST 10: Generar QR Comprimido ===")
r = requests.post(f'{BASE}/api/tablet/qr/generar', headers=chofer_h, json={'bus_id': 'BUS_001', 'ruta_id': 1})
data = r.json()
test("Generar QR", data.get('exito'))
qr = data.get('token_qr', '')
print(f"  QR={qr}")

# Validar QR comprimido
print("\n=== TEST 11: Validar QR Comprimido ===")
r = requests.post(f'{BASE}/api/tablet/qr/validar', headers=chofer_h, json={'token_qr': qr})
data = r.json()
test("Validar QR", data.get('exito'))
print(f"  bus={data.get('bus_id')}, ruta={data.get('ruta_id')}, dir={data.get('direccion')}")

# Cambiar direccion
print("\n=== TEST 12: Cambiar Direccion a VUELTA ===")
r = requests.post(f'{BASE}/api/tablet/direccion', headers=chofer_h, json={'direccion': 'VUELTA'})
data = r.json()
test("Cambiar a VUELTA", data.get('direccion') == 'VUELTA')
print(f"  direccion={data.get('direccion')}")

# Toggle auto-detect off
print("\n=== TEST 13: Desactivar Auto-Detect ===")
r = requests.post(f'{BASE}/api/tablet/auto-detect', headers=chofer_h, json={'activar': False})
data = r.json()
test("Auto-detect off", data.get('auto_detect') == False)
print(f"  auto_detect={data.get('auto_detect')}")

# Toggle auto-detect on
print("\n=== TEST 14: Activar Auto-Detect ===")
r = requests.post(f'{BASE}/api/tablet/auto-detect', headers=chofer_h, json={'activar': True})
data = r.json()
test("Auto-detect on", data.get('auto_detect') == True)
print(f"  auto_detect={data.get('auto_detect')}")

# Cerrar jornada tablet
print("\n=== TEST 15: Cerrar Jornada Tablet ===")
r = requests.post(f'{BASE}/api/tablet/cerrar-jornada', headers=chofer_h)
data = r.json()
test("Cerrar jornada", data.get('exito'))
print(f"  mensaje={data.get('mensaje')}")

# Limpiar admin
print("\n=== TEST 16: Ejecutar Limpieza (admin) ===")
r = requests.post(f'{BASE}/api/admin/limpieza', headers=admin_h)
data = r.json()
test("Limpieza admin", data.get('exito'))
print(f"  resultado={json.dumps(data.get('resultado', {}))}")

# Verificar estado post-limpieza
print("\n=== TEST 17: Verificar Estado Post-Cierre ===")
r = requests.get(f'{BASE}/api/tablet/estado', headers=chofer_h)
data = r.json()
estado = data.get('estado', {})
test("Jornada cerrada", estado.get('jornada_activa') == False)
test("Direccion reset", estado.get('direccion_actual') == 'IDA')
print(f"  jornada_activa={estado.get('jornada_activa')}, dir={estado.get('direccion_actual')}")

print(f"\n{'='*50}")
print(f"RESULTADO: {passed} passed, {failed} failed de {passed+failed} total")
print(f"{'='*50}")

# Restaurar stdout y cerrar archivo
log_path = _log_file.name
sys.stdout = sys.__stdout__
_log_file.close()
print(f"\nResultado guardado en: {log_path}")

