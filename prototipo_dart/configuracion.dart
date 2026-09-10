// ============================================================================
// ARCHIVO: configuracion.dart (v4.0 - Arquitectura Desacoplada)
// PROPÓSITO: Módulo centralizado de constantes de negocio y estado global.
// NOTA: Las rutas geográficas se movieron a archivos JSON externos.
// ============================================================================

// ----------------------------------------------------------------------------
// SECCIÓN 1: CONSTANTES DE NEGOCIO (Valores fijos)
// ----------------------------------------------------------------------------

// Precio base por cada tramo recorrido (en pesos)
const double PRECIO_TRAMO = 50.0;

//Tarifa mínima para viajes urbanos (en pesos)
const double TARIFA_MINIMA = 800.0;

// Umbral de tramos mínimos para aplicar tarifa mínima
const int UMBRAL_TRAMOS_MINIMOS = 10;

// Distancia física en metros que equivale a un tramo cobrable
const double METROS_POR_TRAMO = 100.0;

// ID del bus por defecto si no se asigna uno explícitamente
const double RADIO_TIERRA_METROS = 6371000.0; // Usado para la fórmula Haversine
const String ID_BUS_DEFECTO = "BUS_GENERICO";

// Carpeta base donde la app buscará los archivos de rutas
const String CARPETA_RUTAS = "rutas/";

// ----------------------------------------------------------------------------
// SECCIÓN 2: VARIABLES GLOBALES (Estado dinámico de la App)
// ----------------------------------------------------------------------------

// --- CONTEXTO PASAJERO ---
String rutPasajeroActual = "";
double saldoBilletera = 0.0;

// --- CONTEXTO CHOFER / MÁQUINA ---
String rutChoferActual = "";
String busAsignadoHoy = "";
double recaudacionDiariaBus = 0.0;

// Variable global que almacenará la ruta ACTIVA en memoria una vez leída del JSON.
// Al iniciar el día, el sistema lee el JSON y rellena esta lista para los cálculos.
List<Map<String, dynamic>> checkpointsRutaActiva = [];