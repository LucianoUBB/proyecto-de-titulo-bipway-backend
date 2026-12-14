# Tests del DV de patente (patente_dv.py): vectores portados de la suite npm MIT Esteam85.
from conftest import log_test_data

from servicios.patente_dv import calcular_dv, dv_patente_ok, formato_instructivo
from patentes_vehiculares_chile import limpiar_patente, validar_patente


# calcular_dv() contra vectores oficiales de patente-chilena-dv (README + __tests__).
class TestCalcularDv:

    # README: HWJP59 -> DV 8 (auto nuevo LLLL.NN).
    def test_readme_hwjp59(self):
        log_test_data("dv_hwjp59",
            input_data={"patente": "HWJP59", "formato": "LLLL.NN"},
            expected={"dv": "8"},
            actual={"dv": calcular_dv("HWJP59")})
        assert calcular_dv("HWJP59") == "8"

    # ppu-calculate-dv.js: numeros [3,7,0,1,1,1,1] -> 8 (par XX->370 + 1111).
    def test_npm_xx1111(self):
        assert calcular_dv("XX1111") == "8"

    # ppu-calculate-dv.js: numeros [1,2,3,4,5,6] -> 0 (BCDF56: B1 C2 D3 F4 + 56).
    def test_npm_formato_nuevo_cero(self):
        assert calcular_dv("BCDF56") == "0"

    # Auto antiguo AB1234 (par AB->008) -> K.
    def test_auto_viejo_ab1234(self):
        assert calcular_dv("AB1234") == "K"

    # Auto antiguo JB4521 (par JB->376) -> 4.
    def test_auto_viejo_jb4521(self):
        assert calcular_dv("JB4521") == "4"

    # Moto nuevo BCD012 (LLL0NN) -> 3.
    def test_moto_nuevo_bcd012(self):
        assert calcular_dv("BCD012") == "3"

    # Moto antiguo AB0123 (LL0NNN) entra por la misma ruta LL.NNNN -> 2.
    def test_moto_viejo_ab0123(self):
        assert calcular_dv("AB0123") == "2"

    # limpiar interna: puntos/guiones/espacios y minusculas no cambian el DV.
    def test_acepta_separadores_y_minusculas(self):
        assert calcular_dv("  hw.jp-59  ") == "8"

    # Largo != 6 -> None (no calculable; que decida validar_patente).
    def test_largo_distinto_de_6(self):
        assert calcular_dv("AB123") is None
        assert calcular_dv("TEST001") is None


class TestDvPatenteOk:

    # DV calculable -> True para todos los formatos reconocidos.
    def test_formatos_validos_ok(self):
        for p in ("HWJP59", "AB1234", "JB4521", "BCD012", "AB0123", "JB-4521"):
            assert dv_patente_ok(p), f"{p} debia ser valida"

    # XI1234: formato LL.NNNN valido pero el par XI esta ausente de la tabla
    def test_letras_fuera_de_instructivo(self):
        log_test_data("dv_xi1234_rechazada",
            input_data={"patente": "XI1234", "caso": "par de letras fuera del instructivo"},
            expected={"dv_patente_ok": False},
            actual={"dv_patente_ok": dv_patente_ok("XI1234")})
        assert not dv_patente_ok("XI1234")

    # Carro de arrastre GKZ444 y largos != 6 -> no aplica DV (True, decide la libreria).
    def test_formato_no_reconocido_no_aplica(self):
        assert dv_patente_ok("GKZ444")
        assert dv_patente_ok("TEST001")
        assert dv_patente_ok("")


# Capa de formato con patentes-vehiculares-chile (complementa al instructivo).
class TestFormatoLibreria:

    def test_validos_segun_libreria(self):
        assert validar_patente(limpiar_patente("  ab-12.34  "))
        assert validar_patente("AB1234")
        assert validar_patente("BCDF12")

    def test_invalidos_segun_libreria(self):
        assert not validar_patente("TEST001")
        assert not validar_patente("hhh")
        assert not validar_patente("")

    # Regla adoptada: EL INSTRUCTIVO MANDA, la libreria complementa.
    def test_conflicto_lib_vs_instructivo(self):
        # JB4521: semilla de produccion — lib lo rechaza (J como 1a letra)
        assert not validar_patente("JB4521")
        assert formato_instructivo("JB4521")
        assert dv_patente_ok("JB4521")
        # BCDF01: digito inicial 0 — ejemplo valido del instructivo (BBBB01)
        assert not validar_patente("BCDF01")
        assert formato_instructivo("BCDF01")
        assert dv_patente_ok("BCDF01")
        # XI1234: la libreria la acepta pero el instructivo no (dv_patente_ok False)
        assert validar_patente("XI1234")
        assert formato_instructivo("XI1234")
        assert not dv_patente_ok("XI1234")

    def test_formato_instructivo(self):
        assert formato_instructivo("HWJP59")
        assert formato_instructivo("AB1234")
        assert formato_instructivo("BCD012")
        assert not formato_instructivo("GKZ444")   # carro de arrastre: no aplica
        assert not formato_instructivo("TEST001")   # largo 7
        assert not formato_instructivo("")
