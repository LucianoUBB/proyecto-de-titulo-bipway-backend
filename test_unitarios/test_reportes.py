# Tests de Reportes: diario, PDF, zonas, permisos.
import json
from conftest import log_test_data


class TestReportes:

    def test_diario(self, client, admin_headers):
        headers, _ = admin_headers
        r = client.get("/api/reportes/diario", headers=headers)
        assert r.status_code == 200
        assert json.loads(r.data)["exito"] is True

    def test_pdf(self, client, admin_headers):
        headers, _ = admin_headers
        r = client.get("/api/reportes/diario/pdf", headers=headers)
        assert r.status_code == 200
        assert r.content_type == "application/pdf"

    def test_zonas(self, client, admin_headers):
        headers, _ = admin_headers
        r = client.get("/api/reportes/zonas", headers=headers)
        assert r.status_code == 200

    def test_limpieza_y_retry_consultas_validas(self):
        # Regresión: columnas TEXT comparadas con timestamptz rompían con
        # "operator does not exist: text > timestamp with time zone".
        from datos import base_datos
        from servicios.fintoc_service import fintoc_service
        bd = base_datos.bd

        assert bd.limpiar_auditoria_antigua(90) >= 0
        assert bd.limpiar_transacciones_antiguas(24) >= 0

        resultado = fintoc_service.reintentar_recargas_pendientes()
        assert resultado["procesadas"] == 0

    def test_ingresos_incluye_subida(self, client, admin_headers, auth_headers):
        from datos import base_datos
        bd = base_datos.bd

        viaje_id = bd.insertar_viaje(
            rut_usuario="11.111.111-1",
            id_ruta=1,
            token_qr="B1|1|I|Ttest",
            tramo_subida=5,
            monto_cobrado_subida=800.0,
        )
        bd._conexion.execute(
            "UPDATE viajes SET estado='completado', tramo_bajada=25 WHERE id=%s",
            (viaje_id,),
        )
        bd._conexion.commit()
        bd.crear_tarifa(id_viaje=viaje_id, tramos_recorridos=20, costo_tramo=500.0)

        headers, _ = admin_headers
        r = client.get("/api/reportes/diario", headers=headers)
        assert r.status_code == 200
        reporte = json.loads(r.data)["reporte"]
        ingresos = reporte["totales"]["ingresos_totales"]
        log_test_data("ingresos_incluye_subida",
            input_data={"monto_cobrado_subida": 800.0, "costo_tramo": 500.0},
            expected={"ingresos_totales": 1300.0},
            actual={"ingresos_totales": ingresos})
        assert abs(ingresos - 1300.0) < 0.01


class TestReportesPermisos:

    def test_sin_admin(self, client, auth_headers):
        headers, _ = auth_headers
        r = client.get("/api/reportes/diario", headers=headers)
        assert r.status_code == 403


# Hardening: el querystring de fechas/años exige formato estricto (400 temprano).
class TestValidacionFechas:

    ENDPOINTS_FECHA = [
        "/api/reportes/diario",
        "/api/reportes/zonas",
        "/api/reportes/diario/bus",
    ]

    def test_fecha_invalida_devuelve_400(self, client, admin_headers):
        from urllib.parse import quote
        headers, _ = admin_headers
        basuras = [
            "'); DROP TABLE buses; --",
            "' OR '1'='1",
            "abc",
            "2026-13-99",
            "2026-10-01' UNION SELECT table_name,1,2 FROM information_schema.tables--",
        ]
        for endpoint in self.ENDPOINTS_FECHA:
            for basura in basuras:
                r = client.get(f"{endpoint}?inicio={quote(basura, safe='')}", headers=headers)
                log_test_data(f"fecha_invalida_{endpoint.split('/')[-1] or 'diario'}",
                    input_data={"endpoint": endpoint, "inicio": basura},
                    expected={"status": 400},
                    actual={"status": r.status_code})
                assert r.status_code == 400, f"{endpoint} con {basura!r}"

    def test_fecha_valida_devuelve_200(self, client, admin_headers):
        headers, _ = admin_headers
        r = client.get("/api/reportes/diario?inicio=2026-10-01&fin=2026-10-20", headers=headers)
        assert r.status_code == 200

    def test_fecha_ausente_usa_default(self, client, admin_headers):
        headers, _ = admin_headers
        assert client.get("/api/reportes/diario", headers=headers).status_code == 200

    def test_anio_invalido_devuelve_400(self, client, admin_headers):
        from urllib.parse import quote
        headers, _ = admin_headers
        anio_basura = quote("2026'--", safe="")
        r = client.get(f"/api/reportes/mensual/bus?anio={anio_basura}", headers=headers)
        assert r.status_code == 400
        fin_basura = quote("2026' OR '1'='1", safe="")
        r = client.get(f"/api/reportes/anual/bus?inicio=2020&fin={fin_basura}", headers=headers)
        assert r.status_code == 400

    def test_anio_valido_devuelve_200(self, client, admin_headers):
        headers, _ = admin_headers
        assert client.get("/api/reportes/mensual/bus?anio=2026", headers=headers).status_code == 200
        assert client.get("/api/reportes/anual/bus?inicio=2024&fin=2026", headers=headers).status_code == 200
