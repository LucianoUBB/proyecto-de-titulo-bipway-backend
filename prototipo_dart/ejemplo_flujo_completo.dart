// ============================================================================
// ARCHIVO: ejemplo_flujo_completo.dart
// PROPÓSITO: Demostración de uso integrado de los tres módulos (v2.0)
// ============================================================================
// Este archivo NO va en producción. Es solo para que veas cómo
// se usan juntos configuracion.dart, modulo_viaje.dart y modulo_logica.dart
// con la NUEVA estrategia de CHECKPOINTS (sin Haversine).
//
// CAMBIOS EN v2.0:
// - Sistema de checkpoints en lugar de distancia Haversine
// - Billetera con saldo simulado
// - Muestra de saldo antes y después del viaje
// ============================================================================

import 'configuracion.dart';
import 'modulo_viaje.dart';
import 'modulo_logica.dart';

// ============================================================================
// FUNCIÓN: main()
// ============================================================================
// En Dart, main() es la función que se ejecuta primero cuando corre el programa.
// ============================================================================
void main() {
  print("╔═══════════════════════════════════════════════════════════════╗");
  print("║  EJEMPLO v2.0: RECAUDO CON CHECKPOINTS (OFFLINE - OSM)       ║");
  print("╚═══════════════════════════════════════════════════════════════╝");
  print("");

  // =========================================================================
  // ESCENARIO: Un pasajero sube en el tramo 2 y baja en el tramo 8
  // =========================================================================

  // DATOS DE ENTRADA: Información del bus
  String idBusSimulado = "BUS_RUTA_42_001";

  // DATOS DE ENTRADA: Coordenadas de SUBIDA
  // Simular que el pasajero sube en un lugar cercano al TRAMO 2
  // (ligeramente diferente para demostrar la búsqueda de tramo cercano)
  double latitudSubida = -36.6070;
  double longitudSubida = -72.1033;

  // DATOS DE ENTRADA: Coordenadas de BAJADA
  // Simular que el pasajero baja en un lugar cercano al TRAMO 8
  double latitudBajada = -36.6140;
  double longitudBajada = -72.1116;

  print("📍 DATOS SIMULADOS:");
  print("   Bus:               $idBusSimulado");
  print("   Pos. Subida GPS:   ($latitudSubida, $longitudSubida)");
  print("   Pos. Bajada GPS:   ($latitudBajada, $longitudBajada)");
  print("   (Sistema buscará checkpoints cercanos)");
  print("");

  // =========================================================================
  // PASO 1: REGISTRAR SUBIDA
  // =========================================================================
  print("┌─────────────────────────────────────────────────────────────┐");
  print("│ PASO 1: PASAJERO ESCANEA QR DE SUBIDA                      │");
  print("└─────────────────────────────────────────────────────────────┘");
  print("");

  // Llamamos a registrarSubida() que retorna un objeto Viaje inicializado
  Viaje miViaje = registrarSubida(
    idBus: idBusSimulado,
    latitudSubida: latitudSubida,
    longitudSubida: longitudSubida,
  );

  // Mostramos el estado del viaje después de la subida
  print("Estado del viaje después de SUBIDA:");
  print(miViaje.toString());

  print("\n");

  // =========================================================================
  // PASO 2: PASAJERO VIAJA (simulado - no hay código, solo tiempo pasa)
  // =========================================================================
  print("┌─────────────────────────────────────────────────────────────┐");
  print("│ PASO 2: PASAJERO VIAJA EN EL BUS...                        │");
  print("│ (Esperando a que llegue el destino)                        │");
  print("└─────────────────────────────────────────────────────────────┘");
  print("");

  // En una app real, aquí pasaría tiempo y el bus recorrería la ruta.
  // Por ahora, solo imprimimos que está viajando.
  print("   Estado: ${miViaje.estaViajando ? '✅ EN TRÁNSITO' : '❌ NO VIAJANDO'}");
  print("");

  // =========================================================================
  // PASO 3: REGISTRAR BAJADA
  // =========================================================================
  print("┌─────────────────────────────────────────────────────────────┐");
  print("│ PASO 3: PASAJERO ESCANEA QR DE BAJADA                      │");
  print("└─────────────────────────────────────────────────────────────┘");
  print("");

  // Llamamos a registrarBajada() que:
  // - Valida que haya viaje activo
  // - Busca el tramo final más cercano
  // - Calcula tramos recorridos (resta de índices)
  // - Calcula tarifa final
  // - RESTA del saldo de billetera
  // - Retorna un Map con todos los resultados
  Map<String, dynamic> resultado = registrarBajada(
    viaje: miViaje,
    latitudBajada: latitudBajada,
    longitudBajada: longitudBajada,
  );

  // =========================================================================
  // PASO 4: MOSTRAR RESULTADOS
  // =========================================================================
  print("┌─────────────────────────────────────────────────────────────┐");
  print("│ RESULTADOS DEL CÁLCULO DE TARIFA                           │");
  print("└─────────────────────────────────────────────────────────────┘");
  print("");

  // Extraemos los datos del mapa de resultados
  bool exitoOperacion = resultado['exito'];
  int tramoInicio = resultado['tramoInicio'];
  int tramoFinal = resultado['tramoFinal'];
  int tramosCalculados = resultado['tramos'];
  double tarifaFinal = resultado['tarifa'];
  double saldoAnterior = resultado['saldoAnterior'];
  double saldoNuevo = resultado['saldoNuevo'];
  String mensaje = resultado['mensaje'];

  // Mostramos un resumen legible
  if (exitoOperacion) {
    print("✅ OPERACIÓN EXITOSA");
    print("");
    print("Resumen de viaje:");
    print("  • Tramo de subida:     $tramoInicio");
    print("  • Tramo de bajada:     $tramoFinal");
    print("  • Tramos recorridos:   $tramosCalculados");
    print("  • Precio por tramo:    \$${PRECIO_TRAMO.toStringAsFixed(2)}");
    print("  • TARIFA TOTAL:        \$$tarifaFinal");
    print("");
    print("Transacción de billetera:");
    print("  • Saldo anterior:      \$${saldoAnterior.toStringAsFixed(2)}");
    print("  • Costo del viaje:     -\$$tarifaFinal");
    print("  • Saldo actual:        \$${saldoNuevo.toStringAsFixed(2)}");
  } else {
    print("❌ ERROR EN LA OPERACIÓN");
    print(mensaje);
  }

  print("");

  // Estado final del viaje
  print("Estado del viaje después de BAJADA:");
  print(miViaje.toString());

  // =========================================================================
  // PASO 5: DEMOSTRACIÓN DE VALIDACIÓN (Intento de bajada sin subida)
  // =========================================================================
  print("┌─────────────────────────────────────────────────────────────┐");
  print("│ VALIDACIÓN: Intentar bajada SIN subida previa              │");
  print("└─────────────────────────────────────────────────────────────┘");
  print("");

  // Creamos un viaje pero con estaViajando = false (como si ya bajó)
  Viaje viajeFalso = Viaje(
    idBus: "BUS_TEST",
    latitudSubida: -36.0,
    longitudSubida: -72.0,
    estaViajando: false, // ← INTENCIONALMENTE FALSE
  );

  // Intentamos registrar una bajada en este viaje inválido
  Map<String, dynamic> resultadoError = registrarBajada(
    viaje: viajeFalso,
    latitudBajada: -36.1,
    longitudBajada: -72.1,
  );

  // Mostramos que el sistema detectó el error
  print("Resultado de validación:");
  print("  • ¿Éxito?: ${resultadoError['exito']}");
  print("  • Mensaje: ${resultadoError['mensaje']}");

  print("");

  // =========================================================================
  // PASO 6: MOSTRAR ESTADO FINAL DE LA BILLETERA GLOBAL
  // =========================================================================
  print("┌─────────────────────────────────────────────────────────────┐");
  print("│ ESTADO FINAL DE LA BILLETERA GLOBAL                        │");
  print("└─────────────────────────────────────────────────────────────┘");
  print("");
  print("La variable global 'saldoBilletera' ahora es: \$${saldoBilletera.toStringAsFixed(2)}");
  print("(Se actualizó después de cada viaje)");
  print("");

  print("╔═══════════════════════════════════════════════════════════════╗");
  print("║ FIN DE LA DEMOSTRACIÓN (v2.0 - CHECKPOINTS)                  ║");
  print("╚═══════════════════════════════════════════════════════════════╝");
}

// ============================================================================
// CÓMO EJECUTAR ESTE ARCHIVO EN FLUTTER:
// ============================================================================
// En una app Flutter real, no usarías main() así. En su lugar, usarías:
//
// void main() {
//   runApp(MiApp());
// }
//
// Y luego dentro de los handlers de botones, llamarías a las funciones
// de modulo_logica.dart cuando el usuario escanea QR.
//
// Pero para testing rápido desde línea de comandos Dart puro:
//   $ dart ejemplo_flujo_completo.dart
//
// ============================================================================
// CAMBIOS EN v2.0:
// ============================================================================
// ✅ No calcula distancia Haversine
// ✅ Busca checkpoints cercanos con búsqueda simple
// ✅ Calcula tramos por resta de índices (8 - 2 = 6 tramos)
// ✅ Actualiza y muestra saldo de billetera
// ✅ Mensaje mejorado con información de billetera
// ============================================================================
