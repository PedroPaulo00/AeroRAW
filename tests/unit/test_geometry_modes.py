"""Recorte, orientação, modos de conversão, catálogo de demosaicing, memória e hash de pixels."""
import hashlib
from types import SimpleNamespace

import numpy as np
import pytest
import rawpy

from aeroraw.config.modes import AltasLuzes, Area, Balanco, Modo, OpcoesRevelacao, opcoes_do_modo
from aeroraw.core import pipeline
from aeroraw.core.color import EspacoCor
from aeroraw.core.demosaic import ALGORITMOS, PADRAO, algoritmos_disponiveis, estimar_memoria_revelacao
from aeroraw.core.errors import MemoriaInsuficiente
from aeroraw.core.geometry import (
    OrigemRecorte,
    Recorte,
    area_visivel,
    dimensoes_apos_orientacao,
    orientar,
    recorte_oficial,
)
from aeroraw.core.hashing import sha256_pixels
from aeroraw.core.raw_decoder import Dimensoes, TipoRaw


def _dims(recorte_camera=(52, 19, 3456, 2304)):
    # números do 350D: sensor 3516x2328, área visível 3474x2314 a partir de (42, 14)
    return Dimensoes(3516, 2328, 3474, 2314, 42, 14, 3474, 2314, recorte_camera, 0)


# ---------------------------------------------------------------- orientação

IMAGEM = np.arange(4 * 6 * 3, dtype=np.uint16).reshape(4, 6, 3)
# Definição dcraw/LibRaw: bit 1 = espelho horizontal, bit 2 = vertical (antes), bit 4 = transposição
REFERENCIA = {
    0: IMAGEM,
    1: IMAGEM[:, ::-1],
    2: IMAGEM[::-1],
    3: np.rot90(IMAGEM, 2),
    4: IMAGEM.transpose(1, 0, 2),
    5: np.rot90(IMAGEM, 1),   # 90° anti-horário (verificado contra a LibRaw no spike s30)
    6: np.rot90(IMAGEM, -1),  # 90° horário
    7: np.rot90(IMAGEM, 2).transpose(1, 0, 2),
}


@pytest.mark.parametrize("flip", range(8))
def test_orientar_e_uma_visao_correta(flip):
    saida = orientar(IMAGEM, flip)
    assert np.array_equal(saida, REFERENCIA[flip])
    assert np.shares_memory(saida, IMAGEM)  # nenhuma cópia da imagem
    assert saida.shape[:2] == tuple(reversed(dimensoes_apos_orientacao(6, 4, flip)))


def test_orientar_rejeita_codigo_invalido_e_aceita_2d():
    with pytest.raises(ValueError):
        orientar(IMAGEM, 8)
    plano = np.arange(12).reshape(3, 4)
    assert np.array_equal(orientar(plano, 6), np.rot90(plano, -1))


# ---------------------------------------------------------------- recorte

def test_recorte_pelas_bordas_da_canon():
    r, avisos = recorte_oficial(_dims(), (52, 19, 3507, 2322))  # SensorInfo do 350D (inclusivas)
    assert (r.x, r.y, r.largura, r.altura, r.origem) == (10, 5, 3456, 2304, OrigemRecorte.BORDAS_CANON)
    assert avisos == []


def test_bordas_que_nao_cabem_caem_para_a_libraw_com_aviso():
    r, avisos = recorte_oficial(_dims(), (52, 19, 9999, 2322))
    assert r.origem is OrigemRecorte.LIBRAW and (r.x, r.y) == (10, 5)
    assert len(avisos) == 1


def test_sem_bordas_usa_a_libraw_com_aviso():
    r, avisos = recorte_oficial(_dims(), None)
    assert r.origem is OrigemRecorte.LIBRAW and "1 pixel" in avisos[0]


def test_sem_nenhum_recorte_exporta_a_area_visivel():
    r, avisos = recorte_oficial(_dims(recorte_camera=None), None)
    assert r == area_visivel(_dims()) and r.origem is OrigemRecorte.AREA_VISIVEL
    assert len(avisos) == 2


def test_recorte_e_uma_visao():
    imagem = np.zeros((2314, 3474, 3), dtype=np.uint16)
    util = Recorte(10, 5, 3456, 2304, OrigemRecorte.BORDAS_CANON).aplicar(imagem)
    assert util.shape == (2304, 3456, 3) and np.shares_memory(util, imagem)


# ---------------------------------------------------------------- modos

def test_modo_fidelidade_maxima_e_o_padrao():
    o = opcoes_do_modo(Modo.FIDELIDADE)
    assert o == OpcoesRevelacao()
    assert (o.algoritmo, o.balanco, o.espaco, o.altas_luzes, o.area) == (
        "AHD", Balanco.CAMERA, EspacoCor.PROPHOTO, AltasLuzes.RECORTAR, Area.CAMERA)
    assert o.ignorar_limite_memoria is False


def test_modo_compatibilidade_so_muda_o_espaco():
    assert opcoes_do_modo(Modo.COMPATIBILIDADE) == OpcoesRevelacao(espaco=EspacoCor.SRGB)


def test_modo_personalizado():
    proprias = OpcoesRevelacao(algoritmo="DHT", espaco=EspacoCor.ADOBE_RGB)
    assert opcoes_do_modo(Modo.PERSONALIZADO, proprias) is proprias
    assert opcoes_do_modo(Modo.PERSONALIZADO) == OpcoesRevelacao()
    with pytest.raises(ValueError):
        OpcoesRevelacao(algoritmo="INEXISTENTE")


# ---------------------------------------------------------------- demosaicing e memória

def test_catalogo_de_algoritmos():
    assert PADRAO == "AHD"
    for chave, alg in ALGORITMOS.items():
        assert alg.libraw == rawpy.DemosaicAlgorithm[chave]
    disponiveis = {a.chave for a in algoritmos_disponiveis()}
    assert {"AHD", "DHT", "AAHD", "DCB", "LINEAR"} <= disponiveis


def test_estimativa_de_memoria():
    px = 22_000_000
    ahd = estimar_memoria_revelacao("AHD", px, TipoRaw.BAYER)
    assert estimar_memoria_revelacao("AAHD", px, TipoRaw.BAYER) > ahd
    reduzido = estimar_memoria_revelacao("AHD", px, TipoRaw.REDUZIDO)
    assert reduzido > ahd  # buffer bruto de 4 canais (medido: 22,3 contra 15,6 bytes/pixel)
    assert estimar_memoria_revelacao("AAHD", px, TipoRaw.REDUZIDO) == reduzido  # sem demosaicing
    # tipo desconhecido: o maior dos dois
    assert estimar_memoria_revelacao("AHD", px) == reduzido
    assert estimar_memoria_revelacao("AAHD", px) == estimar_memoria_revelacao("AAHD", px, TipoRaw.BAYER)


def _memoria_livre(monkeypatch, livre):
    monkeypatch.setattr(pipeline.psutil, "virtual_memory", lambda: SimpleNamespace(available=livre))


def test_memoria_insuficiente(monkeypatch):
    _memoria_livre(monkeypatch, 1 * 2**30)
    with pytest.raises(MemoriaInsuficiente) as e:
        pipeline.verificar_memoria(3 * 2**30, ignorar=False, sugerir_ahd=True)
    assert "3.0 GB" in e.value.mensagem and "1.0 GB" in e.value.mensagem and "AHD" in e.value.mensagem
    pipeline.verificar_memoria(3 * 2**30, ignorar=True)  # o usuário assumiu o risco
    pipeline.verificar_memoria(3 * 2**30, ignorar=False, em_uso=int(2.5 * 2**30))  # já alocado conta
    with pytest.raises(MemoriaInsuficiente) as e:
        pipeline.verificar_memoria(3 * 2**30, ignorar=False)
    assert "AHD" not in e.value.mensagem


def test_parametros_fixos_da_revelacao():
    """Regras invioláveis: 16 bits, linear, sem ajuste automático ou estético, sem rotação."""
    p = pipeline._PARAMETROS_FIXOS
    assert p["output_bps"] == 16
    assert p["gamma"] == (1.0, 1.0)
    assert p["no_auto_bright"] is True and p["adjust_maximum_thr"] == 0.0 and p["bright"] == 1.0
    assert p["exp_shift"] is None and p["auto_bright_thr"] is None
    assert p["half_size"] is False and p["four_color_rgb"] is False
    assert p["dcb_enhance"] is False and p["dcb_iterations"] == 0
    assert p["fbdd_noise_reduction"] == rawpy.FBDDNoiseReductionMode.Off
    assert p["noise_thr"] is None and p["median_filter_passes"] == 0
    assert p["chromatic_aberration"] is None
    assert p["user_flip"] == 0


# ---------------------------------------------------------------- estatísticas e hash de pixels

def test_estatisticas():
    img = np.full((2, 3, 3), 1000, dtype=np.uint16)
    img[0, 0] = (65535, 1000, 1000)
    img[1, 2] = (0, 0, 5)
    e = pipeline._estatisticas(img, linhas_por_faixa=1)
    assert e.pixels == 6
    assert e.fracao_canal_no_maximo == pytest.approx(1 / 6)
    assert e.fracao_canal_em_zero == pytest.approx(1 / 6)
    assert e.niveis_distintos_por_canal == (3, 2, 2)


def test_sha256_pixels():
    rng = np.random.default_rng(3)
    base = rng.integers(0, 65536, (300, 7, 3), dtype=np.uint16)
    esperado = hashlib.sha256(base.astype("<u2").tobytes()).hexdigest()
    assert sha256_pixels(base) == esperado
    assert sha256_pixels(base, linhas_por_faixa=13) == esperado
    visao = np.ascontiguousarray(base[::-1])[::-1]  # mesma imagem, outra disposição na memória
    assert sha256_pixels(visao) == esperado
    assert sha256_pixels(np.rot90(base)) != esperado
    with pytest.raises(ValueError):
        sha256_pixels(base.astype(np.uint8))
