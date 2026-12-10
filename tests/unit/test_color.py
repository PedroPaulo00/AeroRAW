"""Perfis ICC incorporados, curva de transferência derivada do perfil e aplicação da LUT."""
import hashlib
import struct

import numpy as np
import pytest
import rawpy

from aeroraw.core.color import (
    CurvaParametrica,
    EspacoCor,
    aplicar_lut,
    curva_do_perfil,
    lut_codificacao,
    perfil_icc,
)
from aeroraw.core.errors import FalhaInesperada

# Conferidos com resources/icc/LEIA-ME.md (origem: Compact ICC Profiles, CC0)
SHA_PERFIS = {
    EspacoCor.SRGB: "c56e1685d888f5edb92fe07f2750f387f8fe8e91b32ff8fb0b56bfbbb9458353",
    EspacoCor.ADOBE_RGB: "1e35b53d118eba6835a7bac06137ea87cd5ad6eee97b20a88b29ab6356b00e43",
    EspacoCor.PROPHOTO: "090daf740c136b4a63bf979d64f034b4a65aa5abbb04a0917729222afe2bb5c2",
}
LINEAR = np.arange(65536) / 65535.0


@pytest.mark.parametrize("espaco", list(EspacoCor), ids=lambda e: e.name)
def test_perfil_incorporado_integro(espaco):
    icc = perfil_icc(espaco)
    assert hashlib.sha256(icc).hexdigest() == SHA_PERFIS[espaco]
    assert icc[36:40] == b"acsp" and icc[8] == 4  # ICC v4
    assert struct.unpack(">I", icc[:4])[0] == len(icc)


def test_espacos_da_libraw():
    assert EspacoCor.SRGB.libraw == rawpy.ColorSpace.sRGB
    assert EspacoCor.ADOBE_RGB.libraw == rawpy.ColorSpace.Adobe
    assert EspacoCor.PROPHOTO.libraw == rawpy.ColorSpace.ProPhoto
    assert "ProPhoto" in EspacoCor.PROPHOTO.nome


@pytest.mark.parametrize("espaco", list(EspacoCor), ids=lambda e: e.name)
def test_lut_bem_formada(espaco):
    lut = lut_codificacao(espaco)
    assert lut.dtype == np.uint16 and lut.shape == (65536,)
    assert not lut.flags.writeable  # compartilhada (cache): ninguém pode alterá-la
    assert lut[0] == 0 and lut[-1] == 65535
    assert (np.diff(lut.astype(np.int64)) >= 0).all()  # monotônica
    assert len(np.unique(lut)) > 40000  # muito acima de 256: nenhuma redução a 8 bits


@pytest.mark.parametrize("espaco,limite", [(EspacoCor.SRGB, 1.133), (EspacoCor.ADOBE_RGB, 1.098),
                                           (EspacoCor.PROPHOTO, 0.897)], ids=lambda v: getattr(v, "name", str(v)))
def test_ida_e_volta_pela_curva_do_perfil(espaco, limite):
    """Codificar com a LUT e decodificar com a curva do perfil recupera o linear (D-07)."""
    curva = curva_do_perfil(perfil_icc(espaco))
    volta = curva.para_linear(lut_codificacao(espaco) / 65535.0) * 65535.0
    assert np.abs(volta - np.arange(65536)).max() <= limite + 1e-3


@pytest.mark.parametrize("espaco,formula", [
    (EspacoCor.SRGB, lambda L: np.where(L <= 0.0031308, 12.92 * L, 1.055 * L ** (1 / 2.4) - 0.055)),
    (EspacoCor.PROPHOTO, lambda L: np.where(L < 1 / 512, 16 * L, L ** (1 / 1.8))),
], ids=["SRGB", "PROPHOTO"])
def test_curva_coincide_com_a_norma(espaco, formula):
    """sRGB (IEC 61966-2-1) e ROMM (ISO 22028-2): diferença máxima de 1 nível em 65535."""
    referencia = np.rint(formula(LINEAR) * 65535).astype(np.int64)
    assert np.abs(lut_codificacao(espaco).astype(np.int64) - referencia).max() <= 1


def test_adobe_compat_difere_da_norma_so_nas_sombras_profundas():
    """O AdobeCompat v4 tem gama 2,2 com trecho linear (D-07): fora dele, segue a gama 2,2."""
    lut = lut_codificacao(EspacoCor.ADOBE_RGB).astype(np.int64)
    curva = curva_do_perfil(perfil_icc(EspacoCor.ADOBE_RGB))
    inicio_gama = int(np.ceil(curva.c * curva.d * 65535))  # linear abaixo disto usa o trecho reto
    assert inicio_gama < 0.002 * 65535
    referencia = np.rint(LINEAR ** (1 / 2.2) * 65535).astype(np.int64)
    assert np.abs(lut[inicio_gama:] - referencia[inicio_gama:]).max() <= 1


def test_inversa_exata_da_curva():
    for espaco in EspacoCor:
        c = curva_do_perfil(perfil_icc(espaco))
        y = np.linspace(0, 1, 100001)
        assert np.abs(c.para_linear(c.para_codificado(y)) - y).max() < 1e-9


def test_aplicar_lut_sobre_visao_nao_contigua():
    rng = np.random.default_rng(7)
    base = rng.integers(0, 65536, (40, 30, 3), dtype=np.uint16)
    original = base.copy()
    visao = base[5:25, 3:20][::-1]  # recortada e espelhada, como no pipeline
    esperado = lut_codificacao(EspacoCor.SRGB)[visao]
    aplicar_lut(visao, lut_codificacao(EspacoCor.SRGB), linhas_por_faixa=7)
    assert np.array_equal(visao, esperado)
    fora = np.ones(base.shape[:2], dtype=bool)
    fora[5:25, 3:20] = False
    assert np.array_equal(base[fora], original[fora])  # fora da visão: intacto


def test_aplicar_lut_rejeita_tipos_errados():
    with pytest.raises(FalhaInesperada):
        aplicar_lut(np.zeros((2, 2, 3), dtype=np.float32), lut_codificacao(EspacoCor.SRGB))
    with pytest.raises(FalhaInesperada):
        aplicar_lut(np.zeros((2, 2, 3), dtype=np.uint16), np.arange(256, dtype=np.uint16))


def test_perfil_invalido_rejeitado():
    with pytest.raises(FalhaInesperada):
        curva_do_perfil(bytes(200))
    sem_curvas = bytearray(132)
    sem_curvas[36:40] = b"acsp"
    with pytest.raises(FalhaInesperada):
        curva_do_perfil(bytes(sem_curvas))


def test_curva_parametrica_tipo3():
    c = CurvaParametrica(g=2.0, a=1.0, b=0.0, c=0.5, d=0.1)
    assert c.para_linear(np.array([0.05]))[0] == pytest.approx(0.025)  # trecho linear
    assert c.para_linear(np.array([0.5]))[0] == pytest.approx(0.25)    # trecho de potência
