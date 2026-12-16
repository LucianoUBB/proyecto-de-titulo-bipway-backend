# Guía de Despliegue - BipWay Backend

Servidor: `parra.chillan.ubiobio.cl`
Cuenta: `podman-tesistas`
Puerto SSH: `22`
Puerto app: asignado por correo (usar SOLO el asignado)

---

## Instrucciones oficiales de la universidad

> "Los archivos deben ser subidos usando sftp en el puerto publico. Se recomienda
> WinSCP o Filezilla. Una vez subido o descargados sus archivos debe ejecutar sus
> contenedores en los puertos asignados. Luego su aplicación será visible en la
> dirección: http://\<url_servidor\>:\<puerto_usuario\>. Los puertos que deberá ocupar
> para su aplicación serán enviados mediante un correo electrónico en respuesta a
> su solicitud de estos en su solicitud de cuenta. Sea estricto en usar solo los
> puertos asignados."

---

## Requisitos previos

- Credenciales de `podman-tesistas` para SFTP y SSH
- Puerto asignado por la universidad (recibido por correo)
- WinSCP o FileZilla para subir archivos

---

## Paso 1: Preparar archivos localmente

Asegúrate de tener estos archivos listos en `backend/`:

```
backend/
├── Dockerfile
├── docker-compose.yml
├── .env              ← NO se sube al repo, se copia al servidor aparte
├── .env.example
├── .dockerignore
└── api/
    ├── app.py
    ├── config.py
    ├── requirements.txt
    ├── ... (demás archivos Python)
    └── static/
        └── swagger.json
```

### Verificar que `.env` tenga producción real

```bash
# Revisar que los secrets NO sean los defaults
cat .env | grep -E "JWT_SECRET|QR_HMAC"
```

Si son los defaults (`change-in-production`), cámbialos antes de subir.

---

## Paso 2: Subir archivos al servidor (SFTP)

La universidad especifica **SFTP** como método de subida. Usar WinSCP o FileZilla.

### WinSCP / FileZilla

| Campo | Valor |
|-------|-------|
| Host | `parra.chillan.ubiobio.cl` |
| Port | `22` (o el puerto SFTP que indiquen) |
| User | `podman-tesistas` |
| Pass | tu contraseña |
| Protocol | **SFTP** |

Subir todo el contenido de `backend/` a `~/backendFinal/` en el servidor:

```
Archivos a subir:
├── Dockerfile
├── docker-compose.yml
├── .env
├── .env.example
├── .dockerignore
├── api/           ← carpeta completa
├── data/          ← crear vacía en el servidor
└── logs/          ← crear vacía en el servidor
```

**NO subir**: `__pycache__/`, `*.db`, `*.pyc`, `prototipo_dart/`, `test_unitarios/`, `pruebas/`

### Alternativa: SCP (si WinSCP no está disponible)

```bash
scp -P 22 Dockerfile docker-compose.yml .env .env.example .dockerignore \
    podman-tesistas@parra.chillan.ubiobio.cl:~/backendFinal/

scp -r -P 22 api/ podman-tesistas@parra.chillan.ubiobio.cl:~/backendFinal/
```

---

## Paso 3: Conectarse al servidor

```bash
ssh -p 22 podman-tesistas@parra.chillan.ubiobio.cl
cd ~/backendFinal
```

---

## Paso 4: Verificar Podman/Docker

```bash
# Verificar que funcione
podman --version
# o
docker --version

# Verificar compose
podman-compose --version
# o
docker-compose --version
```

Si no tienes `podman-compose`, instálalo:
```bash
pip3 install --user podman-compose
# o
pip3 install docker-compose
```

---

## Paso 5: Crear directorios de datos

```bash
mkdir -p data logs
chmod 755 data logs
```

---

## Paso 6: Construir y levantar

```bash
# Construir imagen y levantar contenedor
# (podman-compose viejo no acepta --build en up: build y up van por separado)
podman-compose build
podman-compose up -d
# o
docker-compose up -d --build
```

Verificar que esté corriendo:
```bash
podman-compose ps
# o
docker-compose ps

# Ver logs
podman-compose logs -f
# o
docker-compose logs -f
```

---

## Paso 7: Verificar que funciona

```bash
# Health check local
curl http://localhost:5000/docs/

# Verificar base de datos
ls -la data/bipway.db

# Verificar logs
tail -f logs/bipway.log
```

---

## Paso 8: Verificar acceso externo

Desde tu máquina local (reemplaza `PUERTO_ASIGNADO` con tu puerto):
```bash
curl http://parra.chillan.ubiobio.cl:PUERTO_ASIGNADO/docs/
```

La app también es visible desde el navegador:
```
http://parra.chillan.ubiobio.cl:PUERTO_ASIGNADO/docs/
```

Si no funciona:
1. Verificar que usaste el puerto asignado por correo
2. Verificar que el contenedor esté corriendo (`podman-compose ps`)
3. Verificar firewall del servidor

---

## Comandos útiles

```bash
# Ver contenedores activos
podman ps

# Reiniciar el servicio
podman-compose restart

# Ver logs en tiempo real
podman-compose logs -f bipway-api

# Detener
podman-compose down

# Reconstruir desde cero
podman-compose down
podman-compose build
podman-compose up -d

# Entrar al contenedor (debug)
podman exec -it bipway-backend bash

# Ver tamaño de la imagen
podman images
```

---

## Variables de entorno importantes

| Variable | Valor actual | Descripción |
|----------|-------------|-------------|
| `DATABASE_PATH` | `data/bipway.db` | Ruta de SQLite dentro del contenedor |
| `JWT_SECRET_KEY` | `bipway_secret_key_change_in_production_2026` | **CAMBIAR en producción** |
| `QR_HMAC_SECRET` | `bipway-dev-secret-change-in-production` | **CAMBIAR en producción** |
| `FINTOC_SECRET_KEY` | `sk_test_...` | Clave test de Fintoc |
| `FINTOC_WEBHOOK_SECRET` | `we_...` | Secreto del panel de Fintoc (firma de webhooks) |
| `FINTOC_PUBLIC_URL` | `https://parra.chillan.ubiobio.cl/inter-ruta` | URL HTTPS pública para success/cancel del checkout hosted (tiene default en config.py) |
| `PORT` | `5000` | Puerto del backend |

---

## Seguridad

- `.env` **NUNCA** se sube al repositorio Git
- `.env` **NUNCA** se incluye en la imagen Docker
- Se pasa al contenedor solo en runtime via `env_file`
- Los secrets se cambian para producción real

---

## Troubleshooting

### El contenedor no arranca
```bash
podman-compose logs bipway-api
# Buscar errores de importación o Base de datos
```

### "Database is locked"
```bash
# Verificar que no haya otro proceso usando la DB
lsof data/bipway.db
# Si hay conflicto, reiniciar
podman-compose restart
```

### No se puede acceder desde fuera
```bash
# Verificar que el contenedor esté escuchando
podman exec bipway-backend netstat -tlnp
# Verificar firewall
sudo ufw status  # si aplica
```

### Puerto ya en uso
```yaml
# En docker-compose.yml, cambiar el puerto externo
ports:
  - "8080:5000"  # mapear 8080 externo a 5000 interno
```
