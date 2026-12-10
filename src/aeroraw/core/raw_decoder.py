"""Abertura segura de CR2 pela LibRaw e extração dos dados do sensor.

Regras:
- o arquivo é verificado estruturalmente antes (ver cr2_structure);
- no rawpy 0.28 apenas ``sizes``, ``color_desc`` e ``num_colors`` vêm do cabeçalho.
  Os demais atributos (níveis, balanço, ``other``, ``raw_type``…) descompactam o
  sensor **implicitamente**, e um ``unpack()`` posterior gera "out of order call".
  Por isso ``unpack()`` é chamado logo após abrir quando os dados são necessários;
- nenhuma revelação é feita aqui (isso é a Etapa 3);
- este módulo só deve ser usado dentro do processo de trabalho (jobs/worker).
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Iterator

import rawpy

from .cr2_structure import verificar_estrutura_cr2
from .errors import (
    ArquivoCorrompido,
    ErroAeroRAW,
    FalhaDecodificacao,
    FormatoNaoSuportado,
    MemoriaInsuficiente,
)


class TipoRaw(str, Enum):
    BAYER = "bayer"          # mosaico do sensor: precisa de demosaicing
    REDUZIDO = "sraw_mraw"   # sRAW/mRAW: já demosaicado pela câmera


@dataclass(frozen=True)
class Dimensoes:
    """Lidas só do cabeçalho: não garantem que os dados do sensor estejam íntegros."""

    largura_sensor: int
    altura_sensor: int
    largura_visivel: int          # área útil entregue pela LibRaw (antes da rotação)
    altura_visivel: int
    margem_esquerda: int          # posição da área visível dentro do sensor bruto
    margem_topo: int
    largura_saida: int            # já considerando a orientação
    altura_saida: int
    # Recorte informado pela LibRaw (esquerda, topo, largura, altura), em coordenadas do
    # SENSOR BRUTO. Atenção: tem erro de 1 pixel em vários modelos e está errado na G12
    # (spike s33, D-19) — o recorte oficial vem das bordas da Canon (core/geometry.py).
    recorte_camera: tuple[int, int, int, int] | None
    rotacao_libraw: int           # sizes.flip: 0, 3 (180°), 5 (90° anti-horário), 6 (90° horário)


@dataclass(frozen=True)
class InfoSensor:
    """Exige descompactar o sensor; obtê-la já comprova que os dados são decodificáveis."""

    dimensoes: Dimensoes
    tipo: TipoRaw
    niveis_preto: tuple[int, ...]
    nivel_branco: int             # máximo usado pela LibRaw
    nivel_branco_camera: tuple[int, ...] | None  # saturação registrada pela câmera (ver D-16)
    balanco_camera: tuple[float, ...]
    balanco_luz_do_dia: tuple[float, ...]
    padrao_cfa: tuple[tuple[int, ...], ...] | None
    descricao_cores: str
    iso: float
    tempo_exposicao: float
    abertura: float
    distancia_focal: float


def _traduzir_libraw(erro: Exception) -> ErroAeroRAW:
    detalhe = f"{type(erro).__name__}: {erro}"
    if isinstance(erro, (rawpy.LibRawDataError, rawpy.LibRawIOError)):
        return ArquivoCorrompido(detalhe=detalhe)
    if isinstance(erro, rawpy.LibRawFileUnsupportedError):
        return FormatoNaoSuportado(detalhe=detalhe)
    # Falta de memória durante a revelação chega como "mempool overflow" na LibRaw 0.22: medido na
    # Etapa 8 com o 5DS R num processo limitado a 400 e 600 MB (com 1000 MB a conversão passa).
    # Traduzida como memória insuficiente: mensagem certa para o usuário, e a fila tenta de novo
    # sozinha quando havia outra conversão ao mesmo tempo.
    if isinstance(erro, (rawpy.LibRawUnsufficientMemoryError, rawpy.LibRawMemPoolOverflowError)):
        return MemoriaInsuficiente(detalhe=detalhe)
    return FalhaDecodificacao(detalhe=detalhe)


@contextmanager
def abrir_raw(caminho: str | os.PathLike[str], descompactar: bool = True) -> Iterator["rawpy.RawPy"]:
    """Abre um CR2 somente para leitura e garante o fechamento (libera a memória).

    Erros da LibRaw, inclusive os levantados dentro do bloco ``with``, são
    convertidos nos erros tipados do AeroRAW.
    """
    verificar_estrutura_cr2(caminho)
    try:
        raw = rawpy.imread(os.fspath(caminho))
        try:
            if descompactar:
                raw.unpack()
            yield raw
        finally:
            raw.close()
    except rawpy.LibRawError as e:
        raise _traduzir_libraw(e) from e
    except MemoryError as e:
        raise MemoriaInsuficiente(detalhe="MemoryError") from e


def dimensoes_saida(largura: int, altura: int, rotacao_libraw: int) -> tuple[int, int]:
    """Nas rotações de 90° (flip 5 e 6) largura e altura se invertem."""
    return (altura, largura) if rotacao_libraw in (5, 6) else (largura, altura)


def dimensoes_do_raw(raw: "rawpy.RawPy") -> Dimensoes:
    """Dimensões de um arquivo já aberto (só o cabeçalho; não descompacta o sensor)."""
    s = raw.sizes
    recorte = None
    if s.crop_width and s.crop_height:
        recorte = (int(s.crop_left_margin), int(s.crop_top_margin), int(s.crop_width), int(s.crop_height))
    largura_saida, altura_saida = dimensoes_saida(int(s.width), int(s.height), int(s.flip))
    return Dimensoes(
        largura_sensor=int(s.raw_width),
        altura_sensor=int(s.raw_height),
        largura_visivel=int(s.width),
        altura_visivel=int(s.height),
        margem_esquerda=int(s.left_margin),
        margem_topo=int(s.top_margin),
        largura_saida=largura_saida,
        altura_saida=altura_saida,
        recorte_camera=recorte,
        rotacao_libraw=int(s.flip),
    )


def ler_dimensoes(caminho: str | os.PathLike[str]) -> Dimensoes:
    """Leitura rápida (estrutura + cabeçalho), para listar a fila."""
    with abrir_raw(caminho, descompactar=False) as raw:
        return dimensoes_do_raw(raw)


def ler_info_sensor(caminho: str | os.PathLike[str]) -> InfoSensor:
    """Descompacta o sensor e extrai seus parâmetros; detecta dados corrompidos."""
    with abrir_raw(caminho) as raw:
        outros = raw.other
        branco_camera = raw.camera_white_level_per_channel
        tipo = TipoRaw.BAYER if raw.raw_type == rawpy.RawType.Flat else TipoRaw.REDUZIDO
        padrao = raw.raw_pattern if tipo is TipoRaw.BAYER else None
        return InfoSensor(
            dimensoes=dimensoes_do_raw(raw),
            tipo=tipo,
            niveis_preto=tuple(int(v) for v in raw.black_level_per_channel),
            nivel_branco=int(raw.white_level),
            nivel_branco_camera=None if branco_camera is None else tuple(int(v) for v in branco_camera),
            balanco_camera=tuple(float(v) for v in raw.camera_whitebalance),
            balanco_luz_do_dia=tuple(float(v) for v in raw.daylight_whitebalance),
            padrao_cfa=None if padrao is None else tuple(tuple(int(v) for v in linha) for linha in padrao),
            descricao_cores=raw.color_desc.decode("ascii", "replace"),
            iso=float(outros.iso_speed),
            tempo_exposicao=float(outros.shutter_speed),
            abertura=float(outros.aperture),
            distancia_focal=float(outros.focal_length),
        )
