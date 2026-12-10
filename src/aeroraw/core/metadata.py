"""Metadados com o ExifTool: leitura do CR2 e geração do bloco EXIF do PNG (D-09).

Os argumentos vão pela entrada padrão em UTF-8 (``-@ -``): é a forma confiável de
usar caminhos com acentos e outros alfabetos no Windows. ``-config ""`` impede que
um arquivo de configuração do usuário (código Perl) seja carregado.

Desempenho (Etapa 8): cada partida do ExifTool custa ~0,2 s. O bloco EXIF sai pela saída padrão
(nenhum arquivo temporário: o processo de trabalho pode ser encerrado a qualquer momento sem
deixar restos), e a lista de fotos lê os metadados de várias fotos numa só chamada.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..config.paths import caminho_exiftool
from .color import EspacoCor
from .errors import FalhaMetadados

# Somente o necessário: número de série e nome do autor não são coletados aqui
_TAGS = (
    "-Make", "-Model", "-LensModel", "-IFD0:Orientation", "-DateTimeOriginal",
    "-OffsetTimeOriginal", "-CanonImageWidth", "-CanonImageHeight", "-SRAWQuality",
    "-GPSLatitude", "-SensorLeftBorder", "-SensorTopBorder", "-SensorRightBorder",
    "-SensorBottomBorder", "-ExifImageWidth", "-ExifImageHeight",
    "-ISO", "-ExposureTime", "-FNumber", "-FocalLength",
)


@dataclass(frozen=True)
class MetadadosCamera:
    fabricante: str | None
    modelo: str | None
    lente: str | None
    orientacao_exif: int | None
    data_hora_original: str | None
    fuso: str | None
    largura_imagem_canon: int | None   # dimensão cheia declarada pela câmera
    altura_imagem_canon: int | None
    qualidade_sraw: int | None         # 0/None = RAW; 1 = sRAW1 (mRAW); 2 = sRAW2
    tem_gps: bool
    # SensorInfo da Canon: (esquerda, topo, direita, baixo), INCLUSIVOS, em coordenadas do
    # sensor bruto. Fonte oficial do recorte da câmera (D-19).
    bordas_sensor: tuple[int, int, int, int] | None = None
    largura_exif: int | None = None    # tamanho do JPEG gerado pela câmera (conferência)
    altura_exif: int | None = None
    # Dados de captura, para o relatório técnico
    iso: float | None = None
    tempo_exposicao: float | None = None   # segundos
    abertura: float | None = None          # número f
    distancia_focal: float | None = None   # mm


def _ambiente_exiftool() -> dict[str, str]:
    """Ambiente do ExifTool sem as variáveis que mudam o comportamento do Perl embutido.

    Medido na Etapa 9: com ``PERL5OPT=-Mmodulo`` no ambiente do usuário (resto de outra instalação
    de Perl), TODA chamada falhava; com ``PERL5LIB``/``PERLLIB`` apontando para outra pasta, o Perl
    do ExifTool carregava e EXECUTAVA um módulo de lá. O ExifTool não precisa de nenhuma ``PERL*``.
    """
    return {nome: valor for nome, valor in os.environ.items() if not nome.upper().startswith("PERL")}


def executar_exiftool(argumentos: list[str], tempo_limite: float = 60.0, executavel: Path | None = None,
                      aceitar_falha_parcial: bool = False) -> bytes:
    """Roda o ExifTool e devolve a saída padrão em bytes.

    ``aceitar_falha_parcial``: com vários arquivos, o ExifTool sai com código 1 se algum não pôde
    ser lido, mas entrega os demais; nesse caso a saída é devolvida (quem chamou confere cada um).

    Ao esgotar o tempo, o ``exiftool.exe`` encerrado leva junto o ``perl.exe`` filho (medido na
    Etapa 9: nenhum processo restante; há teste). A pasta de trabalho é a do próprio ExifTool, para
    que nada seja procurado na pasta do usuário.
    """
    executavel = executavel or caminho_exiftool()
    if not executavel.is_file():
        raise FalhaMetadados("ExifTool não encontrado na instalação.", str(executavel))
    if any("\n" in a or "\r" in a for a in argumentos):
        raise FalhaMetadados(detalhe="argumento com quebra de linha")
    entrada = "\n".join(["-charset", "filename=utf8", *argumentos]) + "\n"
    try:
        resultado = subprocess.run(
            [str(executavel), "-config", "", "-@", "-"],
            input=entrada.encode("utf-8"),
            capture_output=True,
            timeout=tempo_limite,
            env=_ambiente_exiftool(),
            cwd=executavel.parent,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as e:
        raise FalhaMetadados(detalhe=f"ExifTool excedeu {tempo_limite} s") from e
    except OSError as e:
        raise FalhaMetadados(detalhe=f"{type(e).__name__}: {e}") from e
    if resultado.returncode != 0 and not (aceitar_falha_parcial and resultado.returncode == 1 and resultado.stdout):
        raise FalhaMetadados(detalhe=resultado.stderr.decode("utf-8", "replace").strip())
    return resultado.stdout


def _chave(caminho: str) -> str:
    return os.path.normcase(os.path.abspath(caminho))


def ler_metadados(caminho: str | os.PathLike[str], tempo_limite: float = 60.0) -> MetadadosCamera:
    # Caminho absoluto: nunca começa com "-" ou "#", que o ExifTool interpretaria
    absoluto = os.path.abspath(os.fspath(caminho))
    saida = executar_exiftool(["-j", "-n", *_TAGS, absoluto], tempo_limite)
    try:
        d = json.loads(saida.decode("utf-8", "replace"))[0]
    except (ValueError, IndexError, KeyError) as e:
        raise FalhaMetadados(detalhe="saída do ExifTool não é um JSON válido") from e
    return _de_json(d)


def ler_metadados_varios(caminhos: list[str], tempo_limite: float = 60.0) -> dict[str, MetadadosCamera | FalhaMetadados]:
    """Metadados de várias fotos numa só partida do ExifTool (lista de fotos).

    Devolve, para cada caminho pedido (chave = ``os.path.normcase(os.path.abspath(caminho))``),
    os metadados ou a falha daquele arquivo. Uma falha da chamada inteira vale para todos.
    """
    absolutos = [os.path.abspath(os.fspath(c)) for c in caminhos]
    try:
        saida = executar_exiftool(["-j", "-n", *_TAGS, *absolutos], tempo_limite, aceitar_falha_parcial=True)
        lidos = json.loads(saida.decode("utf-8", "replace")) if saida.strip() else []
        if not isinstance(lidos, list):
            raise ValueError("JSON não é uma lista")
    except FalhaMetadados as e:
        return {_chave(c): e for c in absolutos}
    except ValueError as e:
        falha = FalhaMetadados(detalhe=f"saída do ExifTool não é um JSON válido: {e}")
        return {_chave(c): falha for c in absolutos}
    por_arquivo = {_chave(d["SourceFile"]): d for d in lidos if isinstance(d, dict) and "SourceFile" in d}
    return {_chave(c): _de_json(por_arquivo[_chave(c)]) if _chave(c) in por_arquivo
            else FalhaMetadados(detalhe=f"ExifTool não leu o arquivo: {c}") for c in absolutos}


def _de_json(d: dict) -> MetadadosCamera:
    def texto(chave: str) -> str | None:
        v = d.get(chave)
        return None if v in (None, "") else str(v).strip()

    def inteiro(chave: str) -> int | None:
        v = d.get(chave)
        return v if isinstance(v, int) else None

    def numero(chave: str) -> float | None:
        v = d.get(chave)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    return MetadadosCamera(
        fabricante=texto("Make"),
        modelo=texto("Model"),
        lente=texto("LensModel"),
        orientacao_exif=inteiro("Orientation"),
        data_hora_original=texto("DateTimeOriginal"),
        fuso=texto("OffsetTimeOriginal"),
        largura_imagem_canon=inteiro("CanonImageWidth"),
        altura_imagem_canon=inteiro("CanonImageHeight"),
        qualidade_sraw=inteiro("SRAWQuality"),
        tem_gps="GPSLatitude" in d,
        bordas_sensor=_bordas(d),
        largura_exif=inteiro("ExifImageWidth"),
        altura_exif=inteiro("ExifImageHeight"),
        iso=numero("ISO"),
        tempo_exposicao=numero("ExposureTime"),
        abertura=numero("FNumber"),
        distancia_focal=numero("FocalLength"),
    )


@lru_cache(maxsize=1)
def versao_exiftool() -> str:
    return executar_exiftool(["-ver"]).decode("ascii", "replace").strip()


# Tags conferidas no PNG gravado (leitura de volta, core/validator.conferir_metadados)
_TAGS_PNG = (
    "-PNG:ImageWidth", "-PNG:ImageHeight", "-PNG:BitDepth", "-PNG:ColorType",
    "-IFD0:Make", "-IFD0:Model", "-IFD0:Orientation", "-ExifIFD:DateTimeOriginal",
    "-ExifIFD:ExifImageWidth", "-ExifIFD:ExifImageHeight", "-ExifIFD:ColorSpace",
    "-ICC_Profile:ProfileDescription", "-PNG:Software",
)


# Dados pessoais (D-09; o usuário decidiu na Etapa 8 que a opção existe no Modo Personalizado).
# Os campos do EXIF padrão saem pelo nome. As notas do fabricante (MakerNotes) saem INTEIRAS: a
# Canon grava nelas o dono e números de série internos dentro de blocos binários, que o ExifTool
# não consegue apagar um a um (medido: "InternalSerialNumber2" do 5D Mark III continuava nos
# bytes). Marca, modelo, lente (quando a câmera a grava no EXIF), data e exposição ficam.
_EXCLUIR_DADOS_PESSOAIS = (
    "--MakerNotes", "--GPS:all",
    "--IFD0:Artist", "--IFD0:Copyright", "--IFD0:XPAuthor",
    "--ExifIFD:OwnerName", "--ExifIFD:SerialNumber", "--ExifIFD:LensSerialNumber", "--ExifIFD:ImageUniqueID",
)
# Lidos de volta no PNG quando os dados pessoais foram removidos: nenhum pode aparecer.
TAGS_PESSOAIS_PNG = (
    "-IFD0:Artist", "-IFD0:Copyright", "-IFD0:XPAuthor", "-ExifIFD:OwnerName", "-ExifIFD:SerialNumber",
    "-ExifIFD:LensSerialNumber", "-ExifIFD:ImageUniqueID", "-GPS:all", "-MakerNotes:all",
)


def ler_metadados_png(caminho: str | os.PathLike[str], tempo_limite: float = 60.0,
                      conferir_dados_pessoais: bool = False) -> dict[str, object]:
    """Lê de volta, com o ExifTool, o que um leitor externo enxerga no PNG (chaves "Grupo:Tag").

    ``conferir_dados_pessoais``: pede também os campos pessoais, que não devem existir.
    """
    absoluto = os.path.abspath(os.fspath(caminho))
    extras = TAGS_PESSOAIS_PNG if conferir_dados_pessoais else ()
    saida = executar_exiftool(["-j", "-n", "-G1", "-a", *_TAGS_PNG, *extras, absoluto], tempo_limite)
    try:
        d = json.loads(saida.decode("utf-8", "replace"))[0]
    except (ValueError, IndexError) as e:
        raise FalhaMetadados(detalhe="saída do ExifTool não é um JSON válido") from e
    d.pop("SourceFile", None)
    return d


def _bordas(d: dict) -> tuple[int, int, int, int] | None:
    chaves = ("SensorLeftBorder", "SensorTopBorder", "SensorRightBorder", "SensorBottomBorder")
    valores = [d.get(k) for k in chaves]
    if not all(isinstance(v, int) for v in valores):
        return None
    esquerda, topo, direita, baixo = valores
    if direita <= esquerda or baixo <= topo:
        return None
    return esquerda, topo, direita, baixo


# EXIF ColorSpace: 1 = sRGB; 65535 = "não calibrado" (qualquer outro espaço, descrito pelo ICC)
_COLORSPACE_EXIF = {EspacoCor.SRGB: 1, EspacoCor.ADOBE_RGB: 65535, EspacoCor.PROPHOTO: 65535}


def gerar_bloco_exif(
    caminho_cr2: str | os.PathLike[str], largura: int, altura: int, espaco: EspacoCor, tempo_limite: float = 60.0,
    remover_dados_pessoais: bool = False,
) -> bytes:
    """Bloco EXIF (TIFF) para o chunk eXIf do PNG, copiado do CR2.

    - todas as tags EXIF e as MakerNotes da Canon (dados de captura, lente etc.);
    - sem a miniatura (IFD1): o PNG não carrega a JPEG embutida;
    - ``Orientation`` = 1, porque os pixels já saem na orientação correta;
    - ``ExifImageWidth/Height`` = dimensões do PNG;
    - ``ColorSpace`` coerente com o perfil ICC incorporado (a câmera grava 1 = sRGB);
    - ``remover_dados_pessoais``: sem autor, direitos autorais, dono, números de série, GPS e
      MakerNotes (ver ``_EXCLUIR_DADOS_PESSOAIS``).
    O bloco sai pela saída padrão ("-o -.exif": o tipo vem da extensão), sem arquivo temporário;
    o resultado é idêntico byte a byte ao gravado em arquivo (conferido na Etapa 8).
    """
    origem = os.path.abspath(os.fspath(caminho_cr2))
    copiar = ["-exif:all", "--IFD1:all", *_EXCLUIR_DADOS_PESSOAIS] if remover_dados_pessoais \
        else ["-exif:all", "-makernotes", "--IFD1:all"]
    bloco = executar_exiftool([
        "-q", "-o", "-.exif", "-tagsFromFile", origem, *copiar,
        "-IFD0:Orientation#=1", f"-ExifIFD:ExifImageWidth#={largura}", f"-ExifIFD:ExifImageHeight#={altura}",
        f"-ExifIFD:ColorSpace#={_COLORSPACE_EXIF[espaco]}",
    ], tempo_limite)
    if bloco[:4] not in (b"II*\x00", b"MM\x00*"):
        raise FalhaMetadados(detalhe="bloco EXIF gerado sem cabeçalho TIFF")
    return bloco
