"""Espaços de cor de saída, perfis ICC e curva de transferência.

Decisões (DECISIONS.md D-07 e D-22):
- A conversão câmera -> espaço de saída é feita pela LibRaw, em saída LINEAR de 16 bits.
  O spike s29 mediu que as matrizes da LibRaw coincidem com as dos perfis ICC incorporados
  (maior diferença de coeficiente 0,00008; discrepância p99 de 0,002% do fundo de escala).
- A curva de transferência (gama) é aplicada por nós com uma tabela (LUT) de 65536
  posições calculada a partir dos parâmetros do PRÓPRIO perfil incorporado. Assim, pixels
  e perfil coincidem por construção, e o visualizador interpreta as cores corretamente.
- A LUT é aplicada em faixas de linhas, sobre o próprio array (sem cópia integral da imagem).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from importlib import resources

import numpy as np
import rawpy

from .errors import FalhaInesperada


@dataclass(frozen=True)
class _DadosEspaco:
    nome: str
    arquivo_icc: str
    espaco_libraw: rawpy.ColorSpace


class EspacoCor(Enum):
    SRGB = _DadosEspaco("sRGB", "sRGB-v4.icc", rawpy.ColorSpace.sRGB)
    ADOBE_RGB = _DadosEspaco("Adobe RGB (1998) compatível", "AdobeCompat-v4.icc", rawpy.ColorSpace.Adobe)
    PROPHOTO = _DadosEspaco("ProPhoto RGB (ROMM)", "ProPhoto-v4.icc", rawpy.ColorSpace.ProPhoto)

    @property
    def nome(self) -> str:
        return self.value.nome

    @property
    def libraw(self) -> rawpy.ColorSpace:
        return self.value.espaco_libraw


@lru_cache(maxsize=None)
def perfil_icc(espaco: EspacoCor) -> bytes:
    """Bytes do perfil ICC incorporado (recurso do pacote)."""
    return resources.files("aeroraw.resources.icc").joinpath(espaco.value.arquivo_icc).read_bytes()


def _tags_icc(icc: bytes) -> dict[bytes, bytes]:
    if len(icc) < 132 or icc[36:40] != b"acsp":
        raise FalhaInesperada(detalhe="perfil ICC inválido (assinatura 'acsp' ausente)")
    n = struct.unpack(">I", icc[128:132])[0]
    tags = {}
    for i in range(n):
        sig, deslocamento, tamanho = struct.unpack(">4sII", icc[132 + 12 * i : 144 + 12 * i])
        tags[sig] = icc[deslocamento : deslocamento + tamanho]
    return tags


@dataclass(frozen=True)
class CurvaParametrica:
    """Função paramétrica ICC tipo 3: Y = (aX + b)^g se X >= d; senão Y = cX.

    X é o valor codificado (0..1) e Y o valor linear (0..1).
    """

    g: float
    a: float
    b: float
    c: float
    d: float

    def para_linear(self, x: np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        return np.where(x >= self.d, np.power(np.maximum(self.a * x + self.b, 0.0), self.g), self.c * x)

    def para_codificado(self, y: np.ndarray) -> np.ndarray:
        """Inversa exata da função tipo 3."""
        y = np.asarray(y, dtype=np.float64)
        limiar = self.c * self.d
        return np.where(y < limiar, y / self.c, (np.power(y, 1.0 / self.g) - self.b) / self.a)


def curva_do_perfil(icc: bytes) -> CurvaParametrica:
    """Lê a curva (rTRC) do perfil; exige que os três canais usem a mesma curva tipo 3."""
    tags = _tags_icc(icc)
    trc = {canal: tags.get(canal) for canal in (b"rTRC", b"gTRC", b"bTRC")}
    if any(v is None for v in trc.values()) or len({v for v in trc.values()}) != 1:
        raise FalhaInesperada(detalhe="perfil ICC sem curvas TRC idênticas nos três canais")
    x = trc[b"rTRC"]
    if x[:4] != b"para" or struct.unpack(">H", x[8:10])[0] != 3:
        raise FalhaInesperada(detalhe="curva TRC não é paramétrica do tipo 3")
    g, a, b, c, d = (struct.unpack(">i", x[12 + 4 * k : 16 + 4 * k])[0] / 65536 for k in range(5))
    return CurvaParametrica(g, a, b, c, d)


@lru_cache(maxsize=None)
def lut_codificacao(espaco: EspacoCor) -> np.ndarray:
    """Tabela linear (índice 0..65535) -> valor codificado com a curva do perfil (uint16)."""
    curva = curva_do_perfil(perfil_icc(espaco))
    linear = np.arange(65536, dtype=np.float64) / 65535.0
    lut = np.clip(np.rint(curva.para_codificado(linear) * 65535.0), 0, 65535).astype(np.uint16)
    lut.setflags(write=False)
    return lut


def aplicar_lut(imagem: np.ndarray, lut: np.ndarray, linhas_por_faixa: int = 256) -> None:
    """Aplica a LUT sobre a própria imagem (uint16), em faixas, sem cópia integral."""
    if imagem.dtype != np.uint16 or lut.dtype != np.uint16 or lut.shape != (65536,):
        raise FalhaInesperada(detalhe="aplicar_lut exige imagem e LUT uint16 (65536 posições)")
    for y in range(0, imagem.shape[0], linhas_por_faixa):
        faixa = imagem[y : y + linhas_por_faixa]
        np.take(lut, faixa, out=faixa)


@lru_cache(maxsize=None)
def descricao_perfil(espaco: EspacoCor) -> str:
    """Descrição interna do perfil (tag 'desc', tipo 'mluc' no ICC v4), ex.: "ROMM"."""
    dados = _tags_icc(perfil_icc(espaco)).get(b"desc", b"")
    if dados[:4] != b"mluc":
        raise FalhaInesperada(detalhe="perfil ICC sem descrição 'mluc'")
    quantidade = struct.unpack(">I", dados[8:12])[0]
    if quantidade < 1:
        raise FalhaInesperada(detalhe="descrição do perfil ICC vazia")
    comprimento, deslocamento = struct.unpack(">II", dados[20:28])  # primeiro registro
    return dados[deslocamento : deslocamento + comprimento].decode("utf-16-be")
