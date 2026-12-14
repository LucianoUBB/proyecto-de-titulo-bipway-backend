# Tests de cobertura de eventos Fintoc y protección anti doble crédito.

from datetime import datetime
from unittest.mock import patch

import pytest

from datos.base_datos import bd
from servicios.fintoc_service import fintoc_service
from models import EstadoPago

pytestmark = pytest.mark.webhook

RUT = "11.111.111-1"
MONTO = 3000.0


def _asegurar_billetera(rut=RUT, saldo=0.0):
    bd._conexion.execute(
        "INSERT INTO billetera (rut_usuario, saldo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (rut, saldo),
    )
    bd._conexion.commit()


def _crear_recarga(payment_id, monto=MONTO, estado="pendiente", rut=RUT, saldo=0.0):
    _asegurar_billetera(rut, saldo)
    billetera = bd.obtener_billetera(rut)
    cursor = bd._conexion.execute(
        """INSERT INTO recarga
           (id_billetera, monto, fintoc_payment_id, link_pago, estado, timestamp, fecha_confirmacion)
           VALUES (%s, %s, %s, '', %s, %s, NULL) RETURNING id""",
        (billetera.id, monto, payment_id, estado, datetime.now().isoformat()),
    )
    nuevo_id = cursor.fetchone()[0]
    bd._conexion.commit()
    return nuevo_id


def _saldo(rut=RUT):
    return bd.obtener_saldo(rut)


def _estado(payment_id):
    return bd.obtener_recarga_por_fintoc_id(payment_id).estado


def _webhook(evento, payment_id):
    return fintoc_service.procesar_webhook(
        {"type": f"payment_intent.{evento}", "data": {"id": payment_id}}, ""
    )


class TestEventosNoAprobados:
    def test_failed_marca_rechazado_sin_acreditar(self, client):
        _crear_recarga("pay_failed_1", saldo=0.0)

        resultado = _webhook("failed", "pay_failed_1")

        assert resultado["procesado"] is True
        assert _estado("pay_failed_1") == EstadoPago.RECHAZADO
        assert _saldo() == 0.0

    def test_rejected_marca_rechazado_sin_acreditar(self, client):
        _crear_recarga("pay_rejected_1", saldo=0.0)

        resultado = _webhook("rejected", "pay_rejected_1")

        assert resultado["procesado"] is True
        assert _estado("pay_rejected_1") == EstadoPago.RECHAZADO
        assert _saldo() == 0.0

    def test_expired_tardio_no_sobrescribe_aprobado(self, client):
        _crear_recarga("pay_late_expired", estado="aprobado", saldo=5000.0)

        resultado = _webhook("expired", "pay_late_expired")

        assert resultado["procesado"] is True
        assert "ignorado" in resultado["mensaje"]
        assert _estado("pay_late_expired") == EstadoPago.APROBADO
        assert _saldo() == 5000.0

    def test_cancelled_no_sobrescribe_aprobado(self, client):
        _crear_recarga("pay_late_cancelled", estado="aprobado", saldo=5000.0)

        resultado = _webhook("cancelled", "pay_late_cancelled")

        assert resultado["procesado"] is True
        assert _estado("pay_late_cancelled") == EstadoPago.APROBADO
        assert _saldo() == 5000.0


class TestIdempotenciaSucceeded:
    def test_doble_succeeded_secuencial_acredita_una_vez(self, client):
        _crear_recarga("pay_doble_1", saldo=0.0)

        primero = _webhook("succeeded", "pay_doble_1")
        segundo = _webhook("succeeded", "pay_doble_1")

        assert primero["procesado"] is True
        assert "Saldo actualizado" in primero["mensaje"]
        assert segundo["procesado"] is True
        assert "ya procesado" in segundo["mensaje"]
        assert _saldo() == MONTO

    def test_cancelar_no_puede_pisar_aprobado(self, client):
        recarga_id = _crear_recarga("pay_cancel_guard", estado="aprobado", saldo=5000.0)

        cancelado = fintoc_service.cancelar_recarga_pendiente(recarga_id, RUT)

        assert cancelado is False
        assert _estado("pay_cancel_guard") == EstadoPago.APROBADO
        assert _saldo() == 5000.0


class TestCheckoutSessionEventos:
    def test_finished_succeeded_acredita(self, client):
        _crear_recarga("cs_finished_1", saldo=0.0)

        resultado = fintoc_service.procesar_webhook(
            {
                "type": "checkout_session.finished",
                "data": {
                    "id": "cs_finished_1",
                    "payment_resource": {
                        "payment_intent": {"id": "pi_x", "status": "succeeded"}
                    },
                },
            },
            "",
        )

        assert resultado["procesado"] is True
        assert "Saldo actualizado" in resultado["mensaje"]
        assert _estado("cs_finished_1") == EstadoPago.APROBADO
        assert _saldo() == MONTO

    def test_finished_failed_marca_rechazado(self, client):
        _crear_recarga("cs_finished_2", saldo=0.0)

        resultado = fintoc_service.procesar_webhook(
            {
                "type": "checkout_session.finished",
                "data": {
                    "id": "cs_finished_2",
                    "payment_resource": {
                        "payment_intent": {"id": "pi_y", "status": "failed"}
                    },
                },
            },
            "",
        )

        assert resultado["procesado"] is True
        assert _estado("cs_finished_2") == EstadoPago.RECHAZADO
        assert _saldo() == 0.0

    def test_expired_marca_expirado_sin_acreditar(self, client):
        _crear_recarga("cs_expired_1", saldo=0.0)

        resultado = fintoc_service.procesar_webhook(
            {"type": "checkout_session.expired", "data": {"id": "cs_expired_1"}},
            "",
        )

        assert resultado["procesado"] is True
        assert _estado("cs_expired_1") == EstadoPago.EXPIRADO
        assert _saldo() == 0.0


class TestPolling:
    def test_polling_failed_resuelve_rechazado(self, client, auth_headers):
        headers, _token = auth_headers
        _crear_recarga("pay_poll_failed", saldo=0.0)

        with patch.object(
            fintoc_service,
            "verificar_pago",
            return_value={
                "id": "pay_poll_failed",
                "status": "finished",
                "payment_resource": {
                    "payment_intent": {"id": "pi_poll_failed", "status": "failed"}
                },
            },
        ):
            respuesta = client.get("/api/recarga/verificar/pay_poll_failed", headers=headers)

        assert respuesta.status_code == 200
        datos = respuesta.get_json()
        assert datos["estado"] == "rechazado"
        assert _saldo() == 0.0

    def test_polling_succeeded_acredita(self, client, auth_headers):
        headers, _token = auth_headers
        _crear_recarga("pay_poll_ok", saldo=0.0)

        with patch.object(
            fintoc_service,
            "verificar_pago",
            return_value={
                "id": "pay_poll_ok",
                "status": "finished",
                "payment_resource": {
                    "payment_intent": {"id": "pi_poll_ok", "status": "succeeded"}
                },
            },
        ):
            respuesta = client.get("/api/recarga/verificar/pay_poll_ok", headers=headers)

        assert respuesta.status_code == 200
        datos = respuesta.get_json()
        assert datos["estado"] == "aprobado"
        assert _saldo() == MONTO
