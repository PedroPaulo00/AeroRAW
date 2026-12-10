"""Verificação estrutural do contêiner CR2, antes de entregar o arquivo à LibRaw.

Por que existe: a LibRaw detecta a maioria dos danos, mas **aceita sem erro** um
CR2 ao qual faltam os últimos bytes (spike s12). Aqui conferimos, sem decodificar:

1. assinatura CR2 (TIFF little-endian + marca "CR" versão 2);
2. todos os diretórios (IFDs) e blocos de dados cabem dentro do arquivo;
3. o bloco RAW é um JPEG sem perdas com marcador inicial (FFD8) e final (FFD9).

Limite conhecido: o CR2 não possui soma de verificação. Uma alteração de poucos
bytes dentro do fluxo comprimido pode ser indetectável (spike s13).
"""
from __future__ import annotations

import os
import struct
from typing import BinaryIO

from .errors import ArquivoCorrompido, FormatoInvalido, traduzir_oserror

_MAX_IFDS = 16
_JANELA_FIM_JPEG = 64  # tolera eventual preenchimento após o marcador FFD9

_TAG_STRIP_OFFSETS, _TAG_STRIP_BYTES = 0x0111, 0x0117
_TAG_JPEG_OFFSET, _TAG_JPEG_BYTES = 0x0201, 0x0202
_TIPOS_INTEIROS = {3: ("H", 2), 4: ("I", 4)}  # SHORT, LONG


def verificar_estrutura_cr2(caminho: str | os.PathLike[str]) -> None:
    """Levanta FormatoInvalido ou ArquivoCorrompido; não retorna nada se estiver íntegro."""
    try:
        with open(caminho, "rb") as f:
            tamanho = os.fstat(f.fileno()).st_size
            _verificar(f, tamanho)
    except OSError as e:
        raise traduzir_oserror(e, caminho) from e


def _ler(f: BinaryIO, posicao: int, quantidade: int, tamanho: int) -> bytes:
    if posicao < 0 or posicao + quantidade > tamanho:
        raise ArquivoCorrompido(
            "O arquivo CR2 está incompleto (truncado).",
            f"leitura de {quantidade} bytes em {posicao} excede o tamanho {tamanho}",
        )
    f.seek(posicao)
    return f.read(quantidade)


def _valores(f: BinaryIO, entrada: tuple[int, int, bytes], tamanho: int) -> list[int]:
    """Valores inteiros de uma entrada TIFF (embutidos nos 4 bytes ou apontados por eles)."""
    tipo, contagem, campo = entrada
    if tipo not in _TIPOS_INTEIROS or not 0 < contagem <= 65536:
        raise ArquivoCorrompido(detalhe=f"entrada TIFF inválida (tipo={tipo}, contagem={contagem})")
    letra, largura = _TIPOS_INTEIROS[tipo]
    total = largura * contagem
    dados = campo[:total] if total <= 4 else _ler(f, struct.unpack("<I", campo)[0], total, tamanho)
    return list(struct.unpack(f"<{contagem}{letra}", dados))


def _verificar(f: BinaryIO, tamanho: int) -> None:
    if tamanho == 0:
        raise FormatoInvalido("O arquivo está vazio.")
    if tamanho < 16:
        raise FormatoInvalido(detalhe=f"arquivo com apenas {tamanho} bytes")
    cabecalho = _ler(f, 0, 16, tamanho)
    if cabecalho[:4] != b"II*\x00" or cabecalho[8:11] != b"CR\x02":
        raise FormatoInvalido(detalhe=f"cabeçalho {cabecalho.hex()}")

    primeiro_ifd, ifd_raw = struct.unpack("<I4xI", cabecalho[4:16])
    posicao = primeiro_ifd
    visitados: set[int] = set()
    raw_verificado = False
    while posicao:
        if posicao in visitados or len(visitados) >= _MAX_IFDS:
            raise ArquivoCorrompido(detalhe="cadeia de IFDs em ciclo ou longa demais")
        visitados.add(posicao)
        n = struct.unpack("<H", _ler(f, posicao, 2, tamanho))[0]
        bloco = _ler(f, posicao + 2, 12 * n + 4, tamanho)
        tags = {}
        for i in range(n):
            tag, tipo, contagem = struct.unpack_from("<HHI", bloco, 12 * i)
            tags[tag] = (tipo, contagem, bloco[12 * i + 8 : 12 * i + 12])

        for tag_ini, tag_tam in ((_TAG_STRIP_OFFSETS, _TAG_STRIP_BYTES), (_TAG_JPEG_OFFSET, _TAG_JPEG_BYTES)):
            if tag_ini not in tags or tag_tam not in tags:
                continue
            inicios = _valores(f, tags[tag_ini], tamanho)
            tamanhos = _valores(f, tags[tag_tam], tamanho)
            for inicio, comprimento in zip(inicios, tamanhos):
                if inicio + comprimento > tamanho:
                    raise ArquivoCorrompido(
                        "O arquivo CR2 está incompleto (truncado).",
                        f"bloco {inicio}+{comprimento} excede o tamanho {tamanho}",
                    )
            if posicao == ifd_raw:
                _verificar_jpeg_raw(f, inicios[0], sum(tamanhos), tamanho)
                raw_verificado = True
        posicao = struct.unpack_from("<I", bloco, 12 * n)[0]

    if not raw_verificado:
        raise ArquivoCorrompido(detalhe=f"bloco RAW (IFD em {ifd_raw}) não encontrado")


def _verificar_jpeg_raw(f: BinaryIO, inicio: int, comprimento: int, tamanho: int) -> None:
    if comprimento < 4 or _ler(f, inicio, 3, tamanho) != b"\xff\xd8\xff":
        raise ArquivoCorrompido(detalhe="bloco RAW não começa com o marcador JPEG FFD8")
    janela = min(comprimento, _JANELA_FIM_JPEG)
    if b"\xff\xd9" not in _ler(f, inicio + comprimento - janela, janela, tamanho):
        raise ArquivoCorrompido(detalhe="bloco RAW sem o marcador final JPEG FFD9")
