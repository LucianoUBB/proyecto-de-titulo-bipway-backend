import 'modulo_viaje_v3.dart';

class BaseDatos {
  static final BaseDatos _instancia = BaseDatos._init();
  List<Map<String, dynamic>> tablaBD_viajes = [];
  List<Map<String, dynamic>> tablaBD_jornadas = [];
  int contadorViajeId = 1;
  int contadorJornadaId = 1;

  BaseDatos._init();

  factory BaseDatos() => _instancia;

  // Inserta un viaje nuevo en la tabla viajes
  int insertarViaje(Viaje viaje) {
    Map<String, dynamic> registro = viaje.toMap();
    registro['id'] = contadorViajeId;
    tablaBD_viajes.add(registro);
    return contadorViajeId++;
  }

  // Actualiza un viaje existente por ID
  bool actualizarViaje(int id, Viaje viaje) {
    int indice = tablaBD_viajes.indexWhere((v) => v['id'] == id);
    if (indice == -1) return false;
    Map<String, dynamic> registro = viaje.toMap();
    registro['id'] = id;
    tablaBD_viajes[indice] = registro;
    return true;
  }

  // Obtiene todos los viajes activos
  List<Viaje> obtenerViajesActivos() {
    return tablaBD_viajes
        .where((v) => v['esta_viajando'] == 1)
        .map((v) => Viaje.fromMap(v))
        .toList();
  }

  // Obtiene viaje por RUT de pasajero y estado activo
  Viaje? obtenerViajeActivoPorRut(String rut) {
    try {
      Map<String, dynamic> registro = tablaBD_viajes.firstWhere(
        (v) => v['rut_pasajero'] == rut && v['esta_viajando'] == 1,
      );
      return Viaje.fromMap(registro);
    } catch (e) {
      return null;
    }
  }

  // Inserta una jornada de chofer
  int insertarJornada(String rutChofer, String idBus, double recaudacion) {
    Map<String, dynamic> jornada = {
      'id': contadorJornadaId,
      'rut_chofer': rutChofer,
      'id_bus': idBus,
      'recaudacion_total': recaudacion,
      'fecha': DateTime.now().toString(),
    };
    tablaBD_jornadas.add(jornada);
    return contadorJornadaId++;
  }

  // Obtiene todas las jornadas registradas
  List<Map<String, dynamic>> obtenerJornadas() => List.from(tablaBD_jornadas);

  // Limpia todas las tablas (uso interno para testing)
  void limpiarBD() {
    tablaBD_viajes.clear();
    tablaBD_jornadas.clear();
    contadorViajeId = 1;
    contadorJornadaId = 1;
  }
}
