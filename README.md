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
- **JWT** — Autenticación por tokens (24h pasajeros / 10h chofer, configurable)
- **bcrypt** — Hashing de contraseñas
- **Flask-Limiter** — Rate limiting
- **fpdf2** — Generación de reportes PDF
- **pyscard** — Comunicación con lector NFC ACR1552U IV (soporta HCE via CCID + USB OTG)

## Novedades 1.1.0

- **Sesión de jornada para el chofer**: token del validador dura 10h (`JWT_EXPIRATION_HOURS_CHOFER`, configurable) — al expirar, el chofer debe iniciar sesión a la nueva jornada. Pasajeros siguen en 24h.
- **Mensajes de logout exactos**: "Sesión iniciada en otro dispositivo" solo cuando otro login reemplazó la sesión; "Tu sesión expiró" cuando el token venció. Redirect al login siempre en 401.
- **Diagnóstico AUTH_401**: cada 401 queda en log con código (`token_expirado` / `token_invalido` / `sesion_reemplazada`), RUT y path.
- **Hardening SQLi en reportes**: fechas y años de querystring validados (formato AAAA-MM-DD / AAAA + calendario real) → 400 si no cumplen.
- **Pentest SQL Injection**: auditoría de ~197 consultas + 8 técnicas de ataque mitigadas (ver `test_unitarios/test_sqli_pentest.py`).
- **Suite completa**: 259 tests backend en verde.

## Sistema de deudas

- **Checkout con saldo 0**: El sistema permite checkout sin saldo suficiente, creando una deuda.
- **Contador de deudas**: Cada usuario tiene un contador que incrementa al crear deuda y se reduce al pagar.
- **Bloqueo tras 3 deudas**: Usuarios con 3+ deudas no pueden iniciar sesión.
- **Lista de baneados descargable**: Endpoint `GET /tablet/usuarios-baneados` retorna IDs de usuarios baneados.
- **Lógica de pago**: Pago total → contador a 0. Pago parcial → contador baja en 1.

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
FINTOC_PUBLIC_URL=https://parra.chillan.ubiobio.cl/inter-ruta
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
│   ├── nfc_reader.py          # Lector NFC ACR1552U IV (pyusb + CCID)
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
| POST | `/api/login/pasajero` | Login frontend (solo tabla usuarios) | No | 10/min |
| POST | `/api/login/chofer` | Login validador (solo tabla personal) | No | 10/min |
| POST | `/api/login` | Login legacy (backward compatible) | No | 10/min |
| POST | `/api/registro` | Registrar pasajero | No | 5/min |
| GET | `/api/usuario/<rut>` | Obtener datos de usuario | JWT | — |
| PUT | `/api/usuario/password` | Cambiar contraseña | JWT | 5/min |

### Saldo y recargas

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/saldo` | Consultar saldo | JWT | — |
| POST | `/api/recarga/iniciar` | Recarga vía Fintoc (Checkout Session v2 hosted) | JWT | 3/min |
| POST | `/api/recarga/test` | Recarga de test (solo admin) | JWT + Admin | 10/min |
| GET | `/api/recarga/verificar/<id>` | Verificar/sincronizar estado (id = session `cs_...`) | JWT | — |
| GET | `/api/recarga/retorno` | Retorno HTML del checkout hosted de Fintoc | Público | — |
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
| POST | `/api/nfc/read` | Procesar lectura NFC del ACR1552U IV (auto-detecta subida/bajada) | JWT | 30/min |
| POST | `/api/simular/subida` | Crear viaje simulado (sin GPS real) | JWT | 5/min |
| POST | `/api/simular/bajada` | Registrar bajada simulada (tramo directo) | JWT | 5/min |

### Chofer y jornadas

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/chofer/jornada/iniciar` | Iniciar jornada del chofer (`direccion` opcional: IDA/VUELTA, default IDA) | JWT (chofer) | — |
| POST | `/api/chofer/jornada/cerrar` | Cerrar jornada | JWT (chofer) | — |
| GET | `/api/chofer/jornada/actual` | Estado de la jornada actual | JWT (chofer) | — |
| POST | `/api/chofer/presencia` | Heartbeat: marca al chofer en línea para el panel admin | JWT (chofer) | — |
| POST | `/api/chofer/pago-efectivo` | Pago de deuda en efectivo | JWT (chofer) | 10/min |

### Tablet (validador / frontend)

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/tablet/buses` | Listar buses disponibles | JWT (chofer) | — |
| POST | `/api/tablet/qr/generar` | Generar token QR | JWT (chofer) | — |
| POST | `/api/tablet/qr/validar` | Validar token QR | JWT | — |
| GET | `/api/tablet/actividad` | Verificar actividad reciente de un bus | JWT | — |
| POST | `/api/tablet/direccion` | Seleccionar dirección | JWT (chofer) | — |
| POST | `/api/tablet/iniciar-jornada` | Iniciar jornada (**persiste en BD** + estado_tablet) | JWT (chofer) | — |
| POST | `/api/tablet/cerrar-jornada` | Cerrar jornada (**cierra en BD** + estado_tablet) | JWT (chofer) | — |

### Sync offline, reportes y admin

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/sync/subir` | Sincronizar subidas offline | JWT | 30/min |
| POST | `/api/sync/bajar` | Sincronizar bajas offline | JWT | 30/min |
| POST | `/api/webhook/fintoc` | Webhook de Fintoc | HMAC | — |
| POST | `/api/admin/chofer` | Crear chofer | JWT + Admin | 10/min |
| GET | `/api/admin/choferes` | Listar choferes | JWT + Admin | — |
| GET | `/api/admin/personal` | Listar personal + jornada activa (patente, ruta, sentido, presencia) | JWT + Admin | — |
| POST | `/api/admin/personal` | Crear personal | JWT + Admin | 10/min |
| PUT | `/api/admin/personal/<rut>` | Actualizar personal | JWT + Admin | 10/min |
| DELETE | `/api/admin/personal/<rut>` | Eliminar personal | JWT + Admin | — |
| POST | `/api/admin/limpieza` | Ejecutar limpieza general | JWT + Admin | — |
| POST | `/api/admin/recargas/reintentar` | Reintentar recargas pendientes | JWT + Admin | — |
| GET | `/api/rutas` | Listar rutas | JWT | — |
| GET | `/api/usuario/estadisticas` | Estadísticas del usuario | JWT | — |
| GET | `/api/usuario/deuda` | Verificar deuda | JWT | — |

### Verificación de email y suspensión de cuenta

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/verificar-email/<token>` | Verificar correo (link en email) | No | — |
| POST | `/api/reenviar-verificacion` | Reenviar enlace de verificación | No | 3/min |
| GET | `/api/estado-verificacion/<email>` | Verificar si correo está verificado | No | — |
| POST | `/api/cuenta/suspender` | Suspender cuenta propia | JWT | — |
| GET | `/api/cuenta/reactivar/<token>` | Reactivar cuenta (link en email) | No | — |

Documentación completa de endpoints en `docs/GUIA_ENDPOINTS_COMPLETA.txt`.

## Credenciales de prueba

| Rol | RUT | Password | Origen |
|-----|-----|----------|--------|
| Admin | 00.000.000-0 | admin123 | Fixture INSERT (login no exige política) |
| Pasajero | 11.111.111-1 | test123 | Fixture INSERT (login no exige política) |
| Chofer | 99.999.999-9 | chofer123 | Fixture INSERT (login no exige política) |

**Crear/editar cuentas por API o UI exige password fuerte** (min 6, 1 mayúscula, 1 minúscula, 1 número, 1 especial). Ejemplo válido: `Test123*`.

## Tests

```bash
cd backend/test_unitarios

# Menú interactivo (recomendado)
python ejecutar_todos.py

# CLI directo (sin menú)
python ejecutar_todos.py auth viajes
python ejecutar_todos.py --coverage
python ejecutar_todos.py --file test_auth.py
python ejecutar_todos.py --test "test_unitarios/test_auth.py::TestRegistro::test_registro_ok"

# pytest directo (desde backend/)
cd ..
python -m pytest test_unitarios/ -v --tb=long
python -m pytest "test_unitarios/test_auth.py::TestRegistro::test_registro_ok" -v --tb=long
python -m pytest test_unitarios/ -v --cov=api --cov-report=term-missing

# Evidencias de tesis (12 tests: cobro por tramos + webhook Fintoc)
cd test_unitarios
python test_tesis_evidencias.py

# Tests NFC (requiere hardware ACR1552U)
cd ../test_nfc
python ejecutar_nfc.py
```

### Menú del runner (`ejecutar_todos.py`)

| Opción | Qué corre |
|--------|-----------|
| 1 | Suite completa |
| 2–8 | Subconjuntos (auth, usuario, admin, viajes, jornada/tablet, recaudación/deudas, tesis) |
| 9 | Suite + cobertura % de `api/` |
| 10 | Un archivo |
| 11 | Un test puntual |

Reportes: `backend/pruebas/RESUMEN_TESTS.txt`, `pytest_*.txt`, `cobertura_*.json`, `cobertura_html/`.

### Debug en VSCode

1. Abrir carpeta `backend/` en VSCode.
2. Extensión **Python** (Microsoft) + **Pylance**.
3. **Test Explorer** (icono de tests) → click en test → **Debug Test**.
4. Breakpoint en `api/routes.py` (`_password_es_fuerte`) o en el test.
5. Extensión **Coverage Gutters** para % por línea en el editor.

### Archivos excluidos de la suite

Las suites históricas que pytest no ejecutaba (`legacy_completo.py`, monolítica deprecada, y
`integracion_endpoints.py`, script contra servidor vivo) fueron **retiradas del repositorio** con
respaldo en el historial del usuario. El runner oficial de la suite viva (258 pruebas) es
`test_unitarios/ejecutar_todos.py`.

### Pruebas de evidencia de tesis

`test_tesis_evidencias.py` contiene 12 tests unitarios como evidencia formal:

- **Cobro por tramos** (7 tests): Calculo de tarifa con patron AAA
- **Webhook Fintoc** (4 tests): Procesamiento de pagos con unittest.mock
- **Integracion** (1 test): Flujo completo registro -> recarga -> verificacion

Documento tecnico: `docs/EVIDENCIAS_PRUEBAS_UNITARIAS_TESIS_2026-09-17.txt`

## Modelo de datos

El backend usa SQLite con las siguientes tablas principales:

- **usuarios** — Pasajeros y admins (RUT, nombre, password_hash, activo, verificado)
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
- **checkpoints** — 180 puntos GPS de la ruta (115 ciudad + 65 ruta abierta)
- **estadisticas_usuario** — Viajes y tramos acumulados por usuario
- **auditoria** — Log de acciones del sistema

## Tarifas

| Parámetro | Valor | Descripción |
|-----------|-------|-------------|
| `TARIFA_TOTAL_RUTA` | $4,800 CLP | Tarifa total viaje completo (variable única) |
| `PRECIO_NODO_CIUDAD` | $7.27 CLP | Costo por nodo ciudad (125m) |
| `PRECIO_NODO_ABIERTO` | $58.18 CLP | Costo por nodo ruta abierta (1km) |
| `TARIFA_MINIMA` | $800 CLP | Cobro mínimo |
| `UMBRAL_TRAMOS_MINIMOS` | 10 | Umbral de nodos para mínima |
| `PUNTO_MEDIO_RUTA` | 90 | Nodo central IDA/VUELTA (~180 nodos totales) |

**Sistema de pricing diferenciado**: Los precios se derivan de `TARIFA_TOTAL_RUTA`:
- `PRECIO_POR_KM = TARIFA_TOTAL_RUTA / 82.5` → $58.18
- `PRECIO_NODO_ABIERTO = PRECIO_POR_KM`
- `PRECIO_NODO_CIUDAD = PRECIO_POR_KM / 8` → $7.27

**Precio dual**:
- Simulación (`calcular_tarifa_simulacion`): plana `nodos × $58.18`.
- Viaje real (`calcular_tarifa_diferenciada`): suma acumulada por tipo de nodo.
- Ambos: `max(total, TARIFA_MINIMA)`.

**Regla de extras de nodo** (0/1/1/2): el rango de nodos cobrados se expande
1 nodo hacia afuera por cada extremo del viaje que caiga en nodo suelto
(los terminales 1 y 180 no expanden). Cobro = tramos recorridos + 1 si la
subida es en suelto + 1 si la bajada es en suelto:
- Terminal→Terminal: +0 (viaje completo 1→180 = 179 nodos ≈ $4.610,91)
- Terminal→nodo: +1 · nodo→Terminal: +1 · nodo→nodo: +2
- Idéntico en ida y vuelta (depende solo del par de nodos).
Implementado en `calcular_tarifa_diferenciada` (helper `es_terminal` en
config.py), `simular_viajes.py` y el validador offline (`_obtenerTiposNodos`).

## Mecanismos de protección

### Duplicados
- **Transacciones**: `verificar_transaccion_duplicada()` detecta si el viaje ya fue cobrado.
- **Validador QR/NFC**: Detección de duplicados en cliente — mismo RUT dentro de 10 segundos se ignora.
- **Backend NFC**: El endpoint `nfc/read` verifica viaje activo para evitar cobros dobles.

### Cooldown
- **Validador QR**: 3 segundos de spinner + 2 segundos de resultado = 5 segundos totales.
- **Validador NFC**: Mismo cooldown aplicado en la pantalla informativa.
- **ACR1552U IV (nfc_reader.py)**: Cooldown configurable con `--cooldown` (default 5 segundos).

### Auto-detección subida/bajada
- El endpoint `nfc/read` y los endpoints `viaje/subida` y `viaje/bajada` verifican si el pasajero tiene viaje activo.
- Sin viaje activo → SUBIDA. Con viaje activo → BAJADA con cobro.
- Todos los endpoints aceptan `user_id_pasajero` (numérico) y lo resuelven a RUT internamente.

## Seguridad

- **JWT** — Autenticación por tokens (24h pasajeros / 10h chofer), usa user_id numérico (no expone RUT)
- **bcrypt** — Hashing de contraseñas (salt automático)
- **Verificación de email** — Token UUID4 con expiración 24h, email vía Gmail SMTP
- **Suspensión de cuenta** — Campo activo, reactivación por email con token 48h
- **Brute-force persistente** — Tabla `login_attempts` en SQLite, bloqueo tras 5 intentos (5 min), protección dual por RUT + IP
- **Login solo RUT** — Solo acepta formato chileno XX.XXX.XXX-X, sin login por email
- **Mensajes genéricos** — "Credenciales inválidas" para todos los errores de login (previene enumeración)
- **Password fuerte en creación/edición** — Mínimo 6 caracteres + 1 mayúscula + 1 minúscula + 1 número + 1 carácter especial. Validado en UI (Flutter) y backend (`_password_es_fuerte`) en registro, crear chofer/personal, cambiar contraseña y editar personal. Login NO exige política.
- **Rate limiting** — Flask-Limiter en endpoints sensibles
- **CORS** — Restringido a dominios específicos via `CORS_ORIGINS` en `.env`
- **SQLite WAL** — Modo Write-Ahead Logging para concurrencia
- **HMAC** — Firma de QRs con HMAC-SHA256 y timestamp UTC ISO 8601 (5 min expiración)
- **Admin check** — Endpoint de recarga/test restringido a administradores
- **debug=False** — Werkzeug debugger desactivado en producción
- **Swagger deshabilitado** — Solo accesible con `BIPWAY_TESTING=1` o `SWAGGER_ENABLED=true`
- **Credenciales en .env** — Variables de entorno para secrets (nunca hardcodeados)
- **Auditoría** — Todas las acciones críticas se registran en tabla `auditoria`
- **User ID numérico** — RUT solo se usa internamente en BD, no se expone en JWT ni responses

## Lector NFC ACR1552U IV

El backend incluye scripts para leer NFC del pasajero con el lector ACR1552U IV conectado por USB.

### NFC entre teléfonos Android (principal)
- El **Poco F7** (emisor/pasajero) emite HCE con datos BipWay.
- El **Poco M6** (validador/chofer) lee con el lector Kotlin nativo.
- La comunicación se realiza vía `IsoDep` y protocolo AID BipWay (`F0010203040506`).

### ACR1552U IV (fallback para tablets sin NFC)
- Funciona como fallback para tablets/baratos sin NFC integrado.
- Usa protocolo CCID via USB bulk transfer (10-byte headers).
- Soporta HCE de Android via Transparent Session (FF C2).
- Driver: ACS WHQL nativo (NO WinUSB/Zadig).

### Requisitos del ACR1552U IV
- ACR1552U IV conectado por USB
- `pip install pyusb libusb`
- Driver ACS WHQL instalado (o pyscard + PC/SC service para PC/SC API)

### Uso del ACR1552U IV
```bash
cd backend/api

# Verificar que el lector está detectado
python -c "from smartcard.System import readers; print(readers())"

# Ejecutar el lector NFC
python nfc_reader.py

# Con opciones personalizadas
python nfc_reader.py --bus-id 1 --ruta-id 1 --direccion IDA --cooldown 5
```

### Opciones del ACR1552U IV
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
podman-compose build
podman-compose up -d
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
cd ~/backendFinal
mkdir -p data logs

# Levantar
podman-compose build
podman-compose up -d

# Verificar
curl http://localhost:5000/docs/
```

La app queda visible en: `http://parra.chillan.ubiobio.cl:<puerto_asignado>`

> **Nota**: Los puertos se asignan por correo después de solicitar la cuenta. Usar SOLO los puertos asignados.

## Licencia

Proyecto de tesis — Universidad del Bío-Bío, 2026.
