# BipWay Backend

API REST para el sistema de gestión de pagos y recaudación del transporte interurbano Chillán–Yungay.

## Paradigma actual

El flujo de cobro sigue el paradigma **pasajero emite → validador lee → backend procesa**:

1. El **pasajero** genera QR o emite NFC (HCE) desde su app con su RUT.
2. El **validador** (tablet del chofer) lee el QR con la cámara frontal o el NFC con el lector Kotlin nativo.
3. El **backend** recibe el `rut_pasajero`, auto-detecta si es subida o bajada, calcula tarifa y procesa el cobro.

## Stack

- **Python 3.8+**
- **Flask 3+** — Micro-framework web
- **SQLite** — Base de datos embebida (modo WAL)
- **Fintoc API** — Pasarela de pagos (modo test)
- **JWT** — Autenticación por tokens (24h expiración)
- **bcrypt** — Hashing de contraseñas
- **Flask-Limiter** — Rate limiting
- **fpdf2** — Generación de reportes PDF
- **pyscard** — Comunicación con lector NFC ACR122U (limitado a tags físicos, NO soporta HCE)

## Requisitos previos

- Python 3.8 o superior
- pip

## Instalación

```bash
cd backend/api
pip install -r requirements.txt
```

## Configuración

1. Copiar el archivo de ejemplo y configurar las variables:

```bash
cp .env.example .env
```

2. Editar `.env` con tus credenciales:

```env
FINTOC_SECRET_KEY=sk_test_TU_KEY
FINTOC_WEBHOOK_SECRET=whsec_TU_SECRET
JWT_SECRET_KEY=tu_clave_secreta_larga
```

> **NUNCA** commitear el archivo `.env` a repositorios.

## Ejecución

```bash
cd backend/api
python app.py
```

El servidor arranca en `http://0.0.0.0:5000` con `debug=False`.

- **Swagger UI:** http://localhost:5000/docs
- **API Base:** http://localhost:5000/api

## Estructura del proyecto

```
backend/
├── api/
│   ├── app.py                 # Entry point, configuración Flask, CORS, Swagger
│   ├── config.py              # Variables de entorno y parámetros de tarifa
│   ├── auth.py                # Generación y validación de tokens JWT
│   ├── base_datos.py          # Capa de acceso a SQLite (CRUD completo)
│   ├── models.py              # Dataclasses: Usuario, Billetera, Viaje, etc.
│   ├── routes.py              # Endpoints: auth, usuarios, recargas, admin, nfc/read
│   ├── viajes_routes.py       # Endpoints: viajes (subida/bajada), jornadas, sync, simulación, actividad
│   ├── tablet_service.py      # Endpoints: tablet (QR, dirección, audit, buses)
│   ├── fintoc_service.py      # Integración con Fintoc API + stand-in retry
│   ├── reportes_routes.py     # Endpoints: reportes diarios JSON/PDF
│   ├── limiter_config.py      # Configuración de rate limiting
│   ├── nfc_reader.py          # Lector NFC ACR122U (pyscard, tags físicos)
│   ├── nfc_debug.py           # Debug de NFC
│   ├── nfc_full_debug.py      # Debug completo de NFC
│   ├── nfc_audit.py           # Auditoría NFC
│   ├── cargar_produccion.py   # Carga de datos de producción
│   ├── test_api.py            # Tests unitarios (pytest)
│   ├── test_endpoints.py      # Tests de integración (requiere servidor)
│   ├── simular_viajes.py      # Generador de datos de prueba
│   └── requirements.txt       # Dependencias Python
├── bipway.db                  # Base de datos SQLite (NO commitear)
├── docs/                      # Documentación del proyecto
├── logs/                      # Logs de ejecución
└── .env                       # Variables de entorno (NO commitear)
```

## Endpoints principales

### Autenticación y usuarios

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/login` | Iniciar sesión (RUT o email) | No | 10/min |
| POST | `/api/registro` | Registrar pasajero | No | 5/min |
| GET | `/api/usuario/<rut>` | Obtener datos de usuario | JWT | — |
| PUT | `/api/usuario/password` | Cambiar contraseña | JWT | 5/min |

### Saldo y recargas

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/saldo` | Consultar saldo | JWT | — |
| POST | `/api/recarga/iniciar` | Recarga vía Fintoc | JWT | 3/min |
| POST | `/api/recarga/test` | Recarga de test (solo admin) | JWT + Admin | 10/min |
| GET | `/api/recarga/verificar/<id>` | Verificar estado de pago | JWT | — |
| GET | `/api/recarga/historial` | Historial de recargas | JWT | — |
| GET | `/api/recarga/pendientes` | Recargas pendientes (stand-in) | JWT | — |
| POST | `/api/recarga/cancelar/<id>` | Cancelar recarga pendiente | JWT | — |

### Viajes (nuevo paradigma: el validador envía `rut_pasajero`)

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/viaje/subida` | Registrar subida (acepta `rut_pasajero`) | JWT | 5/min |
| POST | `/api/viaje/bajada` | Registrar bajada (acepta `rut_pasajero`) | JWT | 5/min |
| GET | `/api/viaje/activo` | Ver viaje activo del usuario autenticado | JWT | — |
| GET | `/api/viaje/activo/<rut>` | Verificar viaje activo de un pasajero (validador) | JWT | — |
| POST | `/api/viaje/paso-nodo` | Incrementar contador de nodos | JWT | 60/min |
| POST | `/api/viaje/paso-nodo-batch` | Registrar nodos para todos los viajes de un bus | JWT | 30/min |
| GET | `/api/viaje/historial` | Historial de viajes | JWT | — |
| POST | `/api/viaje/cerrar-terminal` | Cerrar viajes al llegar al terminal | JWT (chofer) | — |
| POST | `/api/viaje/autocierre` | Cerrar viajes por timeout (solo admin) | JWT + Admin | — |

### NFC y simulación

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/nfc/read` | Procesar lectura NFC del ACR122U (auto-detecta subida/bajada) | JWT | 30/min |
| POST | `/api/simular/subida` | Crear viaje simulado (sin GPS real) | JWT | 5/min |
| POST | `/api/simular/bajada` | Registrar bajada simulada (tramo directo) | JWT | 5/min |

### Chofer y jornadas

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/chofer/jornada/iniciar` | Iniciar jornada del chofer | JWT (chofer) | — |
| POST | `/api/chofer/jornada/cerrar` | Cerrar jornada | JWT (chofer) | — |
| GET | `/api/chofer/jornada/actual` | Estado de la jornada actual | JWT (chofer) | — |
| POST | `/api/chofer/pago-efectivo` | Pago de deuda en efectivo | JWT (chofer) | 10/min |

### Tablet (validador)

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/tablet/buses` | Listar buses disponibles | JWT (chofer) | — |
| POST | `/api/tablet/qr/generar` | Generar token QR | JWT (chofer) | — |
| POST | `/api/tablet/qr/validar` | Validar token QR | JWT | — |
| GET | `/api/tablet/actividad` | Verificar actividad reciente de un bus | JWT | — |
| POST | `/api/tablet/direccion` | Seleccionar dirección | JWT (chofer) | — |

### Sync offline, reportes y admin

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/sync/subir` | Sincronizar subidas offline | JWT | 30/min |
| POST | `/api/sync/bajar` | Sincronizar bajas offline | JWT | 30/min |
| POST | `/api/webhook/fintoc` | Webhook de Fintoc | HMAC | — |
| POST | `/api/admin/chofer` | Crear chofer | JWT + Admin | 10/min |
| GET | `/api/admin/choferes` | Listar choferes | JWT + Admin | — |
| POST | `/api/admin/limpieza` | Ejecutar limpieza general | JWT + Admin | — |
| POST | `/api/admin/recargas/reintentar` | Reintentar recargas pendientes | JWT + Admin | — |
| GET | `/api/rutas` | Listar rutas | JWT | — |
| GET | `/api/usuario/estadisticas` | Estadísticas del usuario | JWT | — |
| GET | `/api/usuario/deuda` | Verificar deuda | JWT | — |

Documentación completa de endpoints en `docs/GUIA_ENDPOINTS_COMPLETA.txt`.

## Credenciales de prueba

| Rol | RUT | Password |
|-----|-----|----------|
| Admin | 00.000.000-0 | admin123 |
| Pasajero | 11.111.111-1 | test123 |
| Chofer | 99.999.999-9 | test123 |

## Tests

```bash
cd backend/api

# Tests unitarios
python -m pytest test_api.py -v

# Tests de integración (requiere servidor corriendo)
python test_endpoints.py

# Generar datos de prueba
python simular_viajes.py
```

## Modelo de datos

El backend usa SQLite con las siguientes tablas principales:

- **usuarios** — Pasajeros y admins (RUT, nombre, password_hash, activo)
- **billetera** — Saldo 1:1 con usuarios
- **personal** — Choferes (tabla separada de usuarios, con rol)
- **buses** — Flota de vehículos
- **rutas** — Rutas de transporte (Chillán–Yungay, etc.)
- **recorrido** — Asociación bus-ruta
- **viajes** — Registro de subida/bajada con nodos_recorridos, rut_usuario, estado
- **tarifa** — Costo calculado por viaje
- **transaccion** — Movimientos financieros (con deduplicación)
- **recarga** — Historial de recargas
- **jornadas** — Turnos de choferes
- **checkpoints** — 1529 puntos GPS de la ruta
- **estadisticas_usuario** — Viajes y tramos acumulados por usuario
- **auditoria** — Log de acciones del sistema

## Tarifas

| Parámetro | Valor | Descripción |
|-----------|-------|-------------|
| `PRECIO_TRAMO` | $3.14 CLP | Costo por nodo recorrido |
| `TARIFA_MINIMA` | $800 CLP | Cobro mínimo |
| `UMBRAL_TRAMOS_MINIMOS` | 255 | Nodos mínimos para tarifa proporcional |
| `TARIFA_MAXIMA` | ~$4,800 CLP | Viaje completo Chillán–Yungay (1529 × $3.14) |

## Mecanismos de protección

### Duplicados
- **Transacciones**: `verificar_transaccion_duplicada()` detecta si el viaje ya fue cobrado.
- **Validador QR/NFC**: Detección de duplicados en cliente — mismo RUT dentro de 10 segundos se ignora.
- **Backend NFC**: El endpoint `nfc/read` verifica viaje activo para evitar cobros dobles.

### Cooldown
- **Validador QR**: 3 segundos de spinner + 2 segundos de resultado = 5 segundos totales.
- **Validador NFC**: Mismo cooldown aplicado en la pantalla informativa.
- **ACR122U (nfc_reader.py)**: Cooldown configurable con `--cooldown` (default 5 segundos).

### Auto-detección subida/bajada
- El endpoint `nfc/read` y los endpoints `viaje/subida` y `viaje/bajada` verifican si el pasajero tiene viaje activo.
- Sin viaje activo → SUBIDA. Con viaje activo → BAJADA con cobro.

## Seguridad

- **JWT** — Autenticación por tokens con expiración de 24h
- **bcrypt** — Hashing de contraseñas (salt automático)
- **Rate limiting** — Flask-Limiter en endpoints sensibles
- **CORS** — Restringido a métodos GET, POST, PUT con headers Authorization/Content-Type
- **SQLite WAL** — Modo Write-Ahead Logging para concurrencia
- **HMAC** — Firma de webhooks de Fintoc verificada con `verificar_firma()`
- **Admin check** — Endpoint de recarga/test restringido a administradores (`recarga_test` requiere `requiere_auth`)
- **debug=False** — Werkzeug debugger desactivado en producción
- **Auditoría** — Todas las acciones críticas se registran en tabla `auditoria`

## Lector NFC ACR122U

El backend incluye un script para leer NFC del pasajero con el lector ACR122U conectado por USB.

### Limitación conocida — ACR122U NO funciona con HCE

El ACR122U **NO funciona con HCE de Android** (Host Card Emulation — emulación de tag NFC por teléfono). Solo lee tags NFC físicos (stickers, tarjetas con chip).

**NFC entre teléfonos Android:**
- El **Poco F7** (emisor/pasajero) emite HCE con datos BipWay.
- El **Poco M6** (validador/chofer) lee con el lector Kotlin nativo (no ACR122U).
- La comunicación se realiza vía `IsoDep` y protocolo AID BipWay (`F0010203040506`).

Para NFC entre teléfonos, usar el flujo de la app validador Flutter con el lector Kotlin nativo.

### Requisitos del ACR122U
- ACR122U conectado por USB
- `pip install pyscard requests`
- Smart Card service activo: `net start SCardSvr` (Windows)

### Uso del ACR122U
```bash
cd backend/api

# Verificar que el lector está detectado
python -c "from smartcard.System import readers; print(readers())"

# Ejecutar el lector NFC
python nfc_reader.py

# Con opciones personalizadas
python nfc_reader.py --bus-id 1 --ruta-id 1 --direccion IDA --cooldown 5
```

### Opciones del ACR122U
| Opción | Default | Descripción |
|--------|---------|-------------|
| `--bus-id` | 1 | ID del bus |
| `--ruta-id` | 1 | ID de la ruta |
| `--direccion` | IDA | Dirección (IDA/VUELTA) |
| `--api-url` | http://localhost:5000/api | URL del backend |
| `--cooldown` | 5 | Segundos entre lecturas |

## Despliegue con Docker/Podman

### Local

```bash
cd backend
docker-compose up -d --build
# Verificar
curl http://localhost:5000/docs/
```

### Servidor universitario (parra.chillan.ubiobio.cl)

Cuenta: `podman-tesistas`. Guía completa en `DEPLOY.md`.

```bash
# Subir archivos por SFTP (WinSCP o FileZilla)
# Host: parra.chillan.ubiobio.cl | User: podman-tesistas | Puerto: 22

# Conectarse por SSH
ssh -p 22 podman-tesistas@parra.chillan.ubiobio.cl
cd ~/bipway-backend
mkdir -p data logs

# Levantar
podman-compose up -d --build

# Verificar
curl http://localhost:5000/docs/
```

La app queda visible en: `http://parra.chillan.ubiobio.cl:<puerto_asignado>`

> **Nota**: Los puertos se asignan por correo después de solicitar la cuenta. Usar SOLO los puertos asignados.

## Licencia

Proyecto de tesis — Universidad del Bío-Bío, 2026.
