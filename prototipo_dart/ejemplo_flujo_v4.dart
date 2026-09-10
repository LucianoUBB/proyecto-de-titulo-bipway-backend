import 'configuracion.dart';
import 'modulo_logica_v3.dart';
import 'modulo_viaje_v3.dart';
import 'base_datos.dart';

void main() {
  print('═════════════════════════════════════════════════════');
  print('FLUJO v4.0 - Sistema Multi-Rol con Persistencia Local');
  print('═════════════════════════════════════════════════════\n');

  // ─────────────────────────────────────────────────────────
  // PASO 1: Chofer Inicia Jornada
  // ─────────────────────────────────────────────────────────
  print('📍 PASO 1: Chofer Inicia Jornada');
  rutChoferActual = '';
  rutPasajeroActual = '18.765.432-1';
  iniciarJornadaChofer('12.345.678-9', 'BUS-CHILLAN-01');
  print('   Estado Global: rutChoferActual="$rutChoferActual", busAsignadoHoy="$busAsignadoHoy"\n');

  // ─────────────────────────────────────────────────────────
  // PASO 2: Pasajero Sube (Checkpoint 2)
  // ─────────────────────────────────────────────────────────
  print('📍 PASO 2: Pasajero Sube al Bus');
  String tokenSubida = generarTokenQR(busAsignadoHoy, 2);
  print('   Token QR: $tokenSubida');
  
  Viaje viajePasajero = registrarSubida(
    tokenQR: tokenSubida,
    latitudSubida: -36.6098438,
    longitudSubida: -72.0986769,
  );
  
  print('   Viaje Creado: ID=${viajePasajero.id}, RUT=${viajePasajero.rutPasajero}, Tramo=${viajePasajero.tramoSubida}');
  print('   Saldo Pasajero: \$${saldoBilletera.toStringAsFixed(2)}\n');

  // ─────────────────────────────────────────────────────────
  // PASO 3: Auditoría - Viajes en Tránsito
  // ─────────────────────────────────────────────────────────
  print('📍 PASO 3: Auditoría - Viajes Activos en BD');
  List<Viaje> viajesActivos = bd.obtenerViajesActivos();
  for (var v in viajesActivos) {
    print('   └─ RUT: ${v.rutPasajero} | Bus: ${v.idBus} | Tramo: ${v.tramoSubida} | Estado: EN TRÁNSITO');
  }
  print('   Total en tránsito: ${viajesActivos.length}\n');

  // ─────────────────────────────────────────────────────────
  // PASO 4: Pasajero Baja (Checkpoint 5)
  // ─────────────────────────────────────────────────────────
  print('📍 PASO 4: Pasajero Baja del Bus');
  String tokenBajada = generarTokenQR(busAsignadoHoy, 5);
  print('   Token QR: $tokenBajada');
  
  Map<String, dynamic> resultadoBajada = registrarBajada(
    tokenQR: tokenBajada,
    viaje: viajePasajero,
    latitudBajada: -36.6109591,
    longitudBajada: -72.0941010,
  );
  
  print('   ✓ Exito: ${resultadoBajada['exito']}');
  print('   ├─ Tramos: ${resultadoBajada['tramos']}');
  print('   ├─ Tarifa: \$${resultadoBajada['tarifa']}');
  print('   ├─ Saldo Anterior: \$${resultadoBajada['saldoPasajeroAnterior']}');
  print('   ├─ Saldo Nuevo: \$${resultadoBajada['saldoPasajeroNuevo']}');
  print('   └─ Recaudación Bus: \$${resultadoBajada['recaudacionBusAcumulada']}\n');

  // ─────────────────────────────────────────────────────────
  // PASO 5: Chofer Cierra Jornada
  // ─────────────────────────────────────────────────────────
  print('📍 PASO 5: Chofer Cierra Jornada');
  Map<String, dynamic> informe = cerrarJornadaChofer();
  
  print('   ✓ Exito: ${informe['exito']}');
  print('   ├─ Chofer RUT: ${informe['choferRut']}');
  print('   ├─ Bus ID: ${informe['busId']}');
  print('   └─ Recaudación Total: \$${informe['recaudacionTotal']}\n');

  // ─────────────────────────────────────────────────────────
  // PASO 6: Auditoría Final - Base de Datos Completa
  // ─────────────────────────────────────────────────────────
  print('📍 PASO 6: Auditoría Final - Contenido de BD');
  print('\n   ┌─ TABLA VIAJES ─────────────────────────────────┐');
  for (var registro in bd.tablaBD_viajes) {
    print('   │ ID: ${registro['id']}');
    print('   │ ├─ RUT Pasajero: ${registro['rut_pasajero']}');
    print('   │ ├─ Bus: ${registro['id_bus']}');
    print('   │ ├─ Tramo Subida→Bajada: ${registro['tramo_subida']}→${registro['tramo_final']}');
    print('   │ ├─ Costo: \$${registro['costo_viaje']}');
    print('   │ ├─ Estado: ${registro['esta_viajando'] == 1 ? 'EN TRÁNSITO' : 'FINALIZADO'}');
    print('   │ └─ Timestamp: ${registro['timestamp']}');
  }
  print('   └────────────────────────────────────────────────┘');

  print('\n   ┌─ TABLA JORNADAS ───────────────────────────────┐');
  for (var registro in bd.tablaBD_jornadas) {
    print('   │ ID: ${registro['id']}');
    print('   │ ├─ RUT Chofer: ${registro['rut_chofer']}');
    print('   │ ├─ Bus: ${registro['id_bus']}');
    print('   │ ├─ Recaudación: \$${registro['recaudacion_total']}');
    print('   │ └─ Fecha: ${registro['fecha']}');
  }
  print('   └────────────────────────────────────────────────┘\n');

  print('═════════════════════════════════════════════════════');
  print('FIN DEL FLUJO v4.0');
  print('═════════════════════════════════════════════════════');
}
