import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from flask import Flask, jsonify
from flask_cors import CORS
from flask_swagger_ui import get_swaggerui_blueprint

from config import CORS_ORIGINS

from limiter_config import limiter
from routes import api
from viajes_routes import viajes
from tablet_service import tablet
from reportes_routes import reportes

SWAGGER_URL = "/docs"
API_URL = "/static/swagger.json"

logger = logging.getLogger("bipway.autocierre")


def _auto_cierre_periodico():
    """Background thread que ejecuta auto-cierre de viajes cada hora."""
    from base_datos import bd
    while True:
        time.sleep(3600)  # Cada hora
        try:
            resultado = bd.verificar_autocierre_viajes(horas_limite=4)
            if resultado["cerrados"] > 0:
                logger.info(f"[AUTO-CIERRE] {resultado['cerrados']} viajes cerrados por timeout")
                bd.registrar_auditoria(
                    accion="AUTO_CIERRE_PERIODICO",
                    detalle=f"{resultado['cerrados']} viajes cerrados automaticamente"
                )
        except Exception as e:
            logger.error(f"[AUTO-CIERRE] Error: {e}")


def crear_app():
    app = Flask(__name__)

    # CORS: aceptar orígenes del .env + cualquier localhost (Flutter web dev server usa puerto random)
    _cors_origins = CORS_ORIGINS + [re.compile(r"^https?://localhost(:\d+)?$")]
    CORS(app, resources={r"/api/*": {"origins": _cors_origins}},
         methods=["GET", "POST", "PUT", "DELETE"],
         allow_headers=["Authorization", "Content-Type"])

    @app.route("/health", methods=["GET"])
    def health_check():
        return jsonify({"status": "ok"}), 200

    if not os.environ.get("BIPWAY_TESTING"):
        limiter.init_app(app)

    log_dir = Path(__file__).parent.parent / "logs"
    log_dir.mkdir(exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        handlers=[
            logging.FileHandler(log_dir / "bipway.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    # Logger dedicado para debug
    debug_handler = logging.FileHandler(log_dir / "debug.log", encoding="utf-8")
    debug_handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
    debug_logger = logging.getLogger("bipway.debug")
    debug_logger.addHandler(debug_handler)
    debug_logger.setLevel(logging.INFO)

    app.register_blueprint(api, url_prefix="/api")
    app.register_blueprint(viajes, url_prefix="/api")
    app.register_blueprint(tablet, url_prefix="/api")
    app.register_blueprint(reportes, url_prefix="/api")

    # Swagger UI: solo en desarrollo (BIPWAY_TESTING) o si SWAGGER_ENABLED=true
    swagger_enabled = os.environ.get("BIPWAY_TESTING") or os.environ.get("SWAGGER_ENABLED", "false").lower() == "true"

    if swagger_enabled:
        swagger_dir = Path(app.static_folder) if app.static_folder else Path(__file__).parent / "static"
        swagger_dir.mkdir(exist_ok=True)
        swagger_path = swagger_dir / "swagger.json"

        if not swagger_path.exists():
            _generar_swagger_json(swagger_path)

        swaggerui = get_swaggerui_blueprint(SWAGGER_URL, API_URL)
        app.register_blueprint(swaggerui, url_prefix=SWAGGER_URL)

        @app.route("/static/swagger.json")
        def swagger_spec():
            return app.send_static_file("swagger.json")
    else:
        @app.route("/docs/")
        def swagger_disabled():
            return jsonify({"exito": False, "mensaje": "Documentación no disponible en producción"}), 404

    # Iniciar background threads solo en produccion
    if not os.environ.get("BIPWAY_TESTING"):
        thread = threading.Thread(target=_auto_cierre_periodico, daemon=True)
        thread.start()
        logger.info("[AUTO-CIERRE] Background thread iniciado (cada 1 hora)")

        from fintoc_service import fintoc_service
        fintoc_service.iniciar_retry_background()
        logger.info("[STAND-IN] Fintoc retry background iniciado (cada 5 min)")

    # Herramientas de debug (solo desarrollo)
    from debug_login import registrar_debug
    registrar_debug(app, log_dir)

    return app


def _generar_swagger_json(path: Path):
    spec = {
        "openapi": "3.0.3",
        "info": {
            "title": "BipWay API",
            "description": "API para el sistema de recaudo y billetera digital BipWay",
            "version": "2.0.0",
        },
        "servers": [{"url": "http://localhost:5000"}],
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                }
            },
        },
        "paths": {
            "/api/login/pasajero": {
                "post": {
                    "tags": ["Auth"],
                    "summary": "Iniciar sesión de pasajero (tabla usuarios)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"type": "object", "required": ["rut"], "properties": {"rut": {"type": "string"}}}
                            }
                        },
                    },
                    "responses": {"200": {"description": "Token JWT"}, "401": {"description": "Credenciales inválidas"}},
                },
            },
            "/api/login/chofer": {
                "post": {
                    "tags": ["Auth"],
                    "summary": "Iniciar sesión de chofer/admin (tabla personal)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"type": "object", "required": ["rut"], "properties": {"rut": {"type": "string"}}}
                            }
                        },
                    },
                    "responses": {"200": {"description": "Token JWT"}, "401": {"description": "Credenciales inválidas"}},
                },
            },
            "/api/usuario": {
                "post": {
                    "tags": ["Usuarios"],
                    "summary": "Registrar nuevo usuario",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["rut"],
                                    "properties": {
                                        "rut": {"type": "string"},
                                        "nombre": {"type": "string"},
                                        "saldo": {"type": "number"},
                                        "email": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Creado"}, "409": {"description": "Ya existe"}},
                },
            },
            "/api/usuario/{rut}": {
                "get": {
                    "tags": ["Usuarios"],
                    "summary": "Obtener datos de usuario",
                    "security": [{"bearerAuth": []}],
                    "parameters": [{"name": "rut", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "OK"}, "401": {"description": "No autenticado"}},
                },
            },
            "/api/saldo": {
                "get": {
                    "tags": ["Saldo"],
                    "summary": "Obtener saldo del usuario",
                    "security": [{"bearerAuth": []}],
                    "responses": {"200": {"description": "Saldo"}},
                },
            },
            "/api/recarga/iniciar": {
                "post": {
                    "tags": ["Recargas"],
                    "summary": "Iniciar recarga con Fintoc",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["monto"],
                                    "properties": {
                                        "monto": {"type": "number"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Checkout de Fintoc (checkout_url)"}},
                },
            },
            "/api/recarga/verificar/{payment_id}": {
                "get": {
                    "tags": ["Recargas"],
                    "summary": "Verificar estado de pago",
                    "security": [{"bearerAuth": []}],
                    "parameters": [{"name": "payment_id", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "Estado"}},
                },
            },
            "/api/recarga/historial": {
                "get": {
                    "tags": ["Recargas"],
                    "summary": "Historial de recargas",
                    "security": [{"bearerAuth": []}],
                    "responses": {"200": {"description": "Lista"}},
                },
            },
            "/api/viaje/subida": {
                "post": {
                    "tags": ["Viajes"],
                    "summary": "Registrar subida al bus (escaneo QR)",
                    "description": "El pasajero escanea el QR del bus. Flutter envía el token QR + GPS. La API detecta el tramo y crea el viaje.",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["token_qr", "latitud", "longitud"],
                                    "properties": {
                                        "token_qr": {"type": "string", "description": "Token QR escaneado del bus", "example": "BUS_001|5|1719000000"},
                                        "latitud": {"type": "number", "description": "GPS latitud actual"},
                                        "longitud": {"type": "number", "description": "GPS longitud actual"},
                                        "id_bus": {"type": "string", "description": "ID del bus (opcional, se valida contra QR)"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "201": {"description": "Subida registrada con tramo detectado"},
                        "409": {"description": "Ya tiene viaje activo"},
                        "400": {"description": "QR inválido o expirado"},
                    },
                },
            },
            "/api/viaje/bajada": {
                "post": {
                    "tags": ["Viajes"],
                    "summary": "Registrar bajada del bus (escaneo QR)",
                    "description": "El pasajero escanea QR al bajar. La API calcula tramos recorridos y tarifa dinámica.",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["latitud", "longitud"],
                                    "properties": {
                                        "viaje_id": {"type": "integer", "description": "ID del viaje (opcional, busca activo si no se envía)"},
                                        "token_qr": {"type": "string", "description": "Token QR al bajar (opcional)"},
                                        "latitud": {"type": "number"},
                                        "longitud": {"type": "number"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {"description": "Viaje completado con tarifa calculada"},
                        "400": {"description": "Saldo insuficiente"},
                        "404": {"description": "No hay viaje activo"},
                    },
                },
            },
            "/api/viaje/paso-nodo": {
                "post": {
                    "tags": ["Viajes"],
                    "summary": "Registrar paso por un nodo/checkpoint",
                    "description": "Incrementa el contador de nodos recorridos para el viaje activo. El contador empieza en 1 al subir.",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["viaje_id"],
                                    "properties": {
                                        "viaje_id": {"type": "integer", "description": "ID del viaje activo"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {"description": "Nodo registrado con total actualizado"},
                        "404": {"description": "Viaje no encontrado"},
                        "409": {"description": "Viaje ya finalizado"},
                    },
                },
            },
            "/api/viaje/activo": {
                "get": {
                    "tags": ["Viajes"],
                    "summary": "Ver viaje activo del usuario",
                    "security": [{"bearerAuth": []}],
                    "responses": {"200": {"description": "Viaje activo o mensaje"}},
                },
            },
            "/api/viaje/historial": {
                "get": {
                    "tags": ["Viajes"],
                    "summary": "Historial de viajes del usuario",
                    "security": [{"bearerAuth": []}],
                    "parameters": [{"name": "limite", "in": "query", "schema": {"type": "integer", "default": 20}}],
                    "responses": {"200": {"description": "Lista de viajes"}},
                },
            },
            "/api/chofer/jornada/iniciar": {
                "post": {
                    "tags": ["Chofer"],
                    "summary": "Iniciar jornada de chofer",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["id_bus"],
                                    "properties": {
                                        "id_bus": {"type": "string", "example": "BUS_001"},
                                        "ruta_id": {"type": "integer", "example": 1},
                                        "direccion": {
                                            "type": "string",
                                            "enum": ["IDA", "VUELTA"],
                                            "default": "IDA",
                                            "example": "IDA",
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Jornada iniciada"}},
                },
            },
            "/api/chofer/presencia": {
                "post": {
                    "tags": ["Chofer"],
                    "summary": "Heartbeat de presencia del chofer (panel admin)",
                    "security": [{"bearerAuth": []}],
                    "responses": {"200": {"description": "Presencia registrada"}},
                },
            },
            "/api/chofer/jornada/cerrar": {
                "post": {
                    "tags": ["Chofer"],
                    "summary": "Cerrar jornada de chofer",
                    "security": [{"bearerAuth": []}],
                    "responses": {
                        "200": {"description": "Informe de recaudación"},
                    },
                },
            },
            "/api/chofer/jornada/actual": {
                "get": {
                    "tags": ["Chofer"],
                    "summary": "Ver estado de la jornada actual",
                    "security": [{"bearerAuth": []}],
                    "responses": {"200": {"description": "Estado de jornada"}},
                },
            },
            "/api/webhook/fintoc": {
                "post": {
                    "tags": ["Webhook"],
                    "summary": "Webhook de Fintoc (público)",
                    "responses": {"200": {"description": "Procesado"}},
                },
            },
            "/api/sync/subir": {
                "post": {
                    "tags": ["Sync"],
                    "summary": "Sincronizar subidas offline",
                    "description": "Envia transacciones de subida pendientes cuando se recupera la conexion",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["transacciones"],
                                    "properties": {
                                        "transacciones": {
                                            "type": "array",
                                            "items": {
                                                "type": "object",
                                                "properties": {
                                                    "tipo": {"type": "string"},
                                                    "datos": {"type": "object"},
                                                    "timestamp_dispositivo": {"type": "string"},
                                                },
                                            },
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Resultado de sincronizacion"}},
                },
            },
            "/api/sync/bajar": {
                "post": {
                    "tags": ["Sync"],
                    "summary": "Sincronizar bajas offline",
                    "description": "Envia transacciones de bajada pendientes cuando se recupera la conexion",
                    "security": [{"bearerAuth": []}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["transacciones"],
                                    "properties": {
                                        "transacciones": {
                                            "type": "array",
                                            "items": {
                                                "type": "object",
                                                "properties": {
                                                    "tipo": {"type": "string"},
                                                    "datos": {"type": "object"},
                                                    "timestamp_dispositivo": {"type": "string"},
                                                },
                                            },
                                        },
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Resultado de sincronizacion"}},
                },
            },
        },
    }
    path.write_text(json.dumps(spec, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    app = crear_app()
    app.run(host="0.0.0.0", port=5000, debug=False)
