"""Recorte da área útil e orientação (D-19).

Recorte oficial = bordas do sensor registradas pela própria Canon (SensorInfo, lidas pelo
ExifTool). Em 25 de 25 CR2 testados (spike s33) elas produzem exatamente o tamanho do JPEG
da câmera. O recorte informado pela LibRaw tem erro de 1 pixel em 6 modelos e está errado na
PowerShot G12 (3:2 em vez de 4:3); por isso só é usado como alternativa, com aviso.

Orientação: a rotação da LibRaw é uma permutação pura de pixels, idêntica bit a bit a
``np.rot90`` (spike s30). Revelamos SEM rotação, recortamos e então giramos por meio de
*visões* do NumPy — nenhuma cópia extra da imagem.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np

from .raw_decoder import Dimensoes


class OrigemRecorte(str, Enum):
    BORDAS_CANON = "bordas_do_sensor_canon"
    LIBRAW = "recorte_libraw"
    AREA_VISIVEL = "area_visivel_libraw"


@dataclass(frozen=True)
class Recorte:
    """Retângulo em coordenadas da área visível da LibRaw, ANTES da rotação."""

    x: int
    y: int
    largura: int
    altura: int
    origem: OrigemRecorte

    def aplicar(self, imagem: np.ndarray) -> np.ndarray:
        return imagem[self.y : self.y + self.altura, self.x : self.x + self.largura]


def _cabe(d: Dimensoes, x: int, y: int, largura: int, altura: int) -> bool:
    return x >= 0 and y >= 0 and largura > 0 and altura > 0 and x + largura <= d.largura_visivel and y + altura <= d.altura_visivel


def area_visivel(d: Dimensoes) -> Recorte:
    return Recorte(0, 0, d.largura_visivel, d.altura_visivel, OrigemRecorte.AREA_VISIVEL)


def recorte_oficial(d: Dimensoes, bordas_canon: tuple[int, int, int, int] | None) -> tuple[Recorte, list[str]]:
    """Recorte da câmera, com alternativas em cascata. Devolve (recorte, avisos)."""
    avisos: list[str] = []
    if bordas_canon is not None:
        esquerda, topo, direita, baixo = bordas_canon  # inclusivas
        x, y = esquerda - d.margem_esquerda, topo - d.margem_topo
        largura, altura = direita - esquerda + 1, baixo - topo + 1
        if _cabe(d, x, y, largura, altura):
            return Recorte(x, y, largura, altura, OrigemRecorte.BORDAS_CANON), avisos
        avisos.append("As bordas do sensor registradas pela câmera não cabem na área lida; usado o recorte da LibRaw.")
    else:
        avisos.append("A câmera não registrou as bordas do sensor; usado o recorte da LibRaw (pode diferir em 1 pixel).")
    if d.recorte_camera is not None:
        esquerda, topo, largura, altura = d.recorte_camera
        x, y = esquerda - d.margem_esquerda, topo - d.margem_topo
        if _cabe(d, x, y, largura, altura):
            return Recorte(x, y, largura, altura, OrigemRecorte.LIBRAW), avisos
    avisos.append("Recorte da câmera indisponível; exportada a área visível completa.")
    return area_visivel(d), avisos


def orientar(imagem: np.ndarray, flip: int) -> np.ndarray:
    """Aplica a orientação no código da LibRaw (``sizes.flip``) como visão do array.

    Semântica (dcraw/LibRaw): bit 1 = espelho horizontal, bit 2 = espelho vertical,
    aplicados primeiro; bit 4 = transposição. Ex.: 3 = 180°, 6 = 90° horário,
    5 = 90° anti-horário (verificados contra a própria LibRaw).
    """
    if flip & ~7:
        raise ValueError(f"código de orientação inválido: {flip}")
    saida = imagem
    if flip & 1:
        saida = saida[:, ::-1]
    if flip & 2:
        saida = saida[::-1]
    if flip & 4:
        saida = saida.transpose(1, 0, 2) if saida.ndim == 3 else saida.T
    return saida


def dimensoes_apos_orientacao(largura: int, altura: int, flip: int) -> tuple[int, int]:
    return (altura, largura) if flip & 4 else (largura, altura)
