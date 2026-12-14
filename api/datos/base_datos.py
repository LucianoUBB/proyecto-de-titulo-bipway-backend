# Capa de acceso a datos BipWay — compone los mixins por dominio (api/datos/).
# Los consumidores usan bd = BaseDatos(); ver api/datos/ para el detalle.

import psycopg

from config import DATABASE_URL
from datos.esquema import EsquemaMixin
from datos.usuarios import UsuariosMixin
from datos.billetera import BilleteraMixin
from datos.personal import PersonalMixin
from datos.buses_rutas import BusesRutasMixin
from datos.viajes import ViajesMixin
from datos.auto_cierre import AutoCierreMixin
from datos.tarifas import TarifasMixin
from datos.jornadas import JornadasMixin
from datos.reportes import ReportesMixin

class _Fila(dict):

    def __getitem__(self, k):
        if isinstance(k, int):
            keys = list(super().keys())
            idx = k if k >= 0 else len(keys) + k
            if idx >= len(keys):
                raise IndexError(k)
            return super().__getitem__(keys[idx])
        return super().__getitem__(k)


def _fabrica_fila(cursor):
    # psycopg llama al row-maker con la tupla de valores de la fila;
    # se arma _Fila(clave→valor) con los nombres de columna del cursor.
    if not cursor.description:
        return _Fila  # sentencia sin filas (DDL/INSERT plano): el maker no se usa
    nombres = [d.name for d in cursor.description]

    def _crear(valores):
        return _Fila(zip(nombres, valores))

    return _crear


class BaseDatos(EsquemaMixin, UsuariosMixin, BilleteraMixin, PersonalMixin, BusesRutasMixin, ViajesMixin, AutoCierreMixin, TarifasMixin, JornadasMixin, ReportesMixin):
    _instancia = None
    _conexion = None

    def __new__(cls):
        if cls._instancia is None:
            cls._instancia = super().__new__(cls)
        return cls._instancia

    def __init__(self):
        if self._conexion is None:
            if not DATABASE_URL:
                raise RuntimeError(
                    "DATABASE_URL no definida. Ejemplo: "
                    "postgresql://postgres:clave@localhost:5432/bipway"
                )
            # Conexión única por proceso (gunicorn/Flask sync workers = 1 hilo);
            # _Fila: las filas se leen por clave (fila["col"]) e índice (fila[0])
            self._conexion = psycopg.connect(
                DATABASE_URL, row_factory=_fabrica_fila, connect_timeout=30
            )
            self._crear_tablas()


bd = BaseDatos()
