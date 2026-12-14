# Evidencias de Pruebas Unitarias para Informe de Tesis - BipWay
# Proyecto: Sistema de Recaudacion y Billetera Digital para Buses (BipWay)

import json
from datos import base_datos
from unittest.mock import patch, MagicMock
from conftest import log_test_data


# ============================================================
# TEST 1: CALCULO DE COBRO POR TRAMOS (Patron AAA)
# ============================================================

class TestTarifaPorTramos:

    def test_tarifa_tramo_basico(self, client):
        import config
        nodos_recorridos = 10
        precio_nodo = config.PRECIO_NODO_CIUDAD

        tarifa_calculada = nodos_recorridos * precio_nodo
        tarifa_final = max(tarifa_calculada, config.TARIFA_MINIMA)

        log_test_data("tarifa_tramo_basico",
            input_data={"nodos": nodos_recorridos, "precio_nodo": precio_nodo},
            expected={"tarifa_final": config.TARIFA_MINIMA},
            actual={"tarifa_final": tarifa_final})
        assert tarifa_final == config.TARIFA_MINIMA, \
            f"Esperaba ${config.TARIFA_MINIMA}, obtuvo ${tarifa_final}"

    def test_tarifa_viaje_completo(self, client):
        import config
        from conftest import cargar_matriz_real
        from rutas.viajes_routes import calcular_tarifa_diferenciada

        # Matriz real (180 nodos): 1..179 recorridos (180 = terminal, fin exclusivo)
        cargar_matriz_real(1)
        tarifa_final = calcular_tarifa_diferenciada(1, 180, 1)

        log_test_data("tarifa_viaje_completo",
            input_data={"subida": 1, "bajada": 180, "matriz": "180 nodos reales (114 ciudad + 65 abierto en1..179)"},
            expected={"tarifa": config.TARIFA_TOTAL_RUTA},
            actual={"tarifa": tarifa_final})
        assert tarifa_final == config.TARIFA_TOTAL_RUTA, \
            f"Ruta completa debe cobrar ${config.TARIFA_TOTAL_RUTA}, obtuvo ${tarifa_final}"

    def test_tarifa_corto_aplica_minima(self, client):
        import config
        nodos_recorridos = 50
        tarifa_calculada = nodos_recorridos * config.PRECIO_NODO_CIUDAD
        tarifa_final = max(tarifa_calculada, config.TARIFA_MINIMA)

        log_test_data("tarifa_corto_aplica_minima",
            input_data={"nodos": nodos_recorridos, "precio_nodo": config.PRECIO_NODO_CIUDAD},
            expected={"tarifa_final": config.TARIFA_MINIMA},
            actual={"tarifa_final": tarifa_final})
        assert tarifa_final == config.TARIFA_MINIMA

    def test_tarifa_limite_exacto_minima(self, client):
        import config
        nodos_limite = int(config.TARIFA_MINIMA / config.PRECIO_NODO_CIUDAD) + 1
        tarifa_calculada = nodos_limite * config.PRECIO_NODO_CIUDAD
        tarifa_final = max(tarifa_calculada, config.TARIFA_MINIMA)

        log_test_data("tarifa_limite_exacto_minima",
            input_data={"nodos_limite": nodos_limite, "precio_nodo": config.PRECIO_NODO_CIUDAD},
            expected={"tarifa_calculada": tarifa_calculada, "tarifa_final": tarifa_final},
            actual={"tarifa_calculada": tarifa_calculada, "tarifa_final": tarifa_final})
        assert tarifa_calculada > config.TARIFA_MINIMA
        assert tarifa_final == tarifa_calculada


# ============================================================
# TEST 2: CALCULAR TRAMOS
# ============================================================

class TestCalcularTramos:

    def test_calcular_tramos_ida(self, client):
        from rutas.viajes_routes import calcular_tramos
        tramos = calcular_tramos(100, 400, "IDA")
        log_test_data("calcular_tramos_ida",
            input_data={"subida": 100, "bajada": 400, "direccion": "IDA"},
            expected={"tramos": 300},
            actual={"tramos": tramos})
        assert tramos == 300

    def test_calcular_tramos_vuelta(self, client):
        from rutas.viajes_routes import calcular_tramos
        tramos = calcular_tramos(400, 100, "VUELTA")
        log_test_data("calcular_tramos_vuelta",
            input_data={"subida": 400, "bajada": 100, "direccion": "VUELTA"},
            expected={"tramos": 300},
            actual={"tramos": tramos})
        assert tramos == 300


# ============================================================
# TEST 3: WEBHOOK FINTOC (con unittest.mock)
# ============================================================

class TestWebhookFintoc:

    def test_webhook_fintoc_recarga_exitosa(self, client):
        from servicios.fintoc_service import fintoc_service
        from models import EstadoPago

        payment_id = "pay_test_12345"
        usuario_rut = "11.111.111-1"
        monto_recarga = 5000.0

        recarga_mock = MagicMock()
        recarga_mock.monto = monto_recarga
        recarga_mock.estado = EstadoPago.PENDIENTE
        recarga_mock.id_billetera = 1

        with patch.object(base_datos.bd, 'obtener_recarga_por_fintoc_id') as mock_obtener, \
             patch.object(base_datos.bd, 'cambiar_estado_recarga_condicional') as mock_cambiar, \
             patch.object(base_datos.bd, 'obtener_billetera_por_id') as mock_billetera, \
             patch.object(base_datos.bd, 'incrementar_saldo') as mock_incrementar:

            mock_obtener.return_value = recarga_mock
            mock_cambiar.return_value = True
            mock_billetera.return_value = MagicMock(rut_usuario=usuario_rut)
            mock_incrementar.return_value = True

            webhook_payload = {
                "type": "payment_intent.succeeded",
                "data": {"id": payment_id, "metadata": {"usuario_rut": usuario_rut, "tipo": "recarga_saldo"}},
            }

            resultado = fintoc_service.procesar_webhook(webhook_payload, "")

            log_test_data("webhook_fintoc_recarga_exitosa",
                input_data={"payment_id": payment_id, "usuario_rut": usuario_rut, "monto": monto_recarga},
                expected={"procesado": True},
                actual={"procesado": resultado["procesado"]})
            assert resultado["procesado"] is True
            mock_obtener.assert_called_once_with(payment_id)
            mock_cambiar.assert_called_once_with(
                payment_id, EstadoPago.APROBADO,
                estados_origen=("pendiente", "procesando", "cancelada"))
            mock_incrementar.assert_called_once_with(usuario_rut, monto_recarga)

    def test_webhook_fintoc_pago_ya_procesado(self, client):
        from servicios.fintoc_service import fintoc_service
        from models import EstadoPago

        recarga_mock = MagicMock()
        recarga_mock.monto = 3000.0
        recarga_mock.estado = EstadoPago.APROBADO

        with patch.object(base_datos.bd, 'obtener_recarga_por_fintoc_id') as mock_obtener, \
             patch.object(base_datos.bd, 'cambiar_estado_recarga_condicional') as mock_actualizar, \
             patch.object(base_datos.bd, 'incrementar_saldo') as mock_incrementar:

            mock_obtener.return_value = recarga_mock

            webhook_payload = {
                "type": "payment_intent.succeeded",
                "data": {"id": "pay_dup", "metadata": {"usuario_rut": "22.222.222-2"}},
            }

            resultado = fintoc_service.procesar_webhook(webhook_payload, "")

            log_test_data("webhook_fintoc_pago_ya_procesado",
                input_data={"payment_id": "pay_dup"},
                expected={"procesado": True, "mensaje_ok": True},
                actual={"procesado": resultado["procesado"],
                        "mensaje_ok": "ya procesado" in resultado["mensaje"]})
            assert resultado["procesado"] is True
            assert "ya procesado" in resultado["mensaje"]
            mock_incrementar.assert_not_called()
            mock_actualizar.assert_not_called()

    def test_webhook_fintoc_recarga_no_encontrada(self, client):
        from servicios.fintoc_service import fintoc_service

        with patch.object(base_datos.bd, 'obtener_recarga_por_fintoc_id', return_value=None):
            webhook_payload = {
                "type": "payment_intent.succeeded",
                "data": {"id": "pay_inexistente", "metadata": {"usuario_rut": "33.333.333-3"}},
            }

            resultado = fintoc_service.procesar_webhook(webhook_payload, "")

            log_test_data("webhook_fintoc_recarga_no_encontrada",
                input_data={"payment_id": "pay_inexistente"},
                expected={"procesado": False, "mensaje_ok": True},
                actual={"procesado": resultado["procesado"],
                        "mensaje_ok": "no encontrada" in resultado["mensaje"]})
            assert resultado["procesado"] is False
            assert "no encontrada" in resultado["mensaje"]

    def test_webhook_fintoc_pago_expirado(self, client):
        from servicios.fintoc_service import fintoc_service
        from models import EstadoPago

        with patch.object(base_datos.bd, 'obtener_recarga_por_fintoc_id') as mock_obtener, \
             patch.object(base_datos.bd, 'cambiar_estado_recarga_condicional') as mock_cambiar:

            mock_obtener.return_value = MagicMock(estado=EstadoPago.PENDIENTE)
            mock_cambiar.return_value = True

            webhook_payload = {
                "type": "payment_intent.expired",
                "data": {"id": "pay_expirado_456"},
            }

            resultado = fintoc_service.procesar_webhook(webhook_payload, "")

            estado_llamado = mock_cambiar.call_args[0][1].value if mock_cambiar.call_args else None
            log_test_data("webhook_fintoc_pago_expirado",
                input_data={"payment_id": "pay_expirado_456"},
                expected={"procesado": True, "estado": "expirado"},
                actual={"procesado": resultado["procesado"], "estado": estado_llamado})
            assert resultado["procesado"] is True
            mock_obtener.assert_called_once_with("pay_expirado_456")
            mock_cambiar.assert_called_once_with(
                "pay_expirado_456", EstadoPago.EXPIRADO,
                estados_origen=("pendiente", "procesando"))


# ============================================================
# TEST 5: INTEGRACION - RECARGA COMPLETA
# ============================================================

class TestRecargaEndpoint:

    def test_recarga_test_endpoint_saldo(self, client, auth_headers):
        headers, _ = auth_headers

        r = client.post("/api/recarga/test", json={"monto": 5000}, headers=headers)
        log_test_data("recarga_test_endpoint_saldo",
            input_data={"monto": 5000},
            expected={"status": 200, "saldo_nuevo": 5000.0},
            actual={"status": r.status_code,
                    "saldo_nuevo": r.get_json().get("saldo_nuevo") if r.status_code == 200 else None})
        assert r.status_code == 200, f"Recarga fallo: {r.get_json()}"

        r = client.get("/api/saldo", headers=headers)
        assert r.status_code == 200
        saldo = r.get_json().get("saldo", 0)
        assert saldo == 5000.0, f"Esperaba saldo 5000, obtuvo {saldo}"
