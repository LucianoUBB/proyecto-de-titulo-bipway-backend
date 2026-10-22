"""
patente_dv — Dígito verificador (DV) de patentes chilenas (Python puro).

Port del algoritmo del "Instructivo para validación de patentes v2.0" del
Servicio de Registro Civil e Identificación, tomado del paquete npm
`patente-chilena-dv` de Esteam85 (https://github.com/Esteam85/patente-chilena-dv,
licencia MIT). La tabla de conversion letra->numero del instructivo esta
vendorizada en data/patente_dv_letters.json (mismo origen MIT).

Formatos (PPU de 6 caracteres tras limpiar):
  - Auto nuevo  LLLL.NN : 4 consonantes + 2 digitos    (ej. HWJP59)
  - Moto nuevo  LLL.NNN : 3 consonantes + 0 + 2 digitos (ej. BCD012)
  - Antiguo     LL.NNNN : 2 letras + 4 digitos         (ej. AB1234, moto AB0123)

Calculo — formato nuevo (6 numeros n0..n5 convertidos con la tabla):
    SP = n5*2 + n4*3 + n3*4 + n2*5 + n1*6 + n0*7   # pesos 2..7 de derecha a izquierda
    R  = SP mod 11
    DV = "0" si R = 0;  "K" si 11-R = 10;  si no  11-R

Calculo — formato antiguo (par de letras -> 3 digitos + los 4 del cuerpo = d0..d6):
    S  = d6*2 + d5*3 + d4*4 + d3*5 + d2*6 + d1*7 + d0*2   # pesos 2,7,6,5,4,3,2
    Ri = S mod 11
    Rf = 11 - Ri
    DV = "0" si Rf = 11;  "K" si Rf = 10;  si no  Rf

Vectores de referencia (suite npm / README): HWJP59->8, XX1111->8, BCDF56->0,
AB1234->K, JB4521->4; XI1234 invalido (par de letras ausente del instructivo:
el npm lanza "Letras de Ppu de Auto Antiguo invalidas").

Semantica de validacion: el DV es funcion determinista de los 6 caracteres,
no se compara contra un DV externo. dv_patente_ok() valida que el DV SEA
CALCULABLE segun el instructivo — en el formato antiguo esto rechaza prefijos
fuera de la tabla (el diente real del DV). Formatos no reconocidos (p. ej.
carro de arrastre LLL[1-9]NN) devuelven "no aplica" y decide validar_patente
(libreria pip patentes-vehiculares-chile).

CONFICTO LIBRERIA vs INSTRUCTIVO (decision del usuario, 2026-10-20):
la libreria patentes-vehiculares-chile rechaza JB4521 (la J no esta permitida
como 1a letra del formato antiguo) y BCDF01 (prohibe digito inicial 0), pero
el instructivo si los valida — el par "JB" esta en su tabla de conversion y
"BBBB01" es ejemplo valido del npm/README — y JB-4521 es la patente semilla
de produccion. Caso inverso: XI1234 la libreria la acepta (letras X,I) pero
el instructivo no (par XI ausente) y la corta el DV.
Regla adoptada: EL INSTRUCTIVO MANDA, la libreria complementa:
    formato_ok = validar_patente(p) or formato_instructivo(p)
    valido     = formato_ok and dv_patente_ok(p)

Atribucion MIT: Esteam85 (codigo fuente) + Registro Civil (instructivo v2.0,
tabla de letras). Se conserva esta nota por ser derivado de ambos.
"""

import json
import re
from pathlib import Path

_LETTERS_DB = json.loads(
    (Path(__file__).resolve().parent / "data" / "patente_dv_letters.json")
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


def calcular_dv(patente: str):
    """DV oficial del instructivo para los 6 caracteres, o None si no es calculable."""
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


def dv_patente_ok(patente: str) -> bool:
    """True si el DV es calculable segun el instructivo; formatos no reconocidos -> True (no aplica)."""
    p = _limpiar(patente)
    if len(p) != 6:
        return True
    es_nuevo = _RE_MOTO_NUEVO.match(p) or _RE_AUTO_NUEVO.match(p)
    es_viejo = _RE_MOTO_VIEJO.match(p) or _RE_AUTO_VIEJO.match(p)
    if not es_nuevo and not es_viejo:
        return True
    return calcular_dv(p) is not None


def formato_instructivo(patente: str) -> bool:
    """True si coincide con uno de los 4 formatos de 6 caracteres del instructivo."""
    p = _limpiar(patente)
    if len(p) != 6:
        return False
    return bool(
        _RE_MOTO_NUEVO.match(p) or _RE_AUTO_NUEVO.match(p)
        or _RE_MOTO_VIEJO.match(p) or _RE_AUTO_VIEJO.match(p)
    )
