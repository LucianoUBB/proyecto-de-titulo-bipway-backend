# Dígito verificador (DV) de patentes chilenas: port del algoritmo del instructivo
# del Registro Civil v2.0 y del paquete npm patente-chilena-dv (Esteam85, MIT).

import json
import re
from pathlib import Path

_LETTERS_DB = json.loads(
    (Path(__file__).resolve().parent.parent / "data" / "patente_dv_letters.json")
    .read_text(encoding="utf-8")
)

# Mismo conjunto que la clase [b-d,f-h,j-l,p,r-t,v-z] de ppu.js (sin vocales, M, N ni U)
_CONSONANTES = "BCDFGHJKLPRSTVWXYZ"
_RE_MOTO_NUEVO = re.compile(rf"^[{_CONSONANTES}]{{3}}0[0-9]{{2}}$")
_RE_AUTO_NUEVO = re.compile(rf"^[{_CONSONANTES}]{{4}}[0-9]{{2}}$")
_RE_MOTO_VIEJO = re.compile(r"^[A-Z]{2}0[0-9]{3}$")
_RE_AUTO_VIEJO = re.compile(r"^[A-Z]{2}[0-9]{4}$")


def _limpiar(patente: str) -> str:
    return re.sub(r"[.\-\s]", "", patente or "").upper()


# DV oficial del instructivo para los 6 caracteres, o None si no es calculable.
def calcular_dv(patente: str):
    p = _limpiar(patente)
    if len(p) != 6:
        return None
    if _RE_MOTO_NUEVO.match(p) or _RE_AUTO_NUEVO.match(p):
        if any(not c.isdigit() and c not in _LETTERS_DB for c in p):
            return None
        n = [int(c) if c.isdigit() else int(_LETTERS_DB[c]) for c in p]
        sp = n[5] * 2 + n[4] * 3 + n[3] * 4 + n[2] * 5 + n[1] * 6 + n[0] * 7
        r = sp % 11
        if r == 0:
            return "0"
        rv = 11 - r
        return "K" if rv == 10 else str(rv)
    if _RE_MOTO_VIEJO.match(p) or _RE_AUTO_VIEJO.match(p):
        par = _LETTERS_DB.get(p[:2])
        if not par:
            return None  # letras fuera del instructivo (el npm lanza error)
        d = [int(c) for c in par] + [int(c) for c in p[2:]]
        s = d[6] * 2 + d[5] * 3 + d[4] * 4 + d[3] * 5 + d[2] * 6 + d[1] * 7 + d[0] * 2
        rf = 11 - (s % 11)
        if rf == 11:
            return "0"
        if rf == 10:
            return "K"
        return str(rf)
    return None  # formato no reconocido (p. ej. carro de arrastre): no aplica DV


# True si el DV es calculable segun el instructivo; formatos no reconocidos -> True (no aplica).
def dv_patente_ok(patente: str) -> bool:
    p = _limpiar(patente)
    if len(p) != 6:
        return True
    es_nuevo = _RE_MOTO_NUEVO.match(p) or _RE_AUTO_NUEVO.match(p)
    es_viejo = _RE_MOTO_VIEJO.match(p) or _RE_AUTO_VIEJO.match(p)
    if not es_nuevo and not es_viejo:
        return True
    return calcular_dv(p) is not None


# True si coincide con uno de los 4 formatos de 6 caracteres del instructivo.
def formato_instructivo(patente: str) -> bool:
    p = _limpiar(patente)
    if len(p) != 6:
        return False
    return bool(
        _RE_MOTO_NUEVO.match(p) or _RE_AUTO_NUEVO.match(p)
        or _RE_MOTO_VIEJO.match(p) or _RE_AUTO_VIEJO.match(p)
    )
