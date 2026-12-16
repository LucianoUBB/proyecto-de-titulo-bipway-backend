# BipWay Backend

API REST para el sistema de gestión de pagos y recaudación del transporte interurbano Chillán–Yungay.

## Paradigma actual

El flujo de cobro sigue el paradigma **pasajero emite → validador lee → backend procesa**:

1. El **pasajero** genera un código QR firmado desde su app con su RUT.
2. El **validador** (tablet del chofer) lee el QR con la cámara frontal.
3. El **backend** recibe la lectura, auto-detecta si es subida o bajada, calcula la tarifa y procesa el cobro.

## Stack

- **Python 3.8+**
- **Flask 3+** — Micro-framework web
- **PostgreSQL** — Base de datos en servidor (contenedor `db` vía Podman/Docker); las apps móviles usan SQLite local (sqflite) para operar sin red
- **Fintoc API** — Pasarela de pagos (modo test)
- **JWT** — Autenticación por tokens (24h pasajeros / 10h chofer, configurable)
- **bcrypt** — Hashing de contraseñas
- **Flask-Limiter** — Rate limiting
- **fpdf2** — Generación de reportes PDF

## Novedades 1.2.0

- **Recalibración de tarifa**: mínimo $2.000 hasta 10 km y ruta completa $4.800 (68,1 km), con factor de conversión de la matriz de nodos (0,8593).
- **Suite de evidencia de tesis**: reportes con entrada/esperado/obtenido por prueba (`backend/pruebas/pytest_*.txt`).
- **Purga NFC**: eliminado todo el código NFC del backend; el cobro es solo QR firmado.
- **Reorganización de `api/`**: carpetas `datos/`, `rutas/` y `servicios/` con blueprints modulares.

## Novedades 1.1.0

- **Sesión de jornada para el chofer**: token del validador dura 10h (`JWT_EXPIRATION_HOURS_CHOFER`, configurable) — al expirar, el chofer debe iniciar sesión a la nueva jornada. Pasajeros siguen en 24h.
- **Mensajes de logout exactos**: "Sesión iniciada en otro dispositivo" solo cuando otro login reemplazó la sesión; "Tu sesión expiró" cuando el token venció. Redirect al login siempre en 401.
- **Diagnóstico AUTH_401**: cada 401 queda en log con código (`token_expirado` / `token_invalido` / `sesion_reemplazada`), RUT y path.
- **Hardening SQLi en reportes**: fechas y años de querystring validados (formato AAAA-MM-DD / AAAA + calendario real) → 400 si no cumplen.
- **Pentest SQL Injection**: auditoría de ~197 consultas +8 técnicas de ataque mitigadas (ver `test_unitarios/test_sqli_pentest.py`).
- **Suite completa**: 271 tests backend en verde.

## Sistema de deudas

- **Checkout con saldo 0**: El sistema permite checkout sin saldo suficiente, creando una deuda.
- **Contador de deudas**: Cada usuario tiene un contador que incrementa al crear deuda y se reduce al pagar.
- **Bloqueo tras3 deudas**: Usuarios con3+ deudas no pueden iniciar sesión.
- **Lista de baneados descargable**: Endpoint `GET /tablet/usuarios-baneados` retorna IDs de usuarios baneados.
- **Lógica de pago**: Pago total → contador a0. Pago parcial → contador baja en1.

## Requisitos previos

- Python3.8 o superior
- pip
- PostgreSQL (local) o Podman/Docker (para el contenedor `db` del compose)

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
DATABASE_URL=postgresql://postgres:TU_CLAVE@localhost:5432/bipway
QR_HMAC_SECRET=valor_identico_al_compilado_en_las_apps
```

> **NUNCA** commitear el archivo `.env` a repositorios.

## Base de datos (PostgreSQL)

```bash
# Opción A: contenedor (desde la raíz del backend)
podman-compose up -d db
podman-compose exec -T db psql -U postgres -d bipway < migrar_fechas.sql

# Opción B: PostgreSQL instalado localmente
createdb bipway
psql -U postgres -d bipway -f migrar_fechas.sql
```

## Sembrar datos de la ruta

```bash
# Desde la raíz del backend/
python api/servicios/cargar_produccion.py   # crea admin, carga los180 nodos desde prototipo_dart/, buses y choferes
```

## Ejecución

```bash
cd backend/api
python app.py
```

El servidor arranca en `http://0.0.0.0:5000` con `debug=False`.

- **Swagger UI:** http://localhost:5000/docs (requiere `SWAGGER_ENABLED=true` o `BIPWAY_TESTING=1` en `.env`)
- **API Base:** http://localhost:5000/api

## Estructura del proyecto

```
backend/
├── api/
│   ├── app.py                 # Entry point, configuración Flask, CORS, Swagger
│   ├── config.py              # Variables de entorno, tarifa y constantes de ruta
│   ├── auth.py                # Generación y validación de tokens JWT
│   ├── models.py              # Dataclasses: Usuario, Billetera, Viaje, etc.
│   ├── requirements.txt       # Dependencias Python
│   ├── datos/                 # Capa de acceso a datos (mixins sobre PostgreSQL)
│   ├── rutas/                 # Blueprints: viajes, reportes, auth, usuarios, recargas, admin
│   └── servicios/             # tablet, fintoc, email, limiter, patente, simular, cargar
├── prototipo_dart/
│   └── lib/nodos_data_chillan_yungay.dart   #180 checkpoints de la ruta (datos)
├── test_unitarios/            # Suite pytest (271 tests)
│   └── ejecutar_todos.py      # Runner interactivo
├── migrar_fechas.sql          # Migración de columnas de fecha
├── docker-compose.yml         # Servicios: app + db (PostgreSQL)
├── Dockerfile
├── .env.example               # Plantilla de variables de entorno
└── .env                       # Variables reales (NO commitear)
```

## Endpoints principales

### Autenticación y usuarios

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/login/pasajero` | Login frontend (solo tabla usuarios) | No | 10/min |
| POST | `/api/login/chofer` | Login validador (solo tabla personal) | No | 10/min |
| POST | `/api/logout` | Cerrar sesión (invalida session_id) | JWT | — |
| POST | `/api/registro` | Registrar pasajero | No | 5/min |
| POST | `/api/recuperar-password` | Solicitud de reset por correo | No | — |
| POST | `/api/restablecer-password` | Nueva contraseña con token | No | — |
| GET | `/api/usuario/<rut>` | Obtener datos de usuario | JWT | — |
| PUT | `/api/usuario/password` | Cambiar contraseña | JWT | 5/min |
| GET | `/api/usuario/perfil` | Perfil del usuario autenticado | JWT | — |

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

### Viajes (el validador envía `rut_pasajero` o `user_id_pasajero`)

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/viaje/subida` | Registrar subida | JWT | 5/min |
| POST | `/api/viaje/bajada` | Registrar bajada (cobra complemento) | JWT | 5/min |
| GET | `/api/viaje/activo/<identificador>` | Ver viaje activo por RUT o user_id | JWT | — |
| POST | `/api/viaje/paso-nodo` | Incrementar contador de nodos | JWT | 60/min |
| POST | `/api/viaje/paso-nodo-batch` | Registrar nodos para todos los viajes de un bus | JWT | 30/min |
| GET | `/api/viaje/historial` | Historial de viajes | JWT | — |
| POST | `/api/viaje/cerrar-terminal` | Cerrar viajes al llegar al terminal | JWT (chofer) | — |
| POST | `/api/viaje/autocierre` | Cerrar viajes por timeout (solo admin) | JWT + Admin | — |

### Simulación (demostración)

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/simular/subida` | Crear viaje simulado (sin GPS real) | JWT | 5/min |
| POST | `/api/simular/bajada` | Registrar bajada simulada (tramo directo) | JWT | 5/min |
| POST | `/api/simular/tarifa` | Estimación de tarifa con la fórmula real | JWT | — |

### Chofer y jornadas

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/chofer/jornada/iniciar` | Iniciar jornada del chofer (`direccion` opcional: IDA/VUELTA) | JWT (chofer) | — |
| POST | `/api/chofer/jornada/cerrar` | Cerrar jornada | JWT (chofer) | — |
| GET | `/api/chofer/jornada/actual` | Estado de la jornada actual | JWT (chofer) | — |
| POST | `/api/chofer/presencia` | Heartbeat: marca al chofer en línea para el panel admin | JWT (chofer) | — |
| POST | `/api/chofer/pago-efectivo` | Pago de deuda en efectivo | JWT (chofer) | 10/min |

### Tablet (validador / frontend)

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/tablet/buses` | Listar buses disponibles | JWT | — |
| GET | `/api/tablet/actividad` | Verificar actividad reciente de un bus | JWT | — |
| GET | `/api/tablet/datos-jornada` | Datos de la jornada para el panel | JWT | — |
| GET | `/api/tablet/ruta-version/<ruta_id>` | Versión de la ruta (control de cambios) | JWT | — |
| GET | `/api/tablet/usuarios-baneados` | Lista de usuarios con deuda excedida | JWT | — |
| POST | `/api/scan-notify` | Aviso de escaneo (canal auxiliar) | JWT | — |
| GET | `/api/scan-check/<rut>` | Estado del aviso de escaneo | JWT | — |

### Reportes

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| GET | `/api/reportes/diario` | Recaudación diaria (JSON) | JWT + Admin | — |
| GET | `/api/reportes/diario/pdf` | Reporte diario en PDF | JWT + Admin | — |
| GET | `/api/reportes/diario/bus` | Recaudación diaria por bus | JWT + Admin | — |
| GET | `/api/reportes/mensual/bus` | Recaudación mensual por bus | JWT + Admin | — |
| GET | `/api/reportes/anual/bus` | Recaudación anual por bus | JWT + Admin | — |
| GET | `/api/reportes/zonas` | Recaudación por zonas | JWT + Admin | — |

### Webhook y administración

| Método | Ruta | Descripción | Auth | Rate Limit |
|--------|------|-------------|------|------------|
| POST | `/api/webhook/fintoc` | Webhook de Fintoc (firma HMAC) | HMAC | — |
| POST | `/api/admin/chofer` | Crear chofer | JWT + Admin | 10/min |
| GET | `/api/admin/choferes` | Listar choferes | JWT + Admin | — |
| GET | `/api/admin/personal` | Listar personal + jornada activa | JWT + Admin | — |
| POST | `/api/admin/personal` | Crear personal | JWT + Admin | 10/min |
| PUT | `/api/admin/personal/<rut>` | Actualizar personal | JWT + Admin | 10/min |
| DELETE | `/api/admin/personal/<rut>` | Eliminar personal | JWT + Admin | — |
| GET/POST/PUT | `/api/admin/buses*` | Gestión de flota (crear, activar, desactivar) | JWT + Admin | — |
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

## Credenciales de prueba (fixtures de la suite)

| Rol | RUT | Password | Origen |
|-----|-----|----------|--------|
| Admin | 00.000.000-0 | Admin1234 | Fixture INSERT (login no exige política) |
| Pasajero | 11.111.111-1 | test123 | Fixture INSERT (login no exige política) |
| Chofer | 99.999.999-9 | chofer123 | Fixture INSERT (login no exige política) |

**Crear/editar cuentas por API o UI exige password fuerte** (min6,1 mayúscula,1 minúscula,1 número,1 especial). Ejemplo válido: `Test123*`.

## Tests

Requiere PostgreSQL con la base de pruebas disponible (las suites usan `DATABASE_URL` de `.env`).

```bash
# Desde backend/
python -m pytest test_unitarios/ -q          # suite completa (271 tests)

# Runner interactivo (subconjuntos, cobertura, un test puntual)
cd test_unitarios
python ejecutar_todos.py

# Un archivo / un test
python ejecutar_todos.py --file test_auth.py
python ejecutar_todos.py --test "test_unitarios/test_auth.py::TestRegistro::test_registro_ok"
```

Reportes: `backend/pruebas/pytest_*.txt` (detalle entrada/esperado/obtenido por prueba), `RESUMEN_TESTS.txt`, `cobertura_*.json`.

### Pruebas de evidencia de tesis

`test_tesis_evidencias.py` contiene11 tests unitarios como evidencia formal:

- **Cobro por tramos** (5 tests): cálculo de tarifa con patrón AAA, incluida la ruta completa $4.800
- **Webhook Fintoc** (4 tests): procesamiento de pagos con unittest.mock
- **Integración** (1 test): recarga completa con saldo
- **Validación** (1 test): estimación de tarifa

## Modelo de datos

El backend usa **PostgreSQL** con las siguientes tablas principales:

- **usuarios** — Pasajeros y admins (RUT, nombre, password_hash, activo, verificado)
- **billetera** — Saldo1:1 con usuarios
- **personal** — Choferes (tabla separada de usuarios, con rol)
- **buses** — Flota de vehículos
- **rutas** — Rutas de transporte (Chillán–Yungay)
- **recorrido** — Asociación bus-ruta
- **checkpoints** —180 puntos GPS de la ruta (115 ciudad +65 ruta abierta)
- **viajes** — Registro de subida/bajada con nodos_recorridos, rut_usuario, estado
- **tarifa** — Costo calculado por viaje
- **transaccion** — Movimientos financieros (con deduplicación)
- **recarga** — Historial de recargas
- **jornadas** — Turnos de choferes
- **estadisticas_usuario** — Viajes y tramos acumulados por usuario
- **auditoria** — Log de acciones del sistema

## Tarifas

| Parámetro | Valor | Descripción |
|-----------|-------|-------------|
| `TARIFA_TOTAL_RUTA` | $4.800 CLP | Tarifa de la ruta completa Chillán–Yungay (68,1 km) |
| `TARIFA_MINIMA` | $2.000 CLP | Cobro mínimo hasta10 km (tarifario Buses Rayén) |
| `TARIFA_KM_INICIAL` |10 km | Tramo cubierto por la mínima |
| `TARIFA_KM_POSTERIOR` | ≈$48,19/km | ($4.800−$2.000)÷(68,1−10) |
| `KM_MATRIZ_NODOS` |79,25 | Suma de pesos de la matriz (114 urbanos×0,125 +65 abiertos×1) |
| `ESCALA` | ≈0,8593 |68,1 ÷79,25 — convierte unidades de matriz a km reales |
| `PUNTO_MEDIO_RUTA` |90 | Nodo central IDA/VUELTA (180 nodos totales) |

**Modelo**: la distancia del viaje = `(nodos_ciudad×0,125 + nodos_abierto×1) × ESCALA` km reales; si `d ≤10` → tarifa mínima, si `d >10` → `2.000 +(d−10)×48,19`, redondeado a pesos enteros con techo (`a_enteros`). Precios derivados por nodo: ruta abierta ≈$41,41 · urbano ≈$5,18.

**Regla de extras de nodo** (0/1/1/2): el rango de nodos cobrados se expande1 nodo hacia afuera por cada extremo del viaje que caiga en nodo suelto (los terminales1 y180 no expanden):
- Terminal→Terminal: +0 (viaje completo1→180 =179 nodos = $4.800)
- Terminal→nodo: +1 · nodo→Terminal: +1 · nodo→nodo: +2
- Idéntico en ida y vuelta (depende solo del par de nodos).

Implementado en `calcular_tarifa_diferenciada` (helper `es_terminal` en `config.py`), `simular_viajes.py` y el validador offline (`fare_calculator.dart`).

## Mecanismos de protección

### Duplicados
- **Transacciones**: `verificar_transaccion_duplicada()` detecta si el viaje ya fue cobrado.
- **Validador QR**: Detección de duplicados en cliente — mismo RUT dentro de10 segundos se ignora.
- **Bajada**: solo existe un viaje activo por pasajero; la bajada lo cierra definitivamente.

### Cooldown
- **Validador QR**:3 segundos de spinner +2 segundos de resultado =5 segundos totales.

### Auto-detección subida/bajada
- Los endpoints `viaje/subida` y `viaje/bajada` verifican si el pasajero tiene viaje activo.
- Sin viaje activo → SUBIDA. Con viaje activo → BAJADA con cobro.
- Todos los endpoints aceptan `user_id_pasajero` (numérico) y lo resuelven a RUT internamente.

## Seguridad

- **JWT** — Autenticación por tokens (24h pasajeros /10h chofer), con `session_id` para invalidación en logout
- **bcrypt** — Hashing de contraseñas (salt automático)
- **Verificación de email** — Token UUID4 con expiración24h, email vía Gmail SMTP
- **Suspensión de cuenta** — Campo activo, reactivación por email con token48h
- **Brute-force persistente** — Tabla `login_attempts` en la base de datos, bloqueo tras5 intentos (5 min), protección dual por RUT + IP
- **Login solo RUT** — Solo acepta formato chileno XX.XXX.XXX-X, sin login por email
- **Mensajes genéricos** — "Credenciales inválidas" para todos los errores de login (previene enumeración)
- **Password fuerte en creación/edición** — Mínimo6 caracteres +1 mayúscula +1 minúscula +1 número +1 carácter especial. Validado en UI (Flutter) y backend en registro, crear chofer/personal, cambiar contraseña y editar personal. Login NO exige política.
- **Rate limiting** — Flask-Limiter en endpoints sensibles
- **CORS** — Restringido a dominios específicos vía `CORS_ORIGINS` en `.env`
- **HMAC** — Firma de QRs con HMAC-SHA256 y timestamp UTC ISO8601 (5 min de expiración)
- **Admin check** — Endpoint de recarga/test restringido a administradores
- **debug=False** — Werkzeug debugger desactivado en producción
- **Swagger deshabilitado** — Solo accesible con `BIPWAY_TESTING=1` o `SWAGGER_ENABLED=true`
- **Credenciales en .env** — Variables de entorno para secrets (nunca hardcodeados)
- **Auditoría** — Todas las acciones críticas se registran en tabla `auditoria`
- **User ID numérico** — RUT solo se usa internamente en BD, no se expone en JWT ni responses

## Despliegue con Docker/Podman

### Local

```bash
cd backend
podman-compose build
podman-compose up -d
# Verificar (el compose publica el8010; el5000 es interno del contenedor)
curl http://localhost:8010/health
```

> La API queda en `http://localhost:8010` (mapeo `8010:5000`). Para Swagger: `SWAGGER_ENABLED=true` en `.env` y visitar `http://localhost:8010/docs`.

### Servidor universitario (parra.chillan.ubiobio.cl)

Cuenta: `podman-tesistas`. Puertos asignados por correo (usar SOLO los asignados).

```bash
# Subir archivos por SFTP (WinSCP o FileZilla)
# Host: parra.chillan.ubiobio.cl | User: podman-tesistas | Puerto:22

# Conectarse por SSH
ssh -p22 podman-tesistas@parra.chillan.ubiobio.cl
cd ~/backendFinal
mkdir -p data logs

# Backup antes de actualizar
cp -r api api_backup_$(date +%Y%m%d) && cp .env .env_backup_$(date +%Y%m%d)

# Levantar
podman-compose build
podman-compose up -d

# Verificar
curl http://localhost:8010/health
```

La app queda visible en: `http://parra.chillan.ubiobio.cl:<puerto_asignado>`

> **Nota**: Los puertos se asignan por correo después de solicitar la cuenta. Usar SOLO los puertos asignados.

## Licencia

Proyecto de tesis — Universidad del Bío-Bío,2026.
