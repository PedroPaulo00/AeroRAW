"""Comparação entre duas imagens RGB 16 bits: igualdade, diferença máxima, PSNR e SSIM (D-10, D-29).

Onde se aplicam: entre DUAS CONVERSÕES diferentes (outra versão do AeroRAW, outro algoritmo,
outro computador) — por exemplo, na auditoria de regressão. Entre a revelação e o PNG gravado
NÃO se aplicam: lá a exigência é igualdade bit a bit (PSNR = ∞, SSIM = 1 por definição).
Nunca comparamos RAW com PNG: são representações diferentes.

Definições:
- PSNR = 10·log10(65535² / EQM), sobre os 3 canais (pico de 16 bits).
- SSIM (Wang et al., 2004): janela gaussiana 11x11, σ = 1,5, K1 = 0,01, K2 = 0,03, L = 65535,
  calculado em cada canal e promediado; a média exclui a faixa de 5 pixels da borda (convenção
  do código original de Wang e do scikit-image, conferida contra ele: ver QUALITY_REPORT).
Tudo em faixas de linhas (com margem de 8 linhas para a janela): memória limitada a algumas
dezenas de MB, e o resultado é idêntico ao do cálculo na imagem inteira (teste).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

_LINHAS = 256
_RAIO = 5              # janela 11x11
_MARGEM = 8            # >= raio da janela: as linhas da faixa são calculadas com contexto completo
_PICO = 65535.0
_C1 = (0.01 * _PICO) ** 2
_C2 = (0.03 * _PICO) ** 2


@dataclass(frozen=True)
class Comparacao:
    identicas: bool
    pixels_diferentes: int
    fracao_diferente: float
    diferenca_maxima: int          # em níveis de 16 bits
    eqm: float                     # erro quadrático médio
    psnr_db: float                 # math.inf se idênticas
    ssim: float | None             # None se não calculado


def _conferir(a: np.ndarray, b: np.ndarray) -> None:
    if a.shape != b.shape or a.ndim != 3 or a.shape[2] != 3:
        raise ValueError(f"imagens incompatíveis: {a.shape} e {b.shape}")
    if a.dtype != np.uint16 or b.dtype != np.uint16:
        raise ValueError("as imagens devem ser uint16")


def psnr(eqm: float) -> float:
    return math.inf if eqm == 0 else 10.0 * math.log10(_PICO**2 / eqm)


def _desfocar(m: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.GaussianBlur(m, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT)


def _mapa_ssim(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    mx, my = _desfocar(x), _desfocar(y)
    sxx = _desfocar(x * x) - mx * mx
    syy = _desfocar(y * y) - my * my
    sxy = _desfocar(x * y) - mx * my
    return ((2 * mx * my + _C1) * (2 * sxy + _C2)) / ((mx * mx + my * my + _C1) * (sxx + syy + _C2))


def ssim(a: np.ndarray, b: np.ndarray, linhas_por_faixa: int = _LINHAS) -> float:
    """SSIM médio dos 3 canais.

    Convenção canônica (código MATLAB de Wang; scikit-image): a média exclui a faixa de 5 pixels
    da borda, onde a janela 11x11 não cabe inteira. Conferido contra o scikit-image 0.26.0.
    """
    _conferir(a, b)
    altura, largura = a.shape[:2]
    if altura <= 2 * _RAIO or largura <= 2 * _RAIO:
        raise ValueError(f"imagem pequena demais para o SSIM ({largura}x{altura})")
    soma = 0.0
    for c in range(3):
        for y in range(_RAIO, altura - _RAIO, linhas_por_faixa):
            n = min(linhas_por_faixa, altura - _RAIO - y)       # linhas da faixa que entram na média
            y0, y1 = max(0, y - _MARGEM), min(altura, y + n + _MARGEM)
            mapa = _mapa_ssim(a[y0:y1, :, c].astype(np.float64), b[y0:y1, :, c].astype(np.float64))
            soma += float(mapa[y - y0 : y - y0 + n, _RAIO : largura - _RAIO].sum())
    return soma / (3 * (altura - 2 * _RAIO) * (largura - 2 * _RAIO))


def comparar(a: np.ndarray, b: np.ndarray, calcular_ssim: bool = True, linhas_por_faixa: int = _LINHAS) -> Comparacao:
    """Compara duas imagens RGB uint16 de mesmas dimensões (podem ser visões não contíguas)."""
    _conferir(a, b)
    diferentes = 0
    maxima = 0
    soma_quadrados = 0.0
    for y in range(0, a.shape[0], linhas_por_faixa):
        d = a[y : y + linhas_por_faixa].astype(np.int32) - b[y : y + linhas_por_faixa].astype(np.int32)
        diferentes += int(np.count_nonzero(d.any(axis=2)))
        if d.size:
            maxima = max(maxima, int(np.abs(d).max()))
        soma_quadrados += float(np.square(d, dtype=np.float64).sum())
    pixels = a.shape[0] * a.shape[1]
    eqm = soma_quadrados / (3 * pixels)
    identicas = diferentes == 0
    valor_ssim = (1.0 if identicas else ssim(a, b, linhas_por_faixa)) if calcular_ssim else None
    return Comparacao(identicas, diferentes, diferentes / pixels, maxima, eqm, psnr(eqm), valor_ssim)
