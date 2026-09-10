#!/usr/bin/env python3
"""
Ejecuta las pruebas y genera un reporte HTML.
Uso: python run_tests.py
"""

import subprocess
import sys
from pathlib import Path
from datetime import datetime


def main():
    api_dir = Path(__file__).parent

    print("=" * 60)
    print("  BipWay - Ejecutando pruebas unitarias")
    print("=" * 60)
    print()

    # Ejecutar pytest con output en XML para reporte
    xml_path = api_dir / "test-results.xml"
    result = subprocess.run(
        [
            sys.executable, "-m", "pytest",
            "test_completo.py", "-v", "--tb=short",
            f"--junitxml={xml_path}",
            "-q",
        ],
        cwd=str(api_dir),
        capture_output=True,
        text=True,
    )

    output = result.stdout + "\n" + result.stderr
    print(output)

    # Generar HTML
    generar_reporte_html(output, result.returncode)

    print()
    print(f"Reporte HTML generado en: {api_dir / 'reporte_pruebas.html'}")
    print(f"Resultados XML: {xml_path}")

    return result.returncode


def generar_reporte_html(output: str, return_code: int):
    api_dir = Path(__file__).parent
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Parsear resultados
    passed = output.count(" PASSED")
    failed = output.count(" FAILED")
    errors = output.count(" ERROR")
    skipped = output.count(" SKIPPED")
    total = passed + failed + errors + skipped

    status_color = "#27ae60" if return_code == 0 else "#e74c3c"
    status_text = "TODAS PASARON" if return_code == 0 else "ALGUNAS FALLARON"

    # Extraer detalles de fallos
    fallos_html = ""
    if failed > 0 or errors > 0:
        fallos_html = "<h2>Detalle de Fallos</h2><pre class='failures'>"
        in_failure = False
        for line in output.split("\n"):
            if "FAILED" in line or "ERROR" in line:
                in_failure = True
                fallos_html += f"\033[1m{line}\033[0m\n"
            elif in_failure and line.strip():
                fallos_html += line + "\n"
            elif in_failure and not line.strip():
                in_failure = False
                fallos_html += "\n"
        fallos_html += "</pre>"

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>BipWay - Reporte de Pruebas</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: 'Segoe UI', Tahoma, sans-serif; background: #f5f6fa; color: #2c3e50; padding: 20px; }}
        .container {{ max-width: 900px; margin: 0 auto; }}
        h1 {{ text-align: center; margin-bottom: 10px; color: #2c3e50; }}
        .subtitle {{ text-align: center; color: #7f8c8d; margin-bottom: 30px; }}
        .summary {{ display: flex; gap: 15px; margin-bottom: 30px; flex-wrap: wrap; justify-content: center; }}
        .card {{ background: white; border-radius: 12px; padding: 20px 30px; text-align: center; box-shadow: 0 2px 10px rgba(0,0,0,0.08); min-width: 140px; }}
        .card .number {{ font-size: 2.5em; font-weight: bold; }}
        .card .label {{ font-size: 0.9em; color: #7f8c8d; margin-top: 5px; }}
        .card.total .number {{ color: #2c3e50; }}
        .card.passed .number {{ color: #27ae60; }}
        .card.failed .number {{ color: #e74c3c; }}
        .card.skipped .number {{ color: #f39c12; }}
        .status {{ text-align: center; padding: 15px; border-radius: 8px; margin-bottom: 20px; font-weight: bold; font-size: 1.2em; color: white; background: {status_color}; }}
        .output {{ background: #1e1e1e; color: #d4d4d4; padding: 20px; border-radius: 8px; font-family: 'Consolas', monospace; font-size: 13px; line-height: 1.6; overflow-x: auto; white-space: pre-wrap; word-break: break-word; max-height: 600px; overflow-y: auto; }}
        .output .passed {{ color: #4ec9b0; }}
        .output .failed {{ color: #f44747; }}
        .output .error {{ color: #f44747; }}
        .output .header {{ color: #569cd6; font-weight: bold; }}
        .failures {{ background: #2d1b1b; color: #f44747; padding: 15px; border-radius: 8px; font-family: Consolas, monospace; font-size: 12px; margin-bottom: 20px; white-space: pre-wrap; }}
        h2 {{ margin: 20px 0 10px; color: #2c3e50; }}
        .footer {{ text-align: center; margin-top: 30px; color: #95a5a6; font-size: 0.85em; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>BipWay - Reporte de Pruebas Unitarias</h1>
        <p class="subtitle">Backend Python/Flask | {now}</p>

        <div class="status">{status_text}</div>

        <div class="summary">
            <div class="card total">
                <div class="number">{total}</div>
                <div class="label">Total</div>
            </div>
            <div class="card passed">
                <div class="number">{passed}</div>
                <div class="label">Pasaron</div>
            </div>
            <div class="card failed">
                <div class="number">{failed + errors}</div>
                <div class="label">Fallaron</div>
            </div>
            <div class="card skipped">
                <div class="number">{skipped}</div>
                <div class="label">Omitidas</div>
            </div>
        </div>

        {fallos_html}

        <h2>Salida Completa</h2>
        <div class="output">{_escape_html(output)}</div>

        <div class="footer">
            BipWay - Tesis Ingeniería Civil en Informática | Generado por pytest
        </div>
    </div>
</body>
</html>"""

    (api_dir / "reporte_pruebas.html").write_text(html, encoding="utf-8")


def _escape_html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


if __name__ == "__main__":
    sys.exit(main())
