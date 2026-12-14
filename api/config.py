import os
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

try:
    # En Windows/macOS de desarrollo requiere el paquete `tzdata`
    from zoneinfo import ZoneInfo
    TZ_CL = ZoneInfo("America/Santiago")
except Exception:
    TZ_CL = None

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


# Hora actual de Chile naive (ISO 8601 local) para timestamps de negocio.
# Evita el desfase cuando el servidor no corre en America/Santiago.
def ahora_cl():
    ahora = datetime.now(TZ_CL) if TZ_CL else datetime.now()
    return ahora.replace(tzinfo=None)

FINTOC_SECRET_KEY = os.getenv("FINTOC_SECRET_KEY", "")
FINTOC_WEBHOOK_SECRET = os.getenv("FINTOC_WEBHOOK_SECRET", "")
FINTOC_API_URL = os.getenv("FINTOC_API_URL", "https://api.fintoc.com/v1")
# URL pública HTTPS (proxy de la U) para success_url/cancel_url de Checkout Sessions.
# Fintoc rechaza URLs HTTP, por eso no se usa FRONTEND_URL (:8010 es HTTP plano).
FINTOC_PUBLIC_URL = os.getenv("FINTOC_PUBLIC_URL", "https://parra.chillan.ubiobio.cl/inter-ruta").rstrip("/")

# Base pública para enlaces de email (misma que Fintoc): /api/verificar-email/<token>
VERIFICATION_BASE_URL = os.getenv("VERIFICATION_BASE_URL", FINTOC_PUBLIC_URL).rstrip("/")

# URL de conexión PostgreSQL — única fuente de verdad (sin fallback a SQLite).
# Ej local: postgresql://postgres:clave@localhost:5432/bipway
# La define el .env (o DATABASE_URL en el entorno); en tests la fija conftest.py.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

SALDO_MINIMO_RECARGA = float(os.getenv("SALDO_MINIMO_RECARGA", "1000.0"))
SALDO_MAXIMO_RECARGA = float(os.getenv("SALDO_MAXIMO_RECARGA", "50000.0"))

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-me-in-production")
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "24"))
# Sesión del personal (validador chofer/admin): dura una jornada laboral
JWT_EXPIRATION_HOURS_CHOFER = int(os.getenv("JWT_EXPIRATION_HOURS_CHOFER", "10"))

# Vigencia del enlace/token de verificación de email
VERIFICACION_EXPIRA_HORAS = int(os.getenv("VERIFICACION_EXPIRA_HORAS", "1"))

# === SISTEMA DE TARIFAS POR RUTA ===
# Tarifa total del viaje completo Chillán→Yungay (una sola variable)
TARIFA_TOTAL_RUTA = float(os.getenv("TARIFA_TOTAL_RUTA", "4800.0"))
# Distancia real de la ruta según Google Maps (informe usa68,1 km)
KM_TOTALES_RUTA = float(os.getenv("KM_TOTALES_RUTA", "68.1"))
# Distancia en unidades de la matriz de nodos:114 urbanos×0.125 +65 abiertos×1
# (rango completo1..180) =79.25 — se calibra a la real con ESCALA.
KM_MATRIZ_NODOS = 79.25
ESCALA = KM_TOTALES_RUTA / KM_MATRIZ_NODOS  # ≈0.859306

# Precios derivados (se calculan automáticamente)
PRECIO_POR_KM = TARIFA_TOTAL_RUTA / KM_TOTALES_RUTA
PRECIO_NODO_ABIERTO = PRECIO_POR_KM  # nodo de 1km en ruta abierta
PRECIO_NODO_CIUDAD = PRECIO_POR_KM / 8  # nodo de 125m en ciudad/pueblo

# Tarifa mínima (tarifario Buses Rayen: mínima $2.000 hasta 10 km)
TARIFA_MINIMA = float(os.getenv("TARIFA_MINIMA", "2000.0"))
# Tramo inicial cubierto por la mínima; después el precio crece por km
# hasta alcanzar la tarifa de ruta completa en KM_TOTALES_RUTA.
# (4800 - 2000) / (82.5 - 10) = 38.6207... por km
TARIFA_KM_INICIAL = float(os.getenv("TARIFA_KM_INICIAL", "10.0"))
TARIFA_KM_POSTERIOR = (TARIFA_TOTAL_RUTA - TARIFA_MINIMA) / (KM_TOTALES_RUTA - TARIFA_KM_INICIAL)

# Tope máximo de deuda acumulada (saldo negativo) antes de suspender abordajes
LIMITE_DEUDA = float(os.getenv("LIMITE_DEUDA", "12000.0"))


# Nodos 1/180 (y fuera de rango) nunca generan extra de tarifa.
def es_terminal(nodo_id: int) -> bool:
    return nodo_id <= 1 or nodo_id >= 180


# Redondea a 3 decimales y luego techo → monto cobrado en pesos enteros.
# Ej: 1.45→2, 1.5→2, 800.0→800, 2036.3636→2037, 2.0001→2.
def a_enteros(x) -> int:
    import math
    return math.ceil(round(float(x), 3))


# Para backward compatibility con código existente
PRECIO_TRAMO = PRECIO_NODO_CIUDAD  # alias para código que usa PRECIO_TRAMO
UMBRAL_TRAMOS_MINIMOS = int(os.getenv("UMBRAL_TRAMOS_MINIMOS", "10"))

# Punto medio de la ruta (para determinar dirección IDA/VUELTA)
# Con 180 nodos: nodo 90 es el punto medio (180/2=90)
# Si tramo_actual <= PUNTO_MEDIO → IDA (Chillán→Yungay)
# Si tramo_actual > PUNTO_MEDIO → VUELTA (Yungay→Chillán)
PUNTO_MEDIO_RUTA = int(os.getenv("PUNTO_MEDIO_RUTA", "90"))

# Firma HMAC-SHA256 para QRs
QR_HMAC_SECRET = os.getenv("QR_HMAC_SECRET", "94adc3ae1db58faf4ef60e2f7b7617c1025d112861594ece6516b4889f51d094")
QR_EXPIRATION_SECONDS = int(os.getenv("QR_EXPIRATION_SECONDS", "300"))

# CORS — orígenes permitidos (separados por coma en .env)
_cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:5000,http://localhost:8080")
CORS_ORIGINS = [o.strip() for o in _cors_raw.split(",") if o.strip()]

# Zonas de referencia para reportes — alineadas con tipos reales de checkpoints
# (115 ciudad / 65 abierto en data/bipway.db, no con el rango viejo 37–115)
# Chillán 1–36 ciudad · Ruta abierta 37–83 abierto · Pemuco 84–146 ciudad
# Ruta abierta 147–164 abierto · Yungay 165–180 ciudad
ZONAS_REFERENCIA = [
    {"nombre": "Chillán", "inicio": 1, "fin": 36, "tipo": "ciudad", "espaciado": "125m"},
    {"nombre": "Ruta abierta 1", "inicio": 37, "fin": 83, "tipo": "abierto", "espaciado": "1km"},
    {"nombre": "Pemuco", "inicio": 84, "fin": 146, "tipo": "ciudad", "espaciado": "125m"},
    {"nombre": "Ruta abierta 2", "inicio": 147, "fin": 164, "tipo": "abierto", "espaciado": "1km"},
    {"nombre": "Yungay", "inicio": 165, "fin": 180, "tipo": "ciudad", "espaciado": "125m"},
]
