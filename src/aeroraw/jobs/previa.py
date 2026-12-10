"""Imagens e dados para a TELA. Roda no processo de trabalho; nada daqui chega ao PNG (D-31).

- Lista e prévia: usam o JPEG que a câmera embutiu no CR2. É rápido, mas NÃO é a revelação
  (tem Picture Style da Canon); a interface avisa isso. Nunca é fonte da conversão.
- Comparação: revela o CR2 com as MESMAS opções da conversão e decodifica o PNG pela libpng.
  A igualdade é decidida pelo SHA-256 de TODOS os pixels; as imagens reduzidas e os recortes
  são apenas para mostrar. A revelação é liberada antes de decodificar o PNG (memória).
"""
from __future__ import annotations

import math
import os
import traceback
from dataclasses import dataclass

import numpy as np
import rawpy

from ..config.modes import OpcoesRevelacao
from ..core.color import perfil_icc
from ..core.errors import ErroAeroRAW, FalhaInesperada, FalhaMetadados, FalhaVerificacao, traduzir_oserror
from ..core.geometry import orientar
from ..core.hashing import sha256_arquivo, sha256_pixels
from ..core.metadata import ler_metadados_varios
from ..core.metricas import Comparacao, comparar
from ..core.pipeline import revelar
from ..core.png_writer import extrair_iccp, ler_chunks
from ..core.raw_decoder import Dimensoes, abrir_raw, dimensoes_do_raw
from ..core.validator import decodificar_libpng
from .tasks import ResultadoInspecao

LADO_MINIATURA = 144
LADO_PREVIA = 1280
GRADE = 3                      # regiões 3x3 para o detalhe a 100%
RECORTE = (600, 450)           # largura, altura do detalhe


@dataclass(frozen=True)
class ImagemTela:
    """RGB contíguo, linha a linha. ``bits`` = 8 (JPEG da câmera) ou 16 (revelação/PNG)."""

    largura: int
    altura: int
    bits: int
    dados: bytes


@dataclass(frozen=True)
class ItemLista:
    inspecao: ResultadoInspecao
    miniatura: ImagemTela | None


@dataclass(frozen=True)
class LadoComparacao:
    previa: ImagemTela
    recortes: tuple[ImagemTela, ...]  # GRADE*GRADE, em ordem de leitura
    icc: bytes
    sha256_pixels: str
    largura: int
    altura: int


@dataclass(frozen=True)
class ComparacaoVisual:
    revelacao: LadoComparacao
    png: LadoComparacao
    identicas: bool
    metricas: Comparacao | None   # só quando há diferença e as dimensões coincidem


def reduzir(imagem: np.ndarray, lado_maximo: int) -> np.ndarray:
    """Redução por média de blocos k×k (fator inteiro), em faixas, sem cópia integral da imagem."""
    h, w = imagem.shape[:2]
    k = max(1, math.ceil(max(h, w) / lado_maximo))
    if k == 1:
        return np.ascontiguousarray(imagem)
    hs, ws = max(1, h // k), max(1, w // k)
    saida = np.empty((hs, ws, 3), imagem.dtype)
    for y in range(0, hs, 64):
        n = min(64, hs - y)
        faixa = imagem[y * k : (y + n) * k, : ws * k]
        soma = faixa.reshape(n, k, ws, k, 3).sum(axis=(1, 3), dtype=np.uint32)
        saida[y : y + n] = (soma + k * k // 2) // (k * k)
    return saida


def regiao(largura: int, altura: int, indice: int) -> tuple[int, int, int, int]:
    """Retângulo (x, y, w, h) da região ``indice`` da grade, centrado na célula e dentro da imagem."""
    linha, coluna = divmod(indice, GRADE)
    w, h = min(RECORTE[0], largura), min(RECORTE[1], altura)
    cx = (2 * coluna + 1) * largura // (2 * GRADE)
    cy = (2 * linha + 1) * altura // (2 * GRADE)
    return min(max(0, cx - w // 2), largura - w), min(max(0, cy - h // 2), altura - h), w, h


def _tela(imagem: np.ndarray) -> ImagemTela:
    a = np.ascontiguousarray(imagem)
    return ImagemTela(a.shape[1], a.shape[0], 8 * a.dtype.itemsize, a.tobytes())


def _miniatura_aberta(raw: "rawpy.RawPy", lado_maximo: int) -> ImagemTela | None:
    import cv2

    flip = int(raw.sizes.flip)
    try:
        embutida = raw.extract_thumb()
    except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError):
        return None
    if embutida.format != rawpy.ThumbFormat.JPEG:
        return None
    dados = np.frombuffer(embutida.data, np.uint8)
    # IGNORE_ORIENTATION: a rotação é aplicada por nós, a partir do CR2
    bgr = cv2.imdecode(dados, cv2.IMREAD_REDUCED_COLOR_2 | cv2.IMREAD_IGNORE_ORIENTATION)
    if bgr is None:
        return None
    return _tela(orientar(reduzir(bgr[..., ::-1], lado_maximo), flip))


def previa_camera(caminho: str, lado_maximo: int = LADO_PREVIA) -> ImagemTela | None:
    """JPEG embutido pela câmera, reduzido e já girado. ``None`` se não houver."""
    with abrir_raw(caminho, descompactar=False) as raw:
        return _miniatura_aberta(raw, lado_maximo)


def _cabecalho_e_miniatura(caminho: str) -> tuple[Dimensoes, ImagemTela | None]:
    """Abre o CR2 UMA vez (estrutura + cabeçalho, sem descompactar o sensor)."""
    with abrir_raw(caminho, descompactar=False) as raw:
        dimensoes = dimensoes_do_raw(raw)
        try:
            miniatura = _miniatura_aberta(raw, LADO_MINIATURA)
        except Exception:  # miniatura danificada não invalida a foto: a conversão não a usa
            miniatura = None
    return dimensoes, miniatura


def itens_da_lista(caminhos: list[str], tempo_limite_metadados: float = 60.0,
                   ) -> list[tuple[ItemLista | None, dict[str, str] | None]]:
    """Dados rápidos e miniaturas de VÁRIAS fotos: (item, None) ou (None, erro.para_dict()) cada.

    Mais rápida que uma foto por vez (Etapa 8): o ExifTool parte uma só vez para o grupo inteiro
    (~0,2 s por partida) e o arquivo não é lido por inteiro (sem SHA-256: a lista nunca grava nada
    e a conversão confere o SHA-256 antes e depois). Não descompacta o sensor: corrupção nos dados
    da imagem só aparece na conversão (D-21).
    """
    metadados = ler_metadados_varios(caminhos, tempo_limite_metadados)
    resultados: list[tuple[ItemLista | None, dict[str, str] | None]] = []
    for caminho in caminhos:
        absoluto = os.path.abspath(caminho)
        try:
            try:
                dimensoes, miniatura = _cabecalho_e_miniatura(absoluto)
                tamanho = os.path.getsize(absoluto)
            except OSError as e:
                raise traduzir_oserror(e, absoluto) from e
            lido = metadados.get(os.path.normcase(absoluto))
            avisos = ()
            if isinstance(lido, FalhaMetadados):
                avisos, lido = (f"{lido.mensagem} {lido.detalhe}".strip(),), None
            inspecao = ResultadoInspecao(absoluto, tamanho, None, dimensoes, None, lido, avisos)
            resultados.append((ItemLista(inspecao, miniatura), None))
        except ErroAeroRAW as e:
            resultados.append((None, e.para_dict()))
        except Exception:  # uma foto estranha não pode derrubar o grupo inteiro
            resultados.append((None, FalhaInesperada(detalhe=traceback.format_exc()).para_dict()))
    return resultados


def item_da_lista(caminho: str, tempo_limite_metadados: float = 60.0) -> ItemLista:
    """Uma foto só (lança o erro dela)."""
    item, erro = itens_da_lista([caminho], tempo_limite_metadados)[0]
    if erro is not None:
        raise ErroAeroRAW.de_dict(erro)
    return item


def _lado(imagem: np.ndarray, icc: bytes) -> LadoComparacao:
    altura, largura = imagem.shape[:2]
    recortes = []
    for i in range(GRADE * GRADE):
        x, y, w, h = regiao(largura, altura, i)
        recortes.append(_tela(imagem[y : y + h, x : x + w]))
    return LadoComparacao(_tela(reduzir(imagem, LADO_PREVIA)), tuple(recortes), icc, sha256_pixels(imagem),
                          largura, altura)


def _icc_do_png(caminho: str) -> bytes:
    for tipo, dados in ler_chunks(caminho):
        if tipo == b"iCCP":
            return extrair_iccp(dados)[1]
    raise FalhaVerificacao("O PNG não tem perfil de cor incorporado.", "iCCP ausente")


def comparar_revelacao_png(cr2: str, png: str, opcoes: OpcoesRevelacao | None = None) -> ComparacaoVisual:
    opcoes = opcoes or OpcoesRevelacao()
    cr2, png = os.path.abspath(cr2), os.path.abspath(png)
    antes = sha256_arquivo(cr2)
    lado_png_icc = _icc_do_png(png)  # falha cedo, antes da revelação, se o PNG sumiu ou está danificado

    revelada = revelar(cr2, opcoes).imagem
    lado_a = _lado(revelada, perfil_icc(opcoes.espaco))
    del revelada

    decodificada = decodificar_libpng(png)
    lado_b = _lado(decodificada, lado_png_icc)  # cores exibidas pelo perfil DO PRÓPRIO PNG
    mesmas_dimensoes = (lado_a.largura, lado_a.altura) == (lado_b.largura, lado_b.altura)
    identicas = mesmas_dimensoes and lado_a.sha256_pixels == lado_b.sha256_pixels

    metricas = None
    if mesmas_dimensoes and not identicas:
        # caso excepcional (arquivo alterado depois da conversão): vale revelar de novo para medir
        metricas = comparar(revelar(cr2, opcoes).imagem, decodificada)
    if sha256_arquivo(cr2) != antes:
        raise FalhaVerificacao("O CR2 mudou durante a comparação.", "SHA-256 diferente")
    return ComparacaoVisual(lado_a, lado_b, identicas, metricas)
