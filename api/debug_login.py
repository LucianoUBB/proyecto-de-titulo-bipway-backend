"""
Debug tools para diagnosticar el login.
Registra un before_request hook global, endpoints de prueba, y una pagina HTML.

Uso: desde app.py -> registrar_debug(app, log_dir)
"""
import json
import logging
import time
from datetime import datetime, timezone
from flask import request, jsonify, send_from_directory
from pathlib import Path

debug_logger = logging.getLogger("bipway.debug")


def registrar_debug(app, log_dir: Path):
    debug_log_path = log_dir / "debug.log"

    # ─── A) before_request hook: loguea TODOS los requests ───
    @app.before_request
    def _debug_log_request():
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "method": request.method,
            "path": request.path,
            "full_url": request.url,
            "remote_addr": request.remote_addr,
            "origin": request.headers.get("Origin", ""),
            "content_type": request.headers.get("Content-Type", ""),
            "user_agent": request.headers.get("User-Agent", "")[:120],
        }
        if request.method == "POST":
            try:
                entry["body"] = request.get_json(silent=True)
            except Exception:
                entry["body"] = "<no parseable>"

        msg = json.dumps(entry, ensure_ascii=False)
        debug_logger.info(msg)
        # Tambien a archivo directo
        try:
            with open(debug_log_path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            pass

    # ─── B) GET /api/debug/ping ───
    @app.route("/api/debug/ping", methods=["GET"])
    def _debug_ping():
        from base_datos import bd
        db_ok = False
        db_error = None
        try:
            cursor = bd._conexion.cursor()
            cursor.execute("SELECT 1")
            db_ok = True
        except Exception as e:
            db_error = str(e)

        return jsonify({
            "status": "ok",
            "server_time": datetime.now(timezone.utc).isoformat(),
            "cors_origins_configurados": [
                str(o) for o in (app.extensions.get("cors", {}).get("origins", []) or [])
            ],
            "db_ok": db_ok,
            "db_error": db_error,
            "server_ip": request.remote_addr,
            "request_origin": request.headers.get("Origin", "none"),
            "debug_log_path": str(debug_log_path),
        })

    # ─── C) POST /api/debug/login-test ───
    @app.route("/api/debug/login-test", methods=["POST"])
    def _debug_login_test():
        from base_datos import bd
        from auth import generar_token
        from routes import _validar_rut, _check_password

        steps = []
        data = request.get_json(silent=True)

        # Step 1: JSON parseable?
        if not data:
            return jsonify({"ok": False, "step": "parse_json", "error": "No se pudo parsear el body como JSON", "raw_body": request.data.decode("utf-8", errors="replace")[:500]}), 400
        steps.append({"step": "parse_json", "ok": True, "keys": list(data.keys())})

        # Step 2: Campos requeridos?
        rut = data.get("rut", "")
        password = data.get("password", "")
        if not rut or not password:
            return jsonify({"ok": False, "step": "campos_requeridos", "error": "Falta rut o password", "received": data}), 400
        steps.append({"step": "campos_requeridos", "ok": True, "rut": rut})

        # Step 3: Formato RUT?
        if not _validar_rut(rut.strip()):
            return jsonify({"ok": False, "step": "validar_rut", "error": f"RUT invalido: {rut}"}), 400
        steps.append({"step": "validar_rut", "ok": True, "rut_limpio": rut.strip()})

        # Step 4: Brute force check?
        client_ip = request.remote_addr
        ip_blocked = bd.check_brute_force(f"ip:{client_ip}")
        steps.append({"step": "brute_force_ip", "ok": not ip_blocked, "ip": client_ip, "blocked": ip_blocked})
        if ip_blocked:
            return jsonify({"ok": False, "step": "brute_force_ip", "error": "IP bloqueada por intentos fallidos", "steps": steps}), 429

        # Step 5: Buscar en tabla personal?
        try:
            personal = bd.obtener_personal(rut.strip())
        except Exception as e:
            return jsonify({"ok": False, "step": "obtener_personal", "error": str(e), "steps": steps}), 500

        if not personal:
            # Debug: cuantos registros hay en personal?
            try:
                cursor = bd._conexion.cursor()
                cursor.execute("SELECT COUNT(*) as total FROM personal")
                total = cursor.fetchone()["total"]
                cursor.execute("SELECT rut, nombre, rol FROM personal LIMIT 5")
                samples = [dict(r) for r in cursor.fetchall()]
            except Exception:
                total = -1
                samples = []
            steps.append({"step": "obtener_personal", "ok": False, "error": "No encontrado", "total_personal": total, "samples": samples})
            return jsonify({"ok": False, "step": "obtener_personal", "error": "RUT no encontrado en tabla personal", "total_personal": total, "samples": samples, "steps": steps}), 401

        steps.append({"step": "obtener_personal", "ok": True, "nombre": personal.nombre, "rol": personal.rol, "has_password_hash": bool(personal.password_hash)})

        # Step 6: Brute force por RUT?
        rut_blocked = bd.check_brute_force(personal.rut)
        steps.append({"step": "brute_force_rut", "ok": not rut_blocked, "blocked": rut_blocked})
        if rut_blocked:
            return jsonify({"ok": False, "step": "brute_force_rut", "error": "Cuenta bloqueada", "steps": steps}), 429

        # Step 7: Verificar password?
        if not personal.password_hash:
            steps.append({"step": "check_password", "ok": False, "error": "No tiene password_hash configurado"})
            return jsonify({"ok": False, "step": "check_password", "error": "El usuario no tiene password configurado", "steps": steps}), 401

        try:
            pw_ok = _check_password(password, personal.password_hash)
        except Exception as e:
            steps.append({"step": "check_password", "ok": False, "error": str(e)})
            return jsonify({"ok": False, "step": "check_password", "error": str(e), "steps": steps}), 500

        if not pw_ok:
            bd.record_failed_attempt(personal.rut)
            bd.record_failed_attempt(f"ip:{client_ip}")
            steps.append({"step": "check_password", "ok": False, "error": "Password no coincide"})
            return jsonify({"ok": False, "step": "check_password", "error": "Password incorrecto", "steps": steps}), 401

        steps.append({"step": "check_password", "ok": True})

        # Step 8: Login exitoso
        bd.clear_login_attempts(personal.rut)
        bd.clear_login_attempts(f"ip:{client_ip}")
        token = generar_token(personal.user_id, personal.rut, "personal")
        steps.append({"step": "login_exitoso", "ok": True})

        return jsonify({"ok": True, "token": token, "usuario": {"rut": personal.rut, "nombre": personal.nombre, "rol": personal.rol}, "steps": steps})

    # ─── D) Pagina HTML de debug ───
    @app.route("/debug", methods=["GET"])
    def _debug_page():
        static_dir = Path(__file__).parent.parent / "static"
        return send_from_directory(str(static_dir), "debug_login.html")

    debug_logger.info("[DEBUG] Herramientas de debug registradas: /api/debug/ping, /api/debug/login-test, /debug")
