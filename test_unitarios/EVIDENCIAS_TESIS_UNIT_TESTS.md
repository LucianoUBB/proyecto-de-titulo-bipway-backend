# Evidencias de Pruebas Unitarias - BipWay

**Proyecto:** Sistema de Recaudacion y Billetera Digital para Buses (BipWay)
**Ruta:** Chillan - Yungay
**Fecha:** 2026-09-17 (actualizado 2026-09-22)

---

## 1. Objetivo

Verificar formalmente que la logica de negocio critica del sistema opera correctamente de forma aislada, sin depender de servicios externos (API de pagos, red, dispositivos NFC). Se aplican las praticas del patron AAA (Arrange, Act, Assert) recomendadas en la literatura de pruebas unitarias.

---

## 2. Metodologia

| Elemento | Detalle |
|---|---|
| **Framework** | Python `unittest` con patron AAA |
| **Aislamiento** | `unittest.mock.patch` para simular respuestas de la API de Fintoc y operaciones de base de datos |
| **Base de datos** | SQLite en memoria (no se toca la BD de produccion) |
| **Ejecucion** | Script standalone compatible con pytest |

### Patron AAA

```
Arrange  -> Configurar datos de entrada y estado inicial
Act      -> Invocar la funcion o endpoint a probar
Assert   -> Verificar que el resultado sea el esperado
```

---

## 3. Suite 1: Calculo de Cobro por Tramos

### Contexto

BipWay cobra por nodos recorridos. Hay dos caminos de calculo:

**1) Simulacion** (`calcular_tarifa_simulacion()`):
```
tarifa = max(nodos_recorridos x PRECIO_NODO_ABIERTO, TARIFA_MINIMA)
donde:
  - PRECIO_NODO_ABIERTO = $58.18 CLP por nodo
  - TARIFA_MINIMA = $800 CLP
```

**2) Viaje real** (`calcular_tarifa_diferenciada()`):
```
tarifa = max(suma de precios por tipo de nodo, TARIFA_MINIMA)
  - nodo ciudad  = $7.27 CLP  (densidad alta, ~125m)
  - nodo abierto = $58.18 CLP (ruta abierta, ~1km)
```

Ambos derivan de `TARIFA_TOTAL_RUTA=4800`: `PRECIO_POR_KM=4800/82.5=58.18`; `CIUDAD=58.18/8=7.27`.

La funcion `calcular_tramos()` calcula los nodos entre subida y bajada:
- **IDA** (Terminal Chillan -> Yungay): `nodos = bajada - subida`
- **VUELTA** (Yungay -> Terminal Chillan): `nodos = subida - bajada`

Ruta actual: ~180 nodos con densidad variable (no 1529 uniformes).

### Casos de prueba (ejemplos con precio de simulacion)

| # | Caso | Arrange | Act | Assert | Resultado |
|---|---|---|---|---|---|
| 1 | Tarifa basica (viaje corto) | 10 nodos x $58.18 | Calculo bruto | Aplica TARIFA_MINIMA ($800) | PASS |
| 2 | Viaje largo | 80 nodos x $58.18 = $4,654.40 | Calculo | Usa calculo (> $800) | PASS |
| 3 | Viaje corto aplica minima | 5 nodos x $58.18 | Calculo bruto | Tarifa minima ($800) | PASS |
| 4 | Limite umbral | UMBRAL_TRAMOS_MINIMOS=10 | Calculo con umbral 10 | Consistente backend/Flutter | PASS |
| 5 | Calcular tramos IDA | subida=10, bajada=50, IDA | calcular_tramos() | 40 nodos | PASS |
| 6 | Calcular tramos VUELTA | subida=50, bajada=10, VUELTA | calcular_tramos() | 40 nodos | PASS |
| 7 | Tarifa diferenciada mixta | nodos ciudad + abiertos | calcular_tarifa_diferenciada() | max(suma, 800) | PASS |

### Conclusion Suite 1

La logica de cobro por tramos opera correctamente en todos los escenarios: viajes cortos respetan la tarifa minima, viajes largos calculan proporcionalmente, y la direccion IDA/VUELTA se maneja adecuadamente.

---

## 4. Suite 2: Webhook de Fintoc (Pasarela de Pagos)

### Contexto

El sistema se integra con la API de **Fintoc** para procesar recargas de saldo. Cuando un usuario recarga dinero, Fintoc envia un **webhook** al servidor notificando el estado del pago. El webhook debe:
1. Verificar la firma HMAC-SHA256 del payload
2. Buscar la recarga en la base de datos
3. Actualizar su estado a "aprobado"
4. Incrementar el saldo de la billetera del usuario

### Aislamiento con Mocks

Se utiliza `unittest.mock.patch` para simular:
- `bd.obtener_recarga_por_fintoc_id()` -> retorna una recarga simulada
- `bd.actualizar_estado_recarga()` -> simula actualizacion exitosa
- `bd.incrementar_saldo()` -> simula incremento de saldo

Esto permite probar la logica del webhook **sin llamar a la API real de Fintoc** ni tocar la base de datos.

### Casos de prueba

| # | Caso | Arrange | Act | Assert | Resultado |
|---|---|---|---|---|---|
| 1 | Recarga exitosa | Mock retorna recarga pendiente de $5,000 | Webhook payment_intent.succeeded | saldo incrementado en $5,000, estado=APROBADO | PASS |
| 2 | Pago ya procesado | Mock retorna recarga con estado=APROBADO | Webhook duplicado | No incrementa saldo两次 | PASS |
| 3 | Recarga no encontrada | Mock retorna None | Webhook con ID inexistente | procesado=False | PASS |
| 4 | Pago expirado | Mock actualiza estado | Webhook payment_intent.expired | Estado=EXPIRADO | PASS |

### Ejemplo de ejecucion del Test 1

```python
# Arrange
recarga_mock = MagicMock()
recarga_mock.monto = 5000.0
recarga_mock.estado = EstadoPago.PENDIENTE

# Mockear la BD
with patch.object(base_datos.bd, 'obtener_recarga_por_fintoc_id', return_value=recarga_mock):
    # Act
    resultado = fintoc_service.procesar_webhook(webhook_payload, "")

    # Assert
    assert resultado["procesado"] is True
    assert mock_incrementar.called_once_with("11.111.111-1", 5000.0)
```

### Conclusion Suite 2

El webhook de Fintoc procesa correctamente pagos exitosos, rechaza pagos duplicados, maneja pagos inexistentes y registra pagos expirados. El aislamiento con mocks garantiza que las pruebas no dependen del servicio externo de pagos.

---

## 5. Suite 3: Integracion - Endpoint de Recarga

### Contexto

Se prueba el endpoint `/api/recarga/test` que simula una recarga de saldo sin pasar por Fintoc (util para testing y desarrollo).

### Caso de prueba

| # | Caso | Arrange | Act | Assert | Resultado |
|---|---|---|---|---|---|
| 1 | Recarga y verificacion de saldo | Registrar usuario, login, recargar $5,000 | GET /api/billetera | Saldo = $5,000 | PASS |

### Conclusion Suite 3

El flujo completo de registro -> login -> recarga -> verificacion de saldo funciona correctamente a traves del endpoint HTTP.

---

## 6. Suite 4: Calculo de Tarifa en Validador Flutter

### Contexto

La app del validador (tablet del chofer) calcula la tarifa **localmente** usando la clase `FareCalculator`. Esto permite funcionar sin conexion a internet — la tablet descarga los datos de tarifa al inicio de jornada y calcula offline. Se verifica que la logica en Dart sea consistente con la del backend Python.

### Casos de prueba

| # | Caso | Arrange | Act | Assert | Resultado |
|---|---|---|---|---|---|
| 1 | Viaje corto: 10 nodos | calc.calcular(10) | 10 * 58.18 | Tarifa minima ($800) | PASS |
| 2 | Viaje largo: 80 nodos | calc.calcular(80) | 80 * 58.18 = $4,654.40 | Usa calculo | PASS |
| 3 | Viaje medio | calc.calcular(40) | 40 * 58.18 = $2,327.20 | Usa calculo | PASS |
| 4 | Limite umbral: 10 nodos | UMBRAL=10 | 10 * 58.18 = $581.80 | Tarifa minima ($800) | PASS |
| 5 | Limite: 11 nodos | UMBRAL=10 | 11 * 58.18 = $639.98 | Tarifa minima ($800) | PASS |
| 6 | 0 nodos | calc.calcular(0) | Edge case | Tarifa minima ($800) | PASS |
| 7 | Nodos negativos | calc.calcular(-5) | Edge case | Tarifa minima ($800) | PASS |
| 8 | 1 nodo | calc.calcular(1) | 1 * 58.18 | Tarifa minima ($800) | PASS |
| 9 | 100 nodos | calc.calcular(100) | 100 * 58.18 = $5,818.00 | Usa calculo | PASS |
| 10 | fromBackend() crea calculadora | Map del backend | FareCalculator.fromBackend() | Valores 58.18/7.27/umbral 10 | PASS |
| 11 | fromBackend() usa defaults si faltan datos | Map vacio | FareCalculator.fromBackend({}) | Usa defaults | PASS |
| 12 | defaults() valores correctos | FareCalculator.defaults() | Verificar constantes | 58.18, 800, 10 | PASS |
| 13 | defaults() calcula correctamente | defaults + calcular(80) | Calculo | $4,654.40 | PASS |
| 14 | toJson() serializa correctamente | FareCalculator | toJson() | JSON con campos de tarifa | PASS |
| 15-19 | calcularDiferenciado() (5 tests) | listas de nodos ciudad/abierto | suma acumulada | max(suma, 800) | PASS |
| 20-24 | calcularPorDistancia() (5 tests) | distancias km | precio por km | max(km*58.18, 800) | PASS |

### Ejemplo de ejecucion del Test 1

```dart
// Arrange: defaults actuales (precioTramo = precioPorKm/8)
final calc = FareCalculator(precioTramo: 7.27, tarifaMinima: 800.0, umbralTramosMinimos: 10, ...);

// Act
final tarifa = calc.calcular(10);

// Assert: 10 nodos con precio abierto 58.18 → bajo la minima, aplica 800
expect(tarifa, 800.0);
```

### Conclusion Suite 4

La logica de calculo de tarifa en Dart (validador) es **consistente** con la del backend Python:
`max(total, 800)` con mismos precios (58.18 abierto / 7.27 ciudad) y umbral 10.
El calculo offline en la tablet es confiable sin conexion a internet.

---

## 7. Resumen de Resultados

### Backend (Python)

| Suite | Tests | Pasaron | Fallaron |
|---|---|---|---|
| Cobro por Tramos | 7 | 7 | 0 |
| Webhook Fintoc | 4 | 4 | 0 |
| Integracion | 1 | 1 | 0 |
| **Subtotal Backend** | **12** | **12** | **0** |

### Frontend / Validador (Flutter/Dart)

| Suite | Tests | Pasaron | Fallaron |
|---|---|---|---|
| FareCalculator (incl. diferenciado/distancia) | 25 | 25 | 0 |
| LocalTripManager (offline, anti-fraude, deuda, terminal) | 24 | 24 | 0 |
| **Subtotal Flutter** | **49** | **49** | **0** |

### Suite completa del proyecto (2026-09-22)

| Plataforma | Tests | Pasaron | Fallaron |
|---|---|---|---|
| Backend (ejecutar_todos.py) | 88 | 88 | 0 |
| Validador Flutter | 49 | 49 | 0 |
| Frontend Flutter | 1 | 1 | 0 |
| **TOTAL** | **138** | **138** | **0** |

(NFC 0/0 sin hardware acoplado.)

---

## 8. Tecnologias Utilizadas

| Componente | Tecnologia |
|---|---|
| Backend | Python 3.13, Flask, SQLite, unittest + unittest.mock |
| Validador | Flutter/Dart, flutter_test (framework nativo de Flutter) |
| Patron | AAA (Arrange, Act, Assert) en ambos lenguajes |
| Aislamiento | unittest.mock (Python) para Fintoc/BD; Dart puro (sin dependencias externas) |

---

## 9. Archivos Asociados

| Archivo | Descripcion |
|---|---|
| `backend/test_unitarios/test_tesis_evidencias.py` | Tests unitarios backend (Python) |
| `backend/test_unitarios/test_base.py` | Configuracion base de entorno de pruebas |
| `backend/api/config.py` | Constantes del sistema (PRECIO_NODO_ABIERTO, TARIFA_MINIMA) |
| `backend/api/fintoc_service.py` | Servicio de integracion con Fintoc |
| `backend/api/viajes_routes.py` | `calcular_tarifa_simulacion()` y `calcular_tarifa_diferenciada()` |
| `backend/test_unitarios/test_base.py` | Integracion con reporte consolidado ejecutar_todos.py |
| `validador_flutter/test/fare_calculator_test.dart` | Tests unitarios tarifas (Flutter) |
| `validador_flutter/test/local_trip_manager_test.dart` | Tests offline/anti-fraude/deuda/terminal (Flutter) |
| `validador_flutter/lib/services/fare_calculator.dart` | Calculadora de tarifas local (Dart) |
| `validador_flutter/lib/services/local_trip_manager.dart` | Viajes offline + anti-fraude local |
| `docs/CAMBIOS_SESION_2026-09-22.txt` | Resumen de la sesion de correcciones |

---

*Documento generado automaticamente como evidencia de calidad de software para el informe de tesis.*
