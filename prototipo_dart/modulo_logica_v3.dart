// modulo_logica_v3.dart (Versión Actualizada con Tarifa Mínima)
import 'configuracion.dart';
import 'modulo_viaje_v3.dart';
import 'base_datos.dart';

final bd = BaseDatos();

// Abre el turno del chofer y setea la máquina
void iniciarJornadaChofer(String rut, String idBus) {
  if (rut.trim().isEmpty || idBus.trim().isEmpty) {
    print("❌ ERROR: RUT de chofer o ID de bus no pueden estar vacíos.");
    return;
  }
  rutChoferActual = rut;
  busAsignadoHoy = idBus;
  recaudacionDiariaBus = 0.0;
  print("🚌 Jornada Iniciada - Chofer: $rutChoferActual | Bus: $busAsignadoHoy");
}

// Cierra el turno del chofer y retorna un informe de recaudación
Map<String, dynamic> cerrarJornadaChofer() {
  if (rutChoferActual.isEmpty) {
    return {'exito': false, 'mensaje': 'No hay ninguna jornada activa para cerrar.'};
  }
  bd.insertarJornada(rutChoferActual, busAsignadoHoy, recaudacionDiariaBus);
  Map<String, dynamic> informe = {
    'exito': true,
    'choferRut': rutChoferActual,
    'busId': busAsignadoHoy,
    'recaudacionTotal': recaudacionDiariaBus,
    'mensaje': 'Jornada cerrada exitosamente.'
  };
  rutChoferActual = "";
  busAsignadoHoy = "";
  recaudacionDiariaBus = 0.0;
  return informe;
}

// Busca el checkpoint más cercano
int buscarTramoCercano(double lat, double lon) {
  int tramoMasCercano = 1;
  double distanciaMinima = 999999.0;

  // Nota: Asegúrate de tener acceso a la lista de checkpoints
  for (var checkpoint in checkpointsRutaActiva) {
    double diffLat = (checkpoint['lat'] - lat).abs();
    double diffLng = (checkpoint['lng'] - lon).abs();
    double sumaDiferencias = diffLat + diffLng;

    if (sumaDiferencias < distanciaMinima) {
      distanciaMinima = sumaDiferencias;
      tramoMasCercano = checkpoint['tramo'];
    }
  }
  return tramoMasCercano;
}

// Genera token QR
String generarTokenQR(String idBus, int tramoActual) {
  int timestamp = DateTime.now().millisecondsSinceEpoch ~/ 1000;
  return '$idBus|$tramoActual|$timestamp';
}

// Valida token QR
Map<String, dynamic> validarTokenQR(String token, String idBusEsperado) {
  try {
    List<String> partes = token.split('|');
    if (partes.length != 3) return {'exito': false, 'mensaje': 'Token QR malformado.'};
    
    String idBusToken = partes[0];
    int timestampToken = int.parse(partes[2]);
    
    if (idBusToken != idBusEsperado) return {'exito': false, 'mensaje': 'Token QR pertenece a otro bus.'};
    
    int ahora = DateTime.now().millisecondsSinceEpoch ~/ 1000;
    if ((ahora - timestampToken) > 8) return {'exito': false, 'mensaje': 'Token QR expirado.'};
    
    return {'exito': true};
  } catch (e) {
    return {'exito': false, 'mensaje': 'Error al validar token QR: $e'};
  }
}

// Registra subida del pasajero
Viaje registrarSubida({required String tokenQR, required double latitudSubida, required double longitudSubida}) {
  String idBusActual = busAsignadoHoy.isEmpty ? ID_BUS_DEFECTO : busAsignadoHoy;
  Map<String, dynamic> validacion = validarTokenQR(tokenQR, idBusActual);
  
  if (!validacion['exito']) throw Exception('Subida rechazada: ${validacion['mensaje']}');
  
  int tramoDetectado = buscarTramoCercano(latitudSubida, longitudSubida);
  
  Viaje viaje = Viaje(
    rutPasajero: rutPasajeroActual,
    idBus: idBusActual,
    latitudSubida: latitudSubida,
    longitudSubida: longitudSubida,
    tramoSubida: tramoDetectado,
  );
  
  int viajeId = bd.insertarViaje(viaje);
  viaje.id = viajeId;
  return viaje;
}

// Registra bajada y aplica lógica de tarifa mínima
Map<String, dynamic> registrarBajada({
  required String tokenQR,
  required Viaje viaje,
  required double latitudBajada,
  required double longitudBajada,
}) {
  if (!viaje.estaViajando) {
    return {'exito': false, 'mensaje': 'Error: Este viaje ya fue finalizado.'};
  }
  
  String idBusActual = busAsignadoHoy.isEmpty ? ID_BUS_DEFECTO : busAsignadoHoy;
  Map<String, dynamic> validacion = validarTokenQR(tokenQR, idBusActual);
  
  if (!validacion['exito']) {
    return {'exito': false, 'mensaje': 'Bajada rechazada: ${validacion['mensaje']}'};
  }

  int tramoFinal = buscarTramoCercano(latitudBajada, longitudBajada);
  int tramosRecorridos = (tramoFinal - viaje.tramoSubida).abs();
  if (tramosRecorridos == 0) tramosRecorridos = 1;

  // --- LÓGICA ACTUALIZADA DE TARIFA ---
  double tarifaCalculada = tramosRecorridos * PRECIO_TRAMO;
  
  // Aplicamos tarifa mínima si recorre menos del umbral definido
  double tarifaFinal = (tramosRecorridos < UMBRAL_TRAMOS_MINIMOS) 
      ? (tarifaCalculada < TARIFA_MINIMA ? TARIFA_MINIMA : tarifaCalculada)
      : tarifaCalculada;
  // ------------------------------------

  double saldoAnterior = saldoBilletera;
  saldoBilletera -= tarifaFinal;
  recaudacionDiariaBus += tarifaFinal;

  viaje.latitudBajada = latitudBajada;
  viaje.longitudBajada = longitudBajada;
  viaje.tramoFinal = tramoFinal;
  viaje.distanciaMetros = tramosRecorridos * METROS_POR_TRAMO;
  viaje.costoViaje = tarifaFinal;
  viaje.estaViajando = false;

  if (viaje.id != null) bd.actualizarViaje(viaje.id!, viaje);

  return {
    'exito': true,
    'tramos': tramosRecorridos,
    'tarifa': tarifaFinal,
    'saldoPasajeroAnterior': saldoAnterior,
    'saldoPasajeroNuevo': saldoBilletera,
    'recaudacionBusAcumulada': recaudacionDiariaBus,
  };
}