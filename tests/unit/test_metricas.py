"""PSNR, SSIM e comparação de imagens (core/metricas.py).

Referência independente: valores de SSIM calculados pelo scikit-image 0.26.0
(``structural_similarity(..., data_range=65535, gaussian_weights=True, sigma=1.5,
use_sample_covariance=False)``, média dos 3 canais) em ambiente separado, sobre as MESMAS imagens
determinísticas abaixo (sem gerador aleatório do NumPy, cujo fluxo pode mudar entre versões).
O scikit-image não é dependência do projeto; ver QUALITY_REPORT (Etapa 5).
"""
import math

import numpy as np
import pytest

from aeroraw.core.metricas import comparar, psnr, ssim

SSIM_SKIMAGE = {200: 0.9975609947982814, 2000: 0.8051672754090055, 12000: 0.1092605279250476}


def imagem_base(h=300, w=420):
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    canais = [32768 + 20000 * np.sin(x / (17 + 5 * c)) * np.cos(y / (23 + 3 * c)) + 60 * (x + 2 * y) / 3
              for c in range(3)]
    return np.clip(np.stack(canais, axis=2), 0, 65535).astype(np.uint16)


def ruido(h, w, semente, amplitude):
    # LCG de 64 bits (Knuth MMIX): mesmo resultado em qualquer versão do NumPy
    a, c = np.uint64(6364136223846793005), np.uint64(1442695040888963407)
    idx = np.arange(h * w * 3, dtype=np.uint64)
    with np.errstate(over="ignore"):
        v = (idx * a + c + np.uint64(semente)) * a + c
    return ((v >> np.uint64(33)).astype(np.float64) / 2**31 * 2 - 1).reshape(h, w, 3) * amplitude


def degradada(base, semente, amplitude):
    return np.clip(base.astype(np.float64) + ruido(*base.shape[:2], semente, amplitude), 0, 65535).astype(np.uint16)


BASE = imagem_base()


@pytest.mark.parametrize("amplitude", sorted(SSIM_SKIMAGE))
def test_ssim_igual_ao_do_scikit_image(amplitude):
    assert ssim(BASE, degradada(BASE, 7, amplitude)) == pytest.approx(SSIM_SKIMAGE[amplitude], abs=1e-12)


@pytest.mark.parametrize("linhas", [1, 7, 37, 256, 10_000])
def test_ssim_por_faixas_igual_ao_da_imagem_inteira(linhas):
    b = degradada(BASE, 3, 1500)
    assert ssim(BASE, b, linhas_por_faixa=linhas) == pytest.approx(ssim(BASE, b, linhas_por_faixa=10_000), abs=1e-13)


def test_ssim_diminui_com_o_ruido():
    valores = [ssim(BASE, degradada(BASE, 7, a)) for a in (50, 500, 5000, 30000)]
    assert valores == sorted(valores, reverse=True) and valores[0] < 1


def test_psnr_pela_definicao():
    b = BASE.copy()
    b[0, 0, 0] += 300                      # um único erro de 300 níveis
    c = comparar(BASE, b)
    eqm = 300**2 / BASE.size
    assert c.eqm == pytest.approx(eqm)
    assert c.psnr_db == pytest.approx(10 * math.log10(65535**2 / eqm))
    assert (c.identicas, c.pixels_diferentes, c.diferenca_maxima) == (False, 1, 300)
    assert c.fracao_diferente == pytest.approx(1 / (300 * 420))
    assert psnr(0.0) == math.inf


def test_imagens_identicas():
    c = comparar(BASE, BASE.copy())
    assert (c.identicas, c.pixels_diferentes, c.diferenca_maxima, c.eqm, c.psnr_db, c.ssim) == (
        True, 0, 0, 0.0, math.inf, 1.0)


def test_visoes_nao_contiguas_e_sem_ssim():
    girada = np.ascontiguousarray(BASE[::-1, ::-1])
    c = comparar(BASE[::-1, ::-1], girada, calcular_ssim=False)  # visão (strides negativos)
    assert c.identicas and c.ssim is None


def test_diferenca_maxima_simetrica_e_sem_estouro():
    a = np.zeros((20, 20, 3), np.uint16)
    b = np.full((20, 20, 3), 65535, np.uint16)
    assert comparar(a, b, calcular_ssim=False).diferenca_maxima == 65535 == comparar(b, a, calcular_ssim=False).diferenca_maxima
    assert comparar(a, b, calcular_ssim=False).psnr_db == pytest.approx(0.0)


@pytest.mark.parametrize("b", [np.zeros((300, 421, 3), np.uint16), np.zeros((300, 420, 3), np.uint8),
                               np.zeros((300, 420), np.uint16)])
def test_imagens_incompativeis(b):
    with pytest.raises(ValueError):
        comparar(BASE, b)


def test_ssim_recusa_imagem_menor_que_a_janela():
    with pytest.raises(ValueError):
        ssim(np.zeros((10, 50, 3), np.uint16), np.zeros((10, 50, 3), np.uint16))
