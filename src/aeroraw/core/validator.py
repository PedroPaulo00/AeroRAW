"""Verificação do PNG gravado, ANTES de ele receber o nome final (D-10, D-14, D-28).

Cada conferência vira um ``ItemVerificacao`` com a EVIDÊNCIA medida (para o relatório técnico).
Na primeira divergência, ``FalhaVerificacao`` é lançada e o arquivo é descartado.

Itens: estrutura e CRCs; 16 bits e 3 canais (IHDR); resolução; perfil ICC e bloco EXIF idênticos
byte a byte; decodificação por um decodificador INDEPENDENTE (libpng, via OpenCV); SHA-256 dos
pixels decodificados == SHA-256 da revelação; metadados lidos de volta por um leitor externo
(ExifTool). PSNR/SSIM não se aplicam aqui: a comparação é bit a bit (ver ``core/metricas.py``).

Regra: nunca validar com o nosso próprio decodificador — ele poderia ter o mesmo erro do nosso
codificador. A libpng é a implementação de referência do formato.
"""
from __future__ import annotations

import hashlib
import mmap
import re
import struct
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from .color import EspacoCor, descricao_perfil
from .errors import FalhaMetadados, FalhaVerificacao, MemoriaInsuficiente
from .hashing import sha256_pixels
from .metadata import MetadadosCamera, ler_metadados_png
from .png_writer import extrair_iccp, ler_chunks

_CV_SEM_MEMORIA = -4  # cv::Error::StsNoMem


@dataclass(frozen=True)
class ItemVerificacao:
    nome: str
    aprovado: bool | None        # None = não se aplica (o motivo fica na evidência)
    evidencia: str


@dataclass(frozen=True)
class ResultadoVerificacao:
    largura: int
    altura: int
    chunks: tuple[str, ...]        # ordem dos chunks (IDAT agrupados)
    quantidade_idat: int
    icc_identico: bool
    exif_identico: bool | None     # None = gravado sem EXIF (opção do usuário)
    sha256_pixels: str             # dos pixels decodificados pela libpng
    itens: tuple[ItemVerificacao, ...] = ()


@lru_cache(maxsize=1)
def versao_libpng() -> str:
    import cv2

    # Linha típica: "PNG:   build (ver 1.6.57)"
    linha = re.search(r"PNG:\s*(.+)", cv2.getBuildInformation())
    versao = re.search(r"ver\s*([\d.]+)", linha.group(1)) if linha else None
    texto = versao.group(1) if versao else (linha.group(1).strip() if linha else "versão não informada")
    return f"OpenCV {cv2.__version__}, libpng {texto}"


def decodificar_libpng(caminho: str | Path) -> np.ndarray:
    """Decodifica com a libpng (OpenCV) e devolve uma visão RGB uint16 (H x W x 3).

    O arquivo é MAPEADO na memória e entregue ao ``imdecode`` (``cv2.imread`` não abre caminhos com
    acentos no Windows). Mapeado, e não copiado: as páginas do arquivo não contam como memória
    privada do processo e são as primeiras que o Windows descarta se faltar memória (5DS R: pico
    de memória privada 1179 → 953 MB, Etapa 8). O mapeamento é fechado antes de devolver — no
    Windows um arquivo mapeado não pode ser renomeado nem apagado (publicação e limpeza).
    ``IMREAD_UNCHANGED`` mantém os 16 bits e ignora a orientação EXIF.
    """
    import cv2  # importado só aqui: custa ~4 MB e só a verificação usa

    try:
        with open(caminho, "rb") as arquivo, mmap.mmap(arquivo.fileno(), 0, access=mmap.ACCESS_READ) as mapa:
            dados = np.frombuffer(mapa, dtype=np.uint8)
            try:
                imagem = cv2.imdecode(dados, cv2.IMREAD_UNCHANGED)
            finally:
                del dados  # solta o mapeamento antes de fechá-lo
    except MemoryError as e:
        raise MemoriaInsuficiente(detalhe="memória esgotada ao decodificar o PNG para verificação") from e
    except cv2.error as e:
        if getattr(e, "code", None) == _CV_SEM_MEMORIA:
            raise MemoriaInsuficiente(detalhe=f"OpenCV sem memória ao decodificar o PNG: {e}") from e
        raise FalhaVerificacao(detalhe=f"libpng recusou o arquivo: {type(e).__name__}: {e}") from e
    except (OSError, ValueError) as e:  # arquivo sumido, vazio (não mapeável) ou ilegível
        raise FalhaVerificacao(detalhe=f"PNG ilegível para verificação: {type(e).__name__}: {e}") from e
    if imagem is None:
        raise FalhaVerificacao(detalhe="libpng recusou o arquivo (imdecode devolveu None)")
    if imagem.dtype != np.uint16 or imagem.ndim != 3 or imagem.shape[2] != 3:
        raise FalhaVerificacao(detalhe=f"libpng entregou {imagem.dtype} {imagem.shape}, esperado uint16 RGB")
    return imagem[..., ::-1]  # BGR -> RGB, sem cópia


def verificar_png(
    caminho: str | Path,
    largura: int,
    altura: int,
    sha256_esperado: str,
    icc_esperado: bytes,
    exif_esperado: bytes | None,
) -> ResultadoVerificacao:
    """Confere o arquivo gravado; lança ``FalhaVerificacao`` na primeira divergência."""
    itens: list[ItemVerificacao] = []
    chunks = ler_chunks(caminho)  # assinatura, CRCs, IEND final, nada depois dele
    tipos = [t for t, _ in chunks]
    if tipos[0] != b"IHDR":
        raise FalhaVerificacao(detalhe="o primeiro chunk não é IHDR")
    primeiro_idat = tipos.index(b"IDAT") if b"IDAT" in tipos else -1
    if primeiro_idat < 0:
        raise FalhaVerificacao(detalhe="nenhum IDAT")
    ultimo_idat = len(tipos) - 1 - tipos[::-1].index(b"IDAT")
    if any(t != b"IDAT" for t in tipos[primeiro_idat : ultimo_idat + 1]):
        raise FalhaVerificacao(detalhe="IDAT não consecutivos")
    itens.append(ItemVerificacao("Estrutura PNG", True,
                                 f"assinatura válida; {len(chunks)} chunks com CRC-32 conferido; IEND no fim"))

    l, a, profundidade, cor, compressao, filtro, entrelacamento = struct.unpack(">IIBBBBB", chunks[0][1])
    if (profundidade, cor, compressao, filtro, entrelacamento) != (16, 2, 0, 0, 0):
        raise FalhaVerificacao(detalhe=f"IHDR profundidade={profundidade} cor={cor} (esperado 16 bits RGB)")
    itens.append(ItemVerificacao("16 bits por canal, 3 canais", True,
                                 "IHDR: profundidade 16, tipo de cor 2 (RGB), sem entrelaçamento"))
    if (l, a) != (largura, altura):
        raise FalhaVerificacao(detalhe=f"IHDR {l}x{a}, esperado {largura}x{altura}")
    itens.append(ItemVerificacao("Resolução", True, f"{l}x{a} = área útil revelada"))

    antes_dos_dados = dict(chunks[:primeiro_idat])
    if tipos.count(b"iCCP") != 1 or b"iCCP" not in antes_dos_dados:
        raise FalhaVerificacao(detalhe="iCCP ausente, repetido ou depois dos dados")
    nome_icc, icc = extrair_iccp(antes_dos_dados[b"iCCP"])
    if icc != icc_esperado:
        raise FalhaVerificacao(detalhe="perfil ICC gravado difere do perfil da conversão")
    itens.append(ItemVerificacao("Perfil ICC", True, f"iCCP '{nome_icc}' antes dos dados, idêntico byte a byte "
                                 f"(SHA-256 {hashlib.sha256(icc).hexdigest()[:16]}…)"))
    if exif_esperado is None:
        if b"eXIf" in tipos:
            raise FalhaVerificacao(detalhe="eXIf presente, mas a conversão foi sem metadados")
        itens.append(ItemVerificacao("Bloco EXIF", None, "não gravado (opção do usuário)"))
    elif tipos.count(b"eXIf") != 1 or antes_dos_dados.get(b"eXIf") != exif_esperado:
        raise FalhaVerificacao(detalhe="bloco EXIF ausente, repetido, fora de ordem ou diferente")
    else:
        itens.append(ItemVerificacao("Bloco EXIF", True,
                                     f"eXIf antes dos dados, idêntico ao bloco gerado ({len(exif_esperado)} bytes)"))

    imagem = decodificar_libpng(caminho)
    if imagem.shape[:2] != (altura, largura):
        raise FalhaVerificacao(detalhe=f"libpng entregou {imagem.shape[1]}x{imagem.shape[0]}")
    itens.append(ItemVerificacao("Decodificação independente", True,
                                 f"{versao_libpng()}: {largura}x{altura} RGB uint16"))
    obtido = sha256_pixels(imagem)
    del imagem
    if obtido != sha256_esperado:
        raise FalhaVerificacao(detalhe=f"pixels decodificados diferem da revelação (SHA-256 {obtido[:16]}…)")
    itens.append(ItemVerificacao("Pixels idênticos à revelação", True,
                                 f"SHA-256 dos pixels decodificados = SHA-256 da revelação ({obtido[:16]}…)"))
    itens.append(ItemVerificacao("PSNR / SSIM", None,
                                 "não se aplicam: pixels idênticos bit a bit (PSNR = ∞ e SSIM = 1 por definição)"))

    agrupados: list[str] = []
    for t in tipos:
        nome = t.decode("latin-1")
        if not (agrupados and agrupados[-1] == nome == "IDAT"):
            agrupados.append(nome)
    return ResultadoVerificacao(largura, altura, tuple(agrupados), tipos.count(b"IDAT"),
                                True, None if exif_esperado is None else True, obtido, tuple(itens))


_COLORSPACE = {EspacoCor.SRGB: 1, EspacoCor.ADOBE_RGB: 65535, EspacoCor.PROPHOTO: 65535}
# Tudo o que a leitura de volta normalmente pede; com "remover dados pessoais", qualquer outra
# chave devolvida pelo ExifTool é um campo pessoal (os pedidos extras só trazem esses campos).
_CHAVES_ESPERADAS = frozenset({
    "PNG:ImageWidth", "PNG:ImageHeight", "PNG:BitDepth", "PNG:ColorType", "PNG:Software",
    "IFD0:Make", "IFD0:Model", "IFD0:Orientation", "ExifIFD:DateTimeOriginal",
    "ExifIFD:ExifImageWidth", "ExifIFD:ExifImageHeight", "ExifIFD:ColorSpace", "ICC_Profile:ProfileDescription",
})


def _data_exif_valida(valor: object) -> bool:
    """``AAAA:MM:DD HH:MM:SS`` existente no calendário.

    Etapa 9 (fuzzing + medição): com a data do CR2 danificada ou desconhecida, o ExifTool não a
    copia como está — ``0000:00:00 00:00:00`` e a data em branco (câmera com o relógio nunca
    ajustado) somem do PNG; ``14:51?02`` vira ``14:51:02``; ``2008:05:2X`` vira ``2008:05:02``.
    Exigir igualdade nesses casos recusava TODA foto da câmera. Só a data válida é conferida; a
    inválida fica registrada na evidência, com o que o PNG recebeu.
    """
    try:
        datetime.strptime(str(valor), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return False
    return True


def conferir_metadados(
    caminho: str | Path,
    largura: int,
    altura: int,
    espaco: EspacoCor,
    metadados_cr2: MetadadosCamera | None,
    com_exif: bool,
    sem_dados_pessoais: bool = False,
) -> tuple[list[ItemVerificacao], dict[str, object]]:
    """Lê o PNG com um leitor externo (ExifTool) e confere o que ele enxerga."""
    conferir_pessoais = com_exif and sem_dados_pessoais
    try:
        lido = ler_metadados_png(caminho, conferir_dados_pessoais=conferir_pessoais)
    except FalhaMetadados as e:
        raise FalhaVerificacao(detalhe=f"ExifTool não conseguiu ler o PNG: {e.detalhe}") from e

    divergencias: list[str] = []
    nota_data = ""
    pessoais = sorted(k for k in lido if k not in _CHAVES_ESPERADAS) if conferir_pessoais else []
    if pessoais:
        divergencias.append(f"dados pessoais presentes apesar da opção: {', '.join(pessoais[:10])}")

    def conferir(chave: str, esperado: object) -> None:
        if lido.get(chave) != esperado:
            divergencias.append(f"{chave}: lido {lido.get(chave)!r}, esperado {esperado!r}")

    conferir("PNG:ImageWidth", largura)
    conferir("PNG:ImageHeight", altura)
    conferir("PNG:BitDepth", 16)
    conferir("PNG:ColorType", 2)
    conferir("ICC_Profile:ProfileDescription", descricao_perfil(espaco))
    if com_exif:
        conferir("IFD0:Orientation", 1)
        conferir("ExifIFD:ExifImageWidth", largura)
        conferir("ExifIFD:ExifImageHeight", altura)
        conferir("ExifIFD:ColorSpace", _COLORSPACE[espaco])
        if metadados_cr2 is not None:
            for chave, valor in (("IFD0:Make", metadados_cr2.fabricante), ("IFD0:Model", metadados_cr2.modelo)):
                if valor is not None:
                    conferir(chave, valor)
            data = metadados_cr2.data_hora_original
            if data is not None and _data_exif_valida(data):
                conferir("ExifIFD:DateTimeOriginal", data)
            elif data is not None:
                nota_data = (f"; data de captura do CR2 inválida ou desconhecida ({data!r}), não conferida; "
                             f"no PNG: {lido.get('ExifIFD:DateTimeOriginal')!r}")
    elif any(k.startswith(("IFD0:", "ExifIFD:")) for k in lido):
        divergencias.append("há tags EXIF num PNG gravado sem metadados")
    if divergencias:
        raise FalhaVerificacao(detalhe="metadados lidos de volta divergem: " + "; ".join(divergencias))

    evidencia = (f"ExifTool lê {lido.get('PNG:ImageWidth')}x{lido.get('PNG:ImageHeight')}, 16 bits RGB, "
                 f"perfil '{lido.get('ICC_Profile:ProfileDescription')}'")
    if com_exif:
        evidencia += (f"; {lido.get('IFD0:Model')}, {lido.get('ExifIFD:DateTimeOriginal')}, Orientation 1, "
                      f"ColorSpace {lido.get('ExifIFD:ColorSpace')}{nota_data}")
    itens = [ItemVerificacao("Metadados lidos de volta", True, evidencia)]
    if conferir_pessoais:
        itens.append(ItemVerificacao(
            "Dados pessoais removidos", True,
            "ExifTool não encontra no PNG autor, direitos autorais, dono, números de série, ID único, "
            "GPS nem notas do fabricante (MakerNotes)"))
    return itens, lido
