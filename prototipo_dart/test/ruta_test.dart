// test/ruta_test.dart
import 'package:test/test.dart';
import 'package:prototipo_ruta/prototipo_ruta.dart';

void main() {
  test('La lista de nodos debe contener exactamente 344 elementos', () {
    expect(RUTA_COMPLETA_BUS.length, 344);
  });

  test('Todos los nodos deben tener coordenadas válidas', () {
    for (var nodo in RUTA_COMPLETA_BUS) {
      expect(nodo['latitud'], isNotNull, reason: 'El nodo ${nodo['id']} no tiene latitud');
      expect(nodo['longitud'], isNotNull, reason: 'El nodo ${nodo['id']} no tiene longitud');
    }
  });
}