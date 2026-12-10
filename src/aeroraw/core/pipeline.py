"""Pipeline de revelação: CR2 -> array RGB uint16 (H x W x 3) pronto para o PNG.

Etapas, todas em 16 bits (nenhum passo em 8 bits, nenhum JPEG):

1. Abertura (verificação estrutural + descompactação) e estimativa de memória pelo tipo de
   arquivo, ANTES da revelação (não troca o algoritmo escolhido por conta própria).
2. LibRaw: subtração do preto, normalização pelo nível de branco (core/white_level.py),
   balanço de branco, demosaicing e matriz câmera -> espaço de saída, em saída LINEAR,
   SEM rotação e SEM nenhum ajuste estético (brilho automático, nitidez, redução de ruído,
   realce de cor: todos desligados explicitamente).
3. A memória da LibRaw é liberada logo após a revelação.
4. Recorte da área útil (visão do array).
5. Curva de transferência do perfil ICC aplicada sobre o próprio array e estatísticas, numa só
   passada em faixas, em paralelo (D-36), ANTES de girar: as faixas da imagem sem rotação são
   contíguas na memória, e as contagens não dependem da orientação.
6. Orientação (visão do array).

O recorte e as dimensões finais são conhecidos antes da revelação (``planejar``): assim o bloco
EXIF pode ser gerado ao mesmo tempo que a revelação (``jobs/tasks.py``).
O resultado pode ser uma visão não contígua; o codificador PNG (Etapa 4) trabalha por faixas.
Este módulo deve rodar dentro do processo de trabalho isolado.
"""
from __future__ import annotations

import os
import time
from contextlib import closing
from dataclasses import dataclass, field

import numpy as np
import psutil
import rawpy

from ..config.modes import AltasLuzes, Area, Balanco, OpcoesRevelacao
from . import paralelo
from .color import EspacoCor, lut_codificacao
from .demosaic import ALGORITMOS, estimar_memoria_revelacao
from .errors import FalhaDecodificacao, FalhaInesperada, FalhaMetadados, MemoriaInsuficiente
from .geometry import OrigemRecorte, Recorte, area_visivel, dimensoes_apos_orientacao, orientar, recorte_oficial
from .metadata import MetadadosCamera, ler_metadados
from .raw_decoder import Dimensoes, TipoRaw, abrir_raw, ler_dimensoes
from .white_level import NivelBranco, nivel_branco_bayer, nivel_branco_reduzido

# Curva + estatísticas: ~2 MB de pixels por faixa. O NumPy converte os índices da LUT e da contagem
# para inteiros de 64 bits (4x o tamanho da faixa): ~12 MB temporários por linha de execução.
_BYTES_POR_FAIXA = 2 << 20


def _linhas_por_faixa(largura: int) -> int:
    return max(1, _BYTES_POR_FAIXA // (largura * 6))


@dataclass(frozen=True)
class Estatisticas:
    """Contagens na imagem final (já recortada), para o relatório técnico."""

    pixels: int
    fracao_canal_no_maximo: float  # pixels com algum canal = 65535 (inclui áreas estouradas)
    fracao_canal_em_zero: float    # pixels com algum canal = 0 (sombras no preto ou fora do gamut)
    niveis_distintos_por_canal: tuple[int, int, int]  # prova de profundidade > 8 bits


@dataclass(frozen=True)
class InfoRevelacao:
    """Tudo o que foi aplicado na revelação (sem a imagem), para o relatório."""

    tipo: TipoRaw
    algoritmo: str | None          # None em sRAW/mRAW (já demosaicado pela câmera)
    balanco: Balanco
    multiplicadores_balanco: tuple[float, ...] | None
    espaco: EspacoCor
    altas_luzes: AltasLuzes
    niveis_preto: tuple[int, ...]
    nivel_branco: NivelBranco
    recorte: Recorte
    rotacao_libraw: int
    largura: int
    altura: int
    estatisticas: Estatisticas
    tempo_s: float
    memoria_estimada: int
    avisos: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Revelacao:
    imagem: np.ndarray  # uint16, (altura, largura, 3), possivelmente não contígua
    info: InfoRevelacao


@dataclass(frozen=True)
class Plano:
    """O que se sabe ANTES de revelar: recorte e dimensões finais (já com a orientação)."""

    dimensoes: Dimensoes
    recorte: Recorte
    largura: int
    altura: int
    avisos: tuple[str, ...] = ()


def planejar(caminho: str | os.PathLike[str], opcoes: OpcoesRevelacao | None = None,
             metadados: MetadadosCamera | None = None) -> Plano:
    """Lê só o cabeçalho (rápido) e decide o recorte; ``revelar`` segue este mesmo plano."""
    opcoes = opcoes or OpcoesRevelacao()
    avisos: list[str] = []
    dims = ler_dimensoes(caminho)
    if opcoes.area is Area.CAMERA:
        if metadados is None:
            try:
                metadados = ler_metadados(caminho)
            except FalhaMetadados as e:
                avisos.append(f"Metadados indisponíveis ({e.detalhe}).")
        recorte, avisos_recorte = recorte_oficial(dims, metadados.bordas_sensor if metadados else None)
        avisos.extend(avisos_recorte)
    else:
        recorte = area_visivel(dims)
    largura, altura = dimensoes_apos_orientacao(recorte.largura, recorte.altura, dims.rotacao_libraw)
    return Plano(dims, recorte, largura, altura, tuple(avisos))


# Parâmetros que NUNCA mudam: garantem a ausência de ajustes automáticos ou estéticos.
_PARAMETROS_FIXOS = dict(
    output_bps=16,                  # o padrão do rawpy é 8!
    gamma=(1.0, 1.0),               # saída linear; curva do ICC aplicada depois
    no_auto_bright=True,            # sem brilho automático
    adjust_maximum_thr=0.0,         # sem branco "pelo pixel mais claro" (exposição automática)
    bright=1.0,
    exp_shift=None,
    user_flip=0,                    # rotação feita depois, por visão (s30)
    half_size=False,
    four_color_rgb=False,
    dcb_enhance=False,              # realce de cor do DCB desligado
    dcb_iterations=0,
    fbdd_noise_reduction=rawpy.FBDDNoiseReductionMode.Off,
    noise_thr=None,                 # sem redução de ruído por wavelet
    median_filter_passes=0,         # sem filtro de mediana
    chromatic_aberration=None,
    auto_bright_thr=None,
)


def verificar_memoria(estimativa: int, ignorar: bool, em_uso: int = 0, sugerir_ahd: bool = False) -> None:
    """``estimativa``: pico total do processo; ``em_uso``: memória que o processo já ocupa."""
    livre = psutil.virtual_memory().available
    if estimativa - em_uso > livre and not ignorar:
        dica = " ou escolha o algoritmo AHD" if sugerir_ahd else ""
        raise MemoriaInsuficiente(
            f"Memória livre insuficiente: a revelação precisa de cerca de {estimativa / 2**30:.1f} GB "
            f"e há {livre / 2**30:.1f} GB livres. Feche outros programas{dica}.",
            f"estimativa={estimativa} em_uso={em_uso} livre={livre}",
        )


def _medir_faixa(faixa: np.ndarray) -> tuple[int, int, np.ndarray]:
    """(pixels com algum canal no máximo, com algum canal em zero, níveis presentes por canal)."""
    presentes = np.empty((3, 65536), dtype=bool)
    for c in range(3):
        # bincount libera o GIL e conta em uma passada (a atribuição indexada, não)
        np.greater(np.bincount(faixa[..., c].ravel(), minlength=65536), 0, out=presentes[c])
    return int((faixa == 65535).any(axis=2).sum()), int((faixa == 0).any(axis=2).sum()), presentes


def _somar(partes, pixels: int) -> Estatisticas:
    no_max = em_zero = 0
    presentes = np.zeros((3, 65536), dtype=bool)
    for a, b, p in partes:
        no_max += a
        em_zero += b
        presentes |= p
    return Estatisticas(
        pixels=pixels,
        fracao_canal_no_maximo=no_max / pixels,
        fracao_canal_em_zero=em_zero / pixels,
        niveis_distintos_por_canal=tuple(int(presentes[c].sum()) for c in range(3)),
    )


def _estatisticas(imagem: np.ndarray, linhas_por_faixa: int | None = None) -> Estatisticas:
    """Estatísticas de uma imagem já codificada (sequencial; usado em testes e ferramentas)."""
    passo = linhas_por_faixa or _linhas_por_faixa(imagem.shape[1])
    partes = (_medir_faixa(imagem[y : y + passo]) for y in range(0, imagem.shape[0], passo))
    return _somar(partes, imagem.shape[0] * imagem.shape[1])


def codificar_e_medir(imagem: np.ndarray, lut: np.ndarray, nucleos: int | None = None,
                      linhas_por_faixa: int | None = None) -> Estatisticas:
    """Aplica a LUT sobre a própria imagem e mede as estatísticas, faixa a faixa, em paralelo.

    Cada faixa é lida uma vez da memória principal para as duas coisas. O resultado não depende
    do número de linhas de execução nem do tamanho das faixas (teste).
    """
    if imagem.dtype != np.uint16 or lut.dtype != np.uint16 or lut.shape != (65536,):
        raise FalhaInesperada(detalhe="codificar_e_medir exige imagem e LUT uint16 (65536 posições)")

    passo = linhas_por_faixa or _linhas_por_faixa(imagem.shape[1])

    def faixa(y: int) -> tuple[int, int, np.ndarray]:
        f = imagem[y : y + passo]
        # mode="clip" evita uma cópia intermediária; índices uint16 nunca saem de 0..65535
        np.take(lut, f, out=f, mode="clip")
        return _medir_faixa(f)

    with closing(paralelo.em_ordem(faixa, range(0, imagem.shape[0], passo), nucleos)) as partes:
        return _somar(partes, imagem.shape[0] * imagem.shape[1])


def tipo_do_raw(raw: rawpy.RawPy) -> TipoRaw:
    return TipoRaw.BAYER if raw.raw_type == rawpy.RawType.Flat else TipoRaw.REDUZIDO


def niveis_do_raw(raw: rawpy.RawPy, tipo: TipoRaw) -> tuple[tuple[int, ...], NivelBranco]:
    """Níveis de preto (por canal) e nível de branco (D-16) de um arquivo já descompactado."""
    pretos = tuple(int(v) for v in raw.black_level_per_channel)
    if tipo is TipoRaw.BAYER:
        branco = nivel_branco_bayer(raw.raw_image_visible, raw.raw_pattern, int(raw.white_level), max(pretos))
    else:
        branco = nivel_branco_reduzido(raw.raw_image_visible, int(raw.white_level))
    return pretos, branco


def revelar(caminho: str | os.PathLike[str], opcoes: OpcoesRevelacao | None = None,
            metadados: MetadadosCamera | None = None, plano: Plano | None = None,
            nucleos: int | None = None) -> Revelacao:
    """``plano``: o de ``planejar`` com as mesmas opções (evita ler o cabeçalho duas vezes).
    ``nucleos``: linhas de execução da curva e das estatísticas (None = padrão da máquina)."""
    opcoes = opcoes or OpcoesRevelacao()
    inicio = time.perf_counter()
    plano = plano or planejar(caminho, opcoes, metadados)
    dims, recorte = plano.dimensoes, plano.recorte
    avisos: list[str] = list(plano.avisos)
    pixels_sensor = dims.largura_sensor * dims.altura_sensor

    with abrir_raw(caminho) as raw:
        tipo = tipo_do_raw(raw)
        # O tipo só é conhecido após descompactar; o pico vem depois (histogramas + revelação).
        estimativa = estimar_memoria_revelacao(opcoes.algoritmo, pixels_sensor, tipo)
        verificar_memoria(
            estimativa, opcoes.ignorar_limite_memoria, em_uso=psutil.Process().memory_info().rss,
            sugerir_ahd=tipo is TipoRaw.BAYER
            and ALGORITMOS[opcoes.algoritmo].bytes_por_pixel > ALGORITMOS["AHD"].bytes_por_pixel,
        )
        pretos, branco = niveis_do_raw(raw, tipo)

        parametros = dict(_PARAMETROS_FIXOS)
        parametros.update(
            demosaic_algorithm=ALGORITMOS[opcoes.algoritmo].libraw,
            output_color=opcoes.espaco.libraw,
            user_sat=branco.para_libraw(min(pretos)),
            highlight_mode=rawpy.HighlightMode.Clip if opcoes.altas_luzes is AltasLuzes.RECORTAR
            else rawpy.HighlightMode.Ignore,
        )
        multiplicadores: tuple[float, ...] | None = None
        camera_wb = tuple(float(v) for v in raw.camera_whitebalance)
        if opcoes.balanco is Balanco.CAMERA and camera_wb[0] > 0 and camera_wb[1] > 0 and camera_wb[2] > 0:
            parametros.update(use_camera_wb=True, use_auto_wb=False)
            multiplicadores = camera_wb
        elif opcoes.balanco is Balanco.AUTOMATICO:
            parametros.update(use_camera_wb=False, use_auto_wb=True)
        else:
            if opcoes.balanco is Balanco.CAMERA:
                avisos.append("A câmera não registrou o balanço de branco; usado o de luz do dia.")
            parametros.update(use_camera_wb=False, use_auto_wb=False)
            multiplicadores = tuple(float(v) for v in raw.daylight_whitebalance)
        flip = int(raw.sizes.flip)
        imagem = raw.postprocess(**parametros)  # cópia própria; a LibRaw é liberada ao sair do with

    if imagem.dtype != np.uint16 or imagem.ndim != 3 or imagem.shape[2] != 3:
        raise FalhaDecodificacao(detalhe=f"saída inesperada da LibRaw: {imagem.dtype} {imagem.shape}")
    if imagem.shape[:2] != (dims.altura_visivel, dims.largura_visivel):
        avisos.append(f"A LibRaw entregou {imagem.shape[1]}x{imagem.shape[0]} em vez de "
                      f"{dims.largura_visivel}x{dims.altura_visivel}; usada a área entregue.")
        recorte = Recorte(0, 0, imagem.shape[1], imagem.shape[0], OrigemRecorte.AREA_VISIVEL)

    util = recorte.aplicar(imagem)
    # curva + estatísticas antes de girar: mesmas contagens, faixas contíguas (retrato 3x mais rápido)
    estatisticas = codificar_e_medir(util, lut_codificacao(opcoes.espaco), nucleos)
    final = orientar(util, flip)
    largura, altura = dimensoes_apos_orientacao(recorte.largura, recorte.altura, flip)

    info = InfoRevelacao(
        tipo=tipo,
        algoritmo=opcoes.algoritmo if tipo is TipoRaw.BAYER else None,
        balanco=opcoes.balanco,
        multiplicadores_balanco=multiplicadores,
        espaco=opcoes.espaco,
        altas_luzes=opcoes.altas_luzes,
        niveis_preto=pretos,
        nivel_branco=branco,
        recorte=recorte,
        rotacao_libraw=flip,
        largura=largura,
        altura=altura,
        estatisticas=estatisticas,
        tempo_s=time.perf_counter() - inicio,
        memoria_estimada=estimativa,
        avisos=tuple(avisos),
    )
    return Revelacao(final, info)
