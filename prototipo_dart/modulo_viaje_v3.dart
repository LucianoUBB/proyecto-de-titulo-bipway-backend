import 'configuracion.dart';

class Viaje {
  int? id;
  String rutPasajero;
  String idBus;
  double latitudSubida;
  double longitudSubida;
  int tramoSubida;
  double latitudBajada = 0.0;
  double longitudBajada = 0.0;
  int tramoFinal = 0;
  double distanciaMetros = 0.0;
  double costoViaje = 0.0;
  bool estaViajando = true;
  int timestamp = DateTime.now().millisecondsSinceEpoch;

  Viaje({
    this.id,
    required this.rutPasajero,
    required this.idBus,
    required this.latitudSubida,
    required this.longitudSubida,
    required this.tramoSubida,
  });

  Map<String, dynamic> toMap() => {
    'id': id,
    'rut_pasajero': rutPasajero,
    'id_bus': idBus,
    'tramo_subida': tramoSubida,
    'tramo_final': tramoFinal,
    'costo_viaje': costoViaje,
    'esta_viajando': estaViajando ? 1 : 0,
    'timestamp': timestamp,
  };

  factory Viaje.fromMap(Map map) => Viaje(
    id: map['id'],
    rutPasajero: map['rut_pasajero'],
    idBus: map['id_bus'],
    latitudSubida: map['latitud_subida'] ?? 0.0,
    longitudSubida: map['longitud_subida'] ?? 0.0,
    tramoSubida: map['tramo_subida'],
  )
    ..latitudBajada = map['latitud_bajada'] ?? 0.0
    ..longitudBajada = map['longitud_bajada'] ?? 0.0
    ..tramoFinal = map['tramo_final'] ?? 0
    ..distanciaMetros = map['distancia_metros'] ?? 0.0
    ..costoViaje = map['costo_viaje'] ?? 0.0
    ..estaViajando = (map['esta_viajando'] ?? 1) == 1
    ..timestamp = map['timestamp'] ?? DateTime.now().millisecondsSinceEpoch;

  @override
  String toString() {
    return 'Viaje[RUT: $rutPasajero | Bus: $idBus | Inicio Tramo: $tramoSubida | Estado: ${estaViajando ? "Activo" : "Finalizado - Costo: \$$costoViaje"}]';
  }

  String obtenerResumen() {
    return "RUT $rutPasajero | Bus $idBus - Estado: ${estaViajando ? "EN TRÁNSITO" : "TERMINADO"}";
  }
}