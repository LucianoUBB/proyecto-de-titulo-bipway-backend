// ============================================================================
// ARCHIVO: ejemplo_flujo_v3_roles.dart
// PROPÓSITO: Demostración completa del sistema v3.0 con roles (Pasajero y Chofer)
// ============================================================================
// Este archivo demuestra:
// 1. Un chofer abriendo turno
// 2. Múltiples pasajeros subiendo y bajando
// 3. El sistema acumulando recaudación
// 4. El chofer cerrando turno
//
// FLUJO SIMULADO:
//   Chofer inicia → Pasajero 1 sube/baja → Pasajero 2 sube/baja → Chofer cierra
// ============================================================================

import 'configuracion.dart';
import 'modulo_viaje.dart';
import 'modulo_logica.dart';

void main() {
  print("╔═══════════════════════════════════════════════════════════════╗");
  print("║  EJEMPLO v3.0: SISTEMA DE ROLES (PASAJERO + CHOFER)          ║");
  print("╚═══════════════════════════════════════════════════════════════╝");
  print("");

  // =========================================================================
  // ESCENARIO: Un día laboral completo
  // =========================================================================
  // Chofer "Juan Pérez" (RUT 12.345.678-9) maneja el BUS_RUTA_42_001
  // Dos pasajeros hacen viajes durante el día
  // =========================================================================

  // =========================================================================
  // ETAPA 1: CHOFER ABRE TURNO (INICIO DE JORNADA)
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ ETAPA 1: CHOFER ABRE TURNO (7:00 AM)                         │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  // El chofer inicia sesión con su RUT y el bus que le asignaron
  String rutChofer = "12.345.678-9";
  String busDelDia = "BUS_RUTA_42_001";

  // Llamamos a iniciarJornadaChofer()
  iniciarJornadaChofer(rutChofer, busDelDia);
  print("");

  // =========================================================================
  // ETAPA 2: PRIMER PASAJERO SUBE Y BAJA
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ ETAPA 2: PRIMER PASAJERO VIAJA (7:15 AM)                     │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  // PASAJERO 1: María con RUT 15.234.567-8
  String rutPasajero1 = "15.234.567-8";
  double latSubida1 = -36.6070;
  double lngSubida1 = -72.1033;
  double latBajada1 = -36.6140;
  double lngBajada1 = -72.1116;

  print("📍 PASAJERO 1: RUT $rutPasajero1");
  print("");

  // SUBIDA
  print("ACCIÓN: Pasajero escanea QR de SUBIDA");
  Viaje viaje1 = registrarSubida(
    rutPasajero: rutPasajero1,
    latitudSubida: latSubida1,
    longitudSubida: lngSubida1,
  );
  print("");
  print("Estado del viaje:");
  print(viaje1.toString());
  print("");

  // VIAJE (solo espera)
  print("Pasajero viajando...");
  print("");

  // BAJADA
  print("ACCIÓN: Pasajero escanea QR de BAJADA");
  Map<String, dynamic> resultado1 = registrarBajada(
    viaje: viaje1,
    latitudBajada: latBajada1,
    longitudBajada: lngBajada1,
  );

  // Extraemos información del resultado
  double tarifa1 = resultado1['tarifa'];
  double saldoNuevo1 = resultado1['saldoPasajeroNuevo'];
  double recaudacionAcum1 = resultado1['recaudacionBusAcumulada'];

  print("✓ VIAJE 1 COMPLETADO");
  print("  Pasajero pagó: \$$tarifa1");
  print("  Saldo del pasajero: \$$saldoNuevo1");
  print("  Recaudación acumulada del bus: \$$recaudacionAcum1");
  print("");

  // =========================================================================
  // ETAPA 3: SEGUNDO PASAJERO SUBE Y BAJA
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ ETAPA 3: SEGUNDO PASAJERO VIAJA (8:30 AM)                    │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  // PASAJERO 2: Carlos con RUT 18.765.432-1
  String rutPasajero2 = "18.765.432-1";
  double latSubida2 = -36.6100;
  double lngSubida2 = -72.1045;
  double latBajada2 = -36.6180;
  double lngBajada2 = -72.1140;

  print("📍 PASAJERO 2: RUT $rutPasajero2");
  print("");

  // SUBIDA
  print("ACCIÓN: Pasajero escanea QR de SUBIDA");
  Viaje viaje2 = registrarSubida(
    rutPasajero: rutPasajero2,
    latitudSubida: latSubida2,
    longitudSubida: lngSubida2,
  );
  print("");
  print("Estado del viaje:");
  print(viaje2.toString());
  print("");

  // VIAJE (solo espera)
  print("Pasajero viajando...");
  print("");

  // BAJADA
  print("ACCIÓN: Pasajero escanea QR de BAJADA");
  Map<String, dynamic> resultado2 = registrarBajada(
    viaje: viaje2,
    latitudBajada: latBajada2,
    longitudBajada: lngBajada2,
  );

  // Extraemos información del resultado
  double tarifa2 = resultado2['tarifa'];
  double saldoNuevo2 = resultado2['saldoPasajeroNuevo'];
  double recaudacionAcum2 = resultado2['recaudacionBusAcumulada'];

  print("✓ VIAJE 2 COMPLETADO");
  print("  Pasajero pagó: \$$tarifa2");
  print("  Saldo del pasajero (si fuera el mismo): \$$saldoNuevo2");
  print("  Recaudación acumulada del bus: \$$recaudacionAcum2");
  print("");

  // =========================================================================
  // ETAPA 4: CHOFER CIERRA TURNO (FIN DE JORNADA)
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ ETAPA 4: CHOFER CIERRA TURNO (5:00 PM)                       │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  print("ACCIÓN: Chofer presiona 'Cerrar Jornada' en la tablet");
  print("");

  // Llamamos a cerrarJornadaChofer()
  Map<String, dynamic> resultadoCierre = cerrarJornadaChofer();

  // Extraemos información del cierre
  bool exitoCierre = resultadoCierre['exito'];
  String rutChoferCierre = resultadoCierre['rutChofer'];
  String busCierre = resultadoCierre['busId'];
  double totalRecaudado = resultadoCierre['recaudacionTotal'];
  String mensajeCierre = resultadoCierre['mensaje'];

  print(mensajeCierre);
  print("");

  // =========================================================================
  // ETAPA 5: RESUMEN FINAL DE LA JORNADA
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ RESUMEN FINAL DE LA JORNADA (v3.0)                           │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  print("📊 ESTADÍSTICAS:");
  print("  Chofer:                          $rutChoferCierre");
  print("  Bus:                             $busCierre");
  print("  Pasajeros atendidos:             2");
  print("  Viajes completados:              2");
  print("  Promedio por viaje:              \$${(totalRecaudado / 2).toStringAsFixed(2)}");
  print("");

  print("💰 DINERO:");
  print("  Tarifa viaje 1:                  \$$tarifa1");
  print("  Tarifa viaje 2:                  \$$tarifa2");
  print("  ─────────────────────────────────────────");
  print("  TOTAL RECAUDADO HOY:             \$${totalRecaudado.toStringAsFixed(2)}");
  print("");

  print("🔐 AUDITORÍA:");
  print("  Jornada cerrada exitosamente:    $exitoCierre");
  print("  Variables globales limpiadas:    Sí");
  print("  Estado para nueva jornada:       LISTO");
  print("");

  // =========================================================================
  // ETAPA 6: VALIDACIÓN - INTENTAR CERRAR SIN ABRIR
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ VALIDACIÓN: Intentar cerrar jornada SIN abrir                │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  Map<String, dynamic> resultadoError = cerrarJornadaChofer();
  print("Resultado: ${resultadoError['mensaje']}");
  print("");

  // =========================================================================
  // ETAPA 7: VALIDACIÓN - INTENTAR ABRIR CON DATOS VACÍOS
  // =========================================================================
  print("┌───────────────────────────────────────────────────────────────┐");
  print("│ VALIDACIÓN: Intentar abrir jornada con datos vacíos          │");
  print("└───────────────────────────────────────────────────────────────┘");
  print("");

  iniciarJornadaChofer("", "");
  print("");

  print("╔═══════════════════════════════════════════════════════════════╗");
  print("║ FIN DE LA DEMOSTRACIÓN v3.0                                  ║");
  print("║ Sistema de Roles: Pasajero ↔ Chofer ✓                        ║");
  print("╚═══════════════════════════════════════════════════════════════╝");
}

// ============================================================================
// CÓMO EJECUTAR:
// ============================================================================
// $ dart ejemplo_flujo_v3_roles.dart
//
// RESULTADO ESPERADO:
// - Chofer abre turno (recaudación = $0)
// - Pasajero 1 paga $300 (recaudación = $300)
// - Pasajero 2 paga $250 (recaudación = $550)
// - Chofer cierra turno (muestra total $550)
// - Validaciones demuestran el manejo de errores
// ============================================================================
