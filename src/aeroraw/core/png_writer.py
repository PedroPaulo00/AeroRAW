"""Codificador PNG RGB 16 bits por canal, sem perdas (D-05).

Por que um codificador próprio:
- Pillow não grava RGB 16 bits (reduziria para 8 bits) — proibido no pipeline (D-06);
- OpenCV grava 16 bits, mas não grava iCCP/eXIf e exige uma cópia BGR inteira da imagem e o
  arquivo comprimido inteiro na memória.

Aqui a imagem é codificada em faixas de linhas e enviada ao zlib em fluxo: a memória extra fica
em poucas dezenas de MB, qualquer que seja a resolução. A imagem pode ser uma visão não contígua
(recortada e girada, como sai de ``core/pipeline.revelar``).

Formato (especificação PNG, 3ª edição): amostras de 16 bits em big-endian; cada linha recebe um
byte de filtro (0 Nenhum, 1 Sub, 2 Up, 3 Average, 4 Paeth), calculado sobre BYTES com bpp = 6.
Ordem dos chunks gravados: IHDR, auxiliares (iCCP, eXIf, tEXt), IDAT…, IEND.

Compressão em paralelo (Etapa 8, D-36) — a técnica do pigz:
- a imagem é dividida em SEGMENTOS de ~4 MB de linhas; cada segmento é filtrado e comprimido por
  uma linha de execução própria (o zlib libera o GIL), num fluxo deflate puro e independente;
- todo segmento, menos o último, termina com um "sync flush": um bloco vazio que alinha o fluxo
  ao byte, de modo que os segmentos concatenados formam UM fluxo deflate válido; o último
  termina com o bloco final (BFINAL);
- o fluxo zlib recebe o cabeçalho de 2 bytes do nível escolhido e, no fim, o Adler-32 de todos
  os dados filtrados, combinado a partir do Adler-32 de cada segmento.
O arquivo depende só da imagem, do nível, do filtro e do tamanho dos segmentos — nunca do número
de linhas de execução (teste). Medido no 5D Mark III (22 MP): 7,2 s com 1 linha, 2,0 s com 4,
1,5 s com 6; tamanho igual ao do fluxo único (+0,01%). A libpng decodifica e confere os pixels de
cada arquivo antes da publicação (``core/validator.py``).

A validação do arquivo gravado é feita por um decodificador INDEPENDENTE (libpng, ver
``core/validator.py``); ``ler_chunks`` só confere a estrutura e os CRCs.
"""
from __future__ import annotations

import struct
import zlib
from contextlib import closing
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Callable, Iterable

import numpy as np

from . import paralelo
from .errors import ConversaoCancelada, FalhaInesperada, FalhaVerificacao

ASSINATURA_PNG = b"\x89PNG\r\n\x1a\n"
BYTES_POR_PIXEL = 6               # RGB, 2 bytes por amostra
TAMANHO_IDAT = 1 << 20            # dados comprimidos por chunk IDAT
_BYTES_POR_SEGMENTO = 4 << 20     # bytes brutos por segmento deflate independente (define o arquivo)
_BYTES_POR_FAIXA = 1 << 20        # passo do filtro dentro do segmento (memória; não muda o arquivo)
_SOBRA_POR_SEGMENTO = 16          # sync flush + bloco extra no nível 0 (limite de tamanho)
# D-05, confirmado na Etapa 8 com fotos reais: níveis 4 a 9 dão o mesmo tamanho (± 0,01%) e o 6
# custa ~6% a mais de tempo que o 4 numa linha só; o nível 1 é 41% mais rápido, mas +1% maior.
NIVEL_PADRAO = 6


class Filtro(str, Enum):
    NENHUM = "nenhum"
    UP = "up"                     # padrão (D-05): rápido e com boa compressão em fotos
    PAETH = "paeth"
    ADAPTATIVO = "adaptativo"     # escolhe por linha o filtro de menor custo (mais lento)


FILTRO_PADRAO = Filtro.UP


# ---------------------------------------------------------------- chunks

def montar_chunk(tipo: bytes, dados: bytes) -> bytes:
    """Comprimento (big-endian), tipo, dados e CRC-32 de tipo+dados."""
    if len(tipo) != 4 or len(dados) > 0x7FFFFFFF:
        raise FalhaInesperada(detalhe=f"chunk PNG inválido: {tipo!r} com {len(dados)} bytes")
    return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))


def _palavra_chave(texto: str) -> bytes:
    """Palavra-chave PNG: Latin-1, 1–79 bytes, sem espaços nas pontas nem NUL."""
    chave = texto.encode("latin-1")
    if not 1 <= len(chave) <= 79 or chave != chave.strip() or b"\x00" in chave:
        raise FalhaInesperada(detalhe=f"palavra-chave PNG inválida: {texto!r}")
    return chave


def chunk_iccp(nome: str, icc: bytes) -> bytes:
    """iCCP: nome do perfil, NUL, método de compressão 0 (zlib) e o perfil comprimido."""
    return montar_chunk(b"iCCP", _palavra_chave(nome) + b"\x00\x00" + zlib.compress(icc, 9))


def chunk_exif(bloco: bytes) -> bytes:
    """eXIf: bloco TIFF completo (começa com II*\\0 ou MM\\0*), sem o prefixo "Exif\\0\\0"."""
    if bloco[:4] not in (b"II*\x00", b"MM\x00*"):
        raise FalhaInesperada(detalhe="bloco EXIF não começa com um cabeçalho TIFF")
    return montar_chunk(b"eXIf", bloco)


def chunk_texto(chave: str, valor: str) -> bytes:
    """tEXt (Latin-1)."""
    return montar_chunk(b"tEXt", _palavra_chave(chave) + b"\x00" + valor.encode("latin-1"))


def chunk_ihdr(largura: int, altura: int) -> bytes:
    # profundidade 16, tipo de cor 2 (RGB), compressão 0, filtro 0, sem entrelaçamento
    return montar_chunk(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 16, 2, 0, 0, 0))


# ---------------------------------------------------------------- filtros

def _filtrar(atual: np.ndarray, anterior: np.ndarray, filtro: Filtro) -> np.ndarray:
    """Filtra uma faixa (uint8, n x bytes_por_linha). ``anterior`` = linha de cima de cada linha.

    Devolve n x (1 + bytes_por_linha), com o byte do filtro na coluna 0. A aritmética uint8 do
    NumPy é módulo 256, exatamente como a especificação exige.
    """
    n, bytes_linha = atual.shape
    saida = np.empty((n, bytes_linha + 1), dtype=np.uint8)
    if filtro is Filtro.NENHUM:
        saida[:, 0] = 0
        saida[:, 1:] = atual
        return saida
    if filtro is Filtro.UP:
        saida[:, 0] = 2
        np.subtract(atual, anterior, out=saida[:, 1:])
        return saida
    esquerda = np.zeros_like(atual)
    esquerda[:, BYTES_POR_PIXEL:] = atual[:, :-BYTES_POR_PIXEL]
    acima_esquerda = np.zeros_like(atual)
    acima_esquerda[:, BYTES_POR_PIXEL:] = anterior[:, :-BYTES_POR_PIXEL]
    a, b, c = (x.astype(np.int16) for x in (esquerda, anterior, acima_esquerda))
    # Preditor de Paeth (especificação PNG, seção 9.4), vetorizado
    pa, pb, pc = np.abs(b - c), np.abs(a - c), np.abs(a + b - 2 * c)
    predito = np.where((pa <= pb) & (pa <= pc), esquerda, np.where(pb <= pc, anterior, acima_esquerda))
    paeth = atual - predito.astype(np.uint8)
    if filtro is Filtro.PAETH:
        saida[:, 0] = 4
        saida[:, 1:] = paeth
        return saida
    candidatos = (atual, atual - esquerda, atual - anterior, atual - ((a + b) >> 1).astype(np.uint8), paeth)
    # heurística da especificação: menor soma dos valores interpretados com sinal
    custos = np.stack([np.abs(x.view(np.int8).astype(np.int16)).sum(axis=1, dtype=np.int64) for x in candidatos])
    escolha = custos.argmin(axis=0)
    saida[:, 0] = escolha
    for codigo, dados in enumerate(candidatos):
        linhas = escolha == codigo
        if linhas.any():
            saida[linhas, 1:] = dados[linhas]
    return saida


# ---------------------------------------------------------------- codificação

def linhas_por_segmento_padrao(largura: int) -> int:
    return max(1, _BYTES_POR_SEGMENTO // (largura * BYTES_POR_PIXEL))


def tamanho_maximo_png(largura: int, altura: int, extras: int = 0) -> int:
    """Limite superior do tamanho do arquivo (nível 0 = blocos deflate sem compressão)."""
    bruto = altura * (1 + largura * BYTES_POR_PIXEL)
    # No nível 0 o zlib grava blocos "stored" (5 bytes de cabeçalho), menores que 64 KiB quando a
    # entrada chega em faixas: conta-se 1 bloco por KiB (margem de 0,5%), nunca menos que o real.
    blocos = bruto // 1024 + 1
    # Cada segmento paralelo termina com um sync flush e começa um bloco novo
    segmentos = -(-altura // linhas_por_segmento_padrao(largura))
    deflate = bruto + 5 * blocos + _SOBRA_POR_SEGMENTO * segmentos + 6
    idats = deflate // TAMANHO_IDAT + 1
    return len(ASSINATURA_PNG) + 25 + extras + deflate + 12 * idats + 12


def adler32_combinar(adler1: int, adler2: int, tamanho2: int) -> int:
    """Adler-32 de A+B a partir do Adler-32 de A, do de B e do tamanho de B.

    Transcrição de ``adler32_combine`` do zlib (o módulo zlib do Python não a expõe).
    """
    base = 65521
    resto = tamanho2 % base
    soma1 = adler1 & 0xFFFF
    soma2 = (resto * soma1) % base
    soma1 += (adler2 & 0xFFFF) + base - 1
    soma2 += ((adler1 >> 16) & 0xFFFF) + ((adler2 >> 16) & 0xFFFF) + base - resto
    if soma1 >= base:
        soma1 -= base
    if soma1 >= base:
        soma1 -= base
    if soma2 >= base << 1:
        soma2 -= base << 1
    if soma2 >= base:
        soma2 -= base
    return soma1 | (soma2 << 16)


def _linha_big_endian(imagem: np.ndarray, y: int, bytes_linha: int) -> np.ndarray:
    """A linha ``y`` como bytes big-endian (1 x bytes_linha); zeros acima da primeira linha."""
    if y < 0:
        return np.zeros((1, bytes_linha), dtype=np.uint8)
    return np.ascontiguousarray(imagem[y : y + 1], dtype=">u2").view(np.uint8).reshape(1, bytes_linha)


def codificar_png16(
    saida: BinaryIO,
    imagem: np.ndarray,
    nivel: int = NIVEL_PADRAO,
    filtro: Filtro = FILTRO_PADRAO,
    chunks_auxiliares: Iterable[bytes] = (),
    linhas_por_faixa: int | None = None,
    cancelado: Callable[[], bool] | None = None,
    progresso: Callable[[float], None] | None = None,
    nucleos: int | None = None,
    linhas_por_segmento: int | None = None,
) -> None:
    """Grava ``imagem`` (uint16, altura x largura x 3) como PNG RGB 16 bits em ``saida``.

    ``cancelado`` é consultado antes de começar e a cada segmento gravado; se devolver True, lança
    ``ConversaoCancelada`` (quem chamou descarta o arquivo parcial). ``progresso`` recebe a fração
    concluída (0–1). ``nucleos``: linhas de execução da compressão (None = padrão da máquina).
    ``linhas_por_segmento`` e ``linhas_por_faixa`` existem para os testes; ``nucleos`` e
    ``linhas_por_faixa`` não mudam o arquivo gerado.
    """
    if imagem.dtype != np.uint16 or imagem.ndim != 3 or imagem.shape[2] != 3:
        raise FalhaInesperada(detalhe=f"codificar_png16 espera uint16 HxWx3, recebeu {imagem.dtype} {imagem.shape}")
    if not 0 <= nivel <= 9:
        raise FalhaInesperada(detalhe=f"nível de compressão fora de 0–9: {nivel}")
    filtro = Filtro(filtro)
    altura, largura = imagem.shape[:2]
    if altura == 0 or largura == 0 or altura > 0x7FFFFFFF or largura > 0x7FFFFFFF:
        raise FalhaInesperada(detalhe=f"dimensões inválidas para PNG: {largura}x{altura}")
    bytes_linha = largura * BYTES_POR_PIXEL
    linhas_seg = linhas_por_segmento or linhas_por_segmento_padrao(largura)
    linhas_faixa = linhas_por_faixa or max(1, _BYTES_POR_FAIXA // bytes_linha)
    segmentos = [(y, min(altura, y + linhas_seg)) for y in range(0, altura, linhas_seg)]
    ultimo = len(segmentos) - 1

    def comprimir(indice: int) -> tuple[bytes, int, int]:
        """Filtra e comprime um segmento (roda numa linha de execução do conjunto)."""
        y0, y1 = segmentos[indice]
        # deflate puro (wbits negativo: sem cabeçalho nem Adler-32, montados no fim)
        compressor = zlib.compressobj(nivel, zlib.DEFLATED, -15, 9)
        partes: list[bytes] = []
        adler, tamanho = 1, 0
        # o filtro de cada linha depende da linha de cima, mesmo que ela seja do segmento anterior
        acima = _linha_big_endian(imagem, y0 - 1, bytes_linha)
        for y in range(y0, y1, linhas_faixa):
            faixa = imagem[y : min(y1, y + linhas_faixa)]
            # cópia só desta faixa, já em big-endian (aceita visões não contíguas)
            atual = np.ascontiguousarray(faixa, dtype=">u2").view(np.uint8).reshape(faixa.shape[0], bytes_linha)
            anterior = np.concatenate([acima, atual[:-1]], axis=0) if filtro is not Filtro.NENHUM else atual
            filtrado = _filtrar(atual, anterior, filtro)
            adler = zlib.adler32(filtrado, adler)
            tamanho += filtrado.size
            partes.append(compressor.compress(filtrado))
            acima = atual[-1:].copy()
        partes.append(compressor.flush(zlib.Z_FINISH if indice == ultimo else zlib.Z_SYNC_FLUSH))
        return b"".join(partes), adler, tamanho

    if cancelado is not None and cancelado():
        raise ConversaoCancelada(detalhe=f"cancelada antes da linha 0 de {altura}")
    saida.write(ASSINATURA_PNG)
    saida.write(chunk_ihdr(largura, altura))
    for c in chunks_auxiliares:
        saida.write(c)

    # cabeçalho zlib do nível escolhido (CMF/FLG), idêntico ao que o zlib grava num fluxo único
    pendente = bytearray(zlib.compress(b"", nivel)[:2])

    def emitir(dados: bytes) -> None:
        pendente.extend(dados)
        while len(pendente) >= TAMANHO_IDAT:
            saida.write(montar_chunk(b"IDAT", bytes(pendente[:TAMANHO_IDAT])))
            del pendente[:TAMANHO_IDAT]

    adler_total = 1
    with closing(paralelo.em_ordem(comprimir, range(len(segmentos)), nucleos)) as resultados:
        for indice, (dados, adler, tamanho) in enumerate(resultados):
            adler_total = adler32_combinar(adler_total, adler, tamanho)
            emitir(dados)
            fim = segmentos[indice][1]
            if progresso is not None:
                progresso(fim / altura)
            if indice < ultimo and cancelado is not None and cancelado():
                raise ConversaoCancelada(detalhe=f"cancelada na linha {fim} de {altura}")
    emitir(struct.pack(">I", adler_total))
    saida.write(montar_chunk(b"IDAT", bytes(pendente)))  # o último (sempre há dados após o flush)
    saida.write(montar_chunk(b"IEND", b""))


# ---------------------------------------------------------------- leitura da estrutura

def ler_chunks(caminho: str | Path, incluir_idat: bool = False) -> list[tuple[bytes, bytes]]:
    """Lista (tipo, dados) de todos os chunks, conferindo assinatura, CRCs e o fim do arquivo.

    Os dados dos IDAT só são devolvidos com ``incluir_idat=True`` (senão, b"").
    Não decodifica pixels: isso é feito pela libpng (``core/validator.py``).
    """
    chunks: list[tuple[bytes, bytes]] = []
    with open(caminho, "rb") as f:
        if f.read(8) != ASSINATURA_PNG:
            raise FalhaVerificacao(detalhe="assinatura PNG ausente")
        while True:
            cabecalho = f.read(8)
            if len(cabecalho) < 8:
                raise FalhaVerificacao(detalhe="arquivo termina antes do IEND")
            comprimento, tipo = struct.unpack(">I4s", cabecalho)
            if comprimento > 0x7FFFFFFF:
                raise FalhaVerificacao(detalhe=f"comprimento inválido no chunk {tipo!r}")
            crc = zlib.crc32(tipo)
            dados = bytearray()
            restante = comprimento
            while restante:
                bloco = f.read(min(restante, 1 << 20))
                if not bloco:
                    raise FalhaVerificacao(detalhe=f"chunk {tipo!r} truncado")
                crc = zlib.crc32(bloco, crc)
                if tipo != b"IDAT" or incluir_idat:
                    dados.extend(bloco)
                restante -= len(bloco)
            lido = f.read(4)
            if len(lido) < 4 or struct.unpack(">I", lido)[0] != crc:
                raise FalhaVerificacao(detalhe=f"CRC inválido no chunk {tipo!r}")
            chunks.append((tipo, bytes(dados)))
            if tipo == b"IEND":
                if f.read(1):
                    raise FalhaVerificacao(detalhe="dados após o IEND")
                return chunks


def extrair_iccp(dados: bytes) -> tuple[str, bytes]:
    """(nome, perfil descomprimido) a partir dos dados de um chunk iCCP."""
    fim_nome = dados.index(b"\x00")
    if dados[fim_nome + 1] != 0:
        raise FalhaVerificacao(detalhe="iCCP com método de compressão desconhecido")
    return dados[:fim_nome].decode("latin-1"), zlib.decompress(dados[fim_nome + 2 :])
