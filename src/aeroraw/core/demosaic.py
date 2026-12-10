"""Catálogo dos algoritmos de demosaicing disponíveis na LibRaw instalada (D-04).

Comparação objetiva (spike s27): mosaico Bayer remontado a partir de uma referência real
(revelação em meia resolução, onde R, G e B de cada pixel são medidos) e revelado com cada
algoritmo. Entre AHD, DCB, DHT e AAHD a diferença de PSNR linear foi de até 0,67 dB; LINEAR
ficou até 2,75 dB atrás do melhor (tabela completa em DECISIONS.md, D-04). Na inspeção visual (docs/etapa3/demosaic_comparacao.png), DCB gerou
pontos coloridos isolados e LINEAR serrilhado/franjas de cor.

AHD é o padrão: qualidade no grupo de cima, o mais rápido entre eles e o de menor memória.
"""
from __future__ import annotations

from dataclasses import dataclass

import rawpy

from .raw_decoder import TipoRaw


@dataclass(frozen=True)
class Algoritmo:
    chave: str
    nome: str
    descricao: str
    bytes_por_pixel: float  # pico medido do processo na revelação (spike s07), por pixel do sensor

    @property
    def libraw(self) -> rawpy.DemosaicAlgorithm:
        return rawpy.DemosaicAlgorithm[self.chave]

    @property
    def disponivel(self) -> bool:
        try:
            return bool(self.libraw.isSupported)
        except Exception:
            return False


# bytes/pixel = (pico medido em 22,4 MP - ~35 MB do interpretador) / 22,4 M (spike s07)
_CATALOGO = (
    Algoritmo("AHD", "AHD", "Alta qualidade, rápido e econômico em memória (padrão).", 15.3),
    Algoritmo("DHT", "DHT", "Alta qualidade; ligeiramente melhor em bordas finas em alguns testes.", 22.0),
    Algoritmo("AAHD", "AAHD", "AHD aprimorado; o mais lento e o que mais consome memória.", 46.9),
    Algoritmo("DCB", "DCB", "Alta qualidade; pode gerar pontos coloridos isolados em texturas finas.", 32.4),
    Algoritmo("PPG", "PPG", "Qualidade intermediária, muito rápido.", 15.3),
    Algoritmo("VNG", "VNG", "Qualidade intermediária, suaviza detalhes finos.", 15.3),
    Algoritmo("LINEAR", "Bilinear", "Interpolação simples; serrilhado e franjas de cor. Só para comparação.", 15.3),
)
ALGORITMOS: dict[str, Algoritmo] = {a.chave: a for a in _CATALOGO}
PADRAO = "AHD"

# sRAW/mRAW não passam por demosaicing, mas o buffer bruto tem 4 canais por pixel.
# Medido no pipeline completo (Etapa 3): 22,18–22,33 bytes/pixel nos 3 arquivos reduzidos do
# acervo, contra 15,56–16,13 nos Bayer com AHD (pico do processo menos a base de 36 MB).
_BYTES_POR_PIXEL_REDUZIDO = 22.4
_BASE_PROCESSO = 80 * 2**20  # interpretador + bibliotecas (medido: 36 MB) com folga
_MARGEM = 1.15


def algoritmos_disponiveis() -> list[Algoritmo]:
    return [a for a in _CATALOGO if a.disponivel]


def estimar_memoria_revelacao(chave: str, pixels_sensor: int, tipo: TipoRaw | None = None) -> int:
    """Estimativa conservadora do pico de memória (bytes) do processo durante a revelação.

    ``tipo=None`` (ainda não conhecido, ex.: inspeção rápida) usa o maior dos dois fatores.
    """
    bayer = ALGORITMOS[chave].bytes_por_pixel
    if tipo is TipoRaw.BAYER:
        por_pixel = bayer
    elif tipo is TipoRaw.REDUZIDO:
        por_pixel = _BYTES_POR_PIXEL_REDUZIDO
    else:
        por_pixel = max(bayer, _BYTES_POR_PIXEL_REDUZIDO)
    return int(_BASE_PROCESSO + por_pixel * pixels_sensor * _MARGEM)
