"""Modos de conversão, opções de revelação (afetam os pixels) e de gravação (não afetam)."""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

from ..core.color import EspacoCor
from ..core.demosaic import ALGORITMOS, PADRAO
from ..core.gravacao import PoliticaDuplicados
from ..core.png_writer import FILTRO_PADRAO, NIVEL_PADRAO, Filtro


class Modo(str, Enum):
    FIDELIDADE = "fidelidade_maxima"
    COMPATIBILIDADE = "compatibilidade"
    PERSONALIZADO = "personalizado"


class Balanco(str, Enum):
    CAMERA = "camera"            # registrado pela câmera no momento da foto (padrão)
    LUZ_DO_DIA = "luz_do_dia"    # multiplicadores de luz do dia derivados da matriz da câmera
    AUTOMATICO = "automatico"    # calculado pela LibRaw a partir da imagem (só no Personalizado)


class AltasLuzes(str, Enum):
    # Áreas estouradas ficam brancas e neutras; canais com multiplicador de balanço > 1
    # podem atingir o máximo um pouco antes do sensor (medido: <= 0,23% dos pontos, s26).
    RECORTAR = "recortar"
    # Nenhum canal ultrapassa o máximo: preserva todo o sinal do sensor, mas a imagem fica
    # ~1 EV mais escura e áreas estouradas podem ficar rosadas (para edição posterior).
    PRESERVAR_SINAL = "preservar_sinal"


class Area(str, Enum):
    CAMERA = "recorte_da_camera"          # mesmo enquadramento do JPEG da câmera (padrão)
    SENSOR_COMPLETO = "area_visivel_total"  # inclui as colunas/linhas extras lidas pela LibRaw


@dataclass(frozen=True)
class OpcoesRevelacao:
    algoritmo: str = PADRAO
    balanco: Balanco = Balanco.CAMERA
    espaco: EspacoCor = EspacoCor.PROPHOTO
    altas_luzes: AltasLuzes = AltasLuzes.RECORTAR
    area: Area = Area.CAMERA
    # Permite revelar mesmo se a estimativa de memória exceder a RAM livre (Windows usará
    # o arquivo de paginação: funciona, porém bem mais lento).
    ignorar_limite_memoria: bool = False

    def __post_init__(self) -> None:
        if self.algoritmo not in ALGORITMOS:
            raise ValueError(f"algoritmo desconhecido: {self.algoritmo}")


def opcoes_do_modo(modo: Modo, personalizadas: OpcoesRevelacao | None = None) -> OpcoesRevelacao:
    if modo is Modo.FIDELIDADE:
        return OpcoesRevelacao()
    if modo is Modo.COMPATIBILIDADE:
        return replace(OpcoesRevelacao(), espaco=EspacoCor.SRGB)
    return personalizadas or OpcoesRevelacao()


@dataclass(frozen=True)
class OpcoesGravacao:
    """Opções do arquivo PNG. NENHUMA delas altera os pixels gravados."""

    pasta_destino: str | None = None   # None = a mesma pasta do CR2
    # Compressão sem perdas 0–9: muda só o tamanho do arquivo e o tempo de gravação.
    compressao: int = NIVEL_PADRAO
    filtro: Filtro = FILTRO_PADRAO
    metadados: bool = True              # copiar o EXIF da câmera para o PNG (eXIf)
    # Nunca sobrescreve sem autorização: SUBSTITUIR só por escolha explícita do usuário.
    duplicados: PoliticaDuplicados = PoliticaDuplicados.RENOMEAR
    # Com metadados: tira autor, direitos autorais, dono, números de série, GPS e as notas do
    # fabricante (D-09). Só no Modo Personalizado; sem efeito quando ``metadados`` é False.
    remover_dados_pessoais: bool = False

    def __post_init__(self) -> None:
        if not 0 <= self.compressao <= 9:
            raise ValueError(f"compressão PNG deve estar entre 0 e 9: {self.compressao}")
