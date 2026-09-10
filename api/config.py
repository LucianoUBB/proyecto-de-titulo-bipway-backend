import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

FINTOC_SECRET_KEY = os.getenv("FINTOC_SECRET_KEY", "")
FINTOC_WEBHOOK_SECRET = os.getenv("FINTOC_WEBHOOK_SECRET", "")
FINTOC_API_URL = os.getenv("FINTOC_API_URL", "https://api.fintoc.com/v1")

DATABASE_PATH = str(BASE_DIR / os.getenv("DATABASE_PATH", "bipway.db"))

SALDO_MINIMO_RECARGA = float(os.getenv("SALDO_MINIMO_RECARGA", "1000.0"))
SALDO_MAXIMO_RECARGA = float(os.getenv("SALDO_MAXIMO_RECARGA", "100000.0"))

JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-me-in-production")
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "24"))

PRECIO_TRAMO = float(os.getenv("PRECIO_TRAMO", "3.14"))
TARIFA_MINIMA = float(os.getenv("TARIFA_MINIMA", "800.0"))
UMBRAL_TRAMOS_MINIMOS = int(os.getenv("UMBRAL_TRAMOS_MINIMOS", "255"))
METROS_POR_TRAMO = float(os.getenv("METROS_POR_TRAMO", "100.0"))

# Firma HMAC-SHA256 para QRs
QR_HMAC_SECRET = os.getenv("QR_HMAC_SECRET", "bipway-dev-secret-change-in-production")
QR_EXPIRATION_SECONDS = int(os.getenv("QR_EXPIRATION_SECONDS", "60"))

# Zonas de referencia para reportes (no afectan calculo de tarifa)
ZONAS_REFERENCIA = [
    {"nombre": "Chillán", "inicio": 1, "fin": 100, "tipo": "terminal_origen"},
    {"nombre": "Quilmo", "inicio": 101, "fin": 300, "tipo": "parada"},
    {"nombre": "Quiriquina", "inicio": 301, "fin": 600, "tipo": "parada"},
    {"nombre": "Pemuco", "inicio": 601, "fin": 1000, "tipo": "parada"},
    {"nombre": "Yungay", "inicio": 1001, "fin": 1529, "tipo": "terminal_destino"},
]
