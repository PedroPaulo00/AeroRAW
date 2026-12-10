"""Tarefas executadas dentro do processo de trabalho (funções de módulo, serializáveis)."""
from __future__ import annotations

import logging
import os
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

import psutil

from .. import __version__
from ..config.modes import OpcoesGravacao, OpcoesRevelacao
from ..core import paralelo, progresso
from ..core.color import EspacoCor, perfil_icc
from ..core.errors import (
    ArquivoCorrompido,
    DestinoExistente,
    ErroAeroRAW,
    FalhaInesperada,
    FalhaMetadados,
    MemoriaInsuficiente,
)
from ..core.gravacao import (
    PoliticaDuplicados,
    caminho_destino,
    conferir_comprimento,
    gravar_atomicamente,
    preparar_pasta,
    verificar_espaco,
)
from ..core.hashing import sha256_arquivo, sha256_pixels
from ..core.metadata import MetadadosCamera, gerar_bloco_exif, ler_metadados
from ..core.pipeline import InfoRevelacao, planejar, revelar
from ..core.png_writer import chunk_exif, chunk_iccp, chunk_texto, codificar_png16, tamanho_maximo_png
from ..core.raw_decoder import Dimensoes, InfoSensor, ler_dimensoes, ler_info_sensor
from ..core.relatorio import montar_relatorio, relatorio_de_falha, salvar_relatorio, versoes_ambiente
from ..core.validator import ItemVerificacao, ResultadoVerificacao, conferir_metadados, verificar_png

log = logging.getLogger("aeroraw.tarefas")


@dataclass(frozen=True)
class ResultadoInspecao:
    caminho: str
    tamanho_bytes: int
    sha256: str | None            # None na lista de fotos (ler o arquivo inteiro duas vezes é caro)
    dimensoes: Dimensoes
    sensor: InfoSensor | None  # None na inspeção rápida (dados do sensor não verificados)
    metadados: MetadadosCamera | None
    avisos: tuple[str, ...]


@dataclass(frozen=True)
class ResultadoRevelacao:
    """Resumo de uma revelação, SEM a imagem.

    A imagem (100–300 MB) nunca atravessa o canal entre processos: a partir da Etapa 4 o
    PNG é gravado dentro do próprio processo de trabalho.
    """

    caminho: str
    sha256_original: str          # igual antes e depois (verificado)
    info: InfoRevelacao
    sha256_pixels: str            # ver core/hashing.sha256_pixels
    memoria_pico: int | None      # pico do conjunto de trabalho do processo, em bytes (Windows)


def _memoria_pico() -> int | None:
    valor = getattr(psutil.Process().memory_info(), "peak_wset", None)
    return int(valor) if valor is not None else None


def _garantir_inalterado(caminho: str, antes: str) -> None:
    if sha256_arquivo(caminho) != antes:
        raise ArquivoCorrompido(
            "O arquivo mudou durante a leitura (outro programa pode estar gravando nele).",
            "SHA-256 diferente antes e depois",
        )


def revelar_resumo(caminho: str, opcoes: OpcoesRevelacao | None = None) -> ResultadoRevelacao:
    """Revela o CR2 e devolve o resumo técnico (usado em testes, benchmark e relatório)."""
    antes = sha256_arquivo(caminho)
    revelacao = revelar(caminho, opcoes)
    pixels = sha256_pixels(revelacao.imagem)
    info = revelacao.info
    del revelacao  # libera a imagem antes de reler o original
    _garantir_inalterado(caminho, antes)
    return ResultadoRevelacao(os.path.abspath(caminho), antes, info, pixels, _memoria_pico())


def inspecionar_arquivo(
    caminho: str, verificar_dados: bool = True, tempo_limite_metadados: float = 60.0
) -> ResultadoInspecao:
    """Inspeciona um CR2 sem modificá-lo, comprovando isso com SHA-256 antes e depois.

    ``verificar_dados=False`` não descompacta o sensor: é mais rápida, mas não
    detecta corrupção nos dados da imagem.

    Falha nos metadados não impede a inspeção: vira um aviso.
    """
    antes = sha256_arquivo(caminho)
    sensor = ler_info_sensor(caminho) if verificar_dados else None
    dimensoes = sensor.dimensoes if sensor else ler_dimensoes(caminho)
    avisos: list[str] = []
    metadados = None
    try:
        metadados = ler_metadados(caminho, tempo_limite_metadados)
    except FalhaMetadados as e:
        avisos.append(f"{e.mensagem} {e.detalhe}".strip())
    _garantir_inalterado(caminho, antes)
    return ResultadoInspecao(
        caminho=os.path.abspath(caminho),
        tamanho_bytes=os.path.getsize(caminho),
        sha256=antes,
        dimensoes=dimensoes,
        sensor=sensor,
        metadados=metadados,
        avisos=tuple(avisos),
    )


@dataclass(frozen=True)
class SaidaConversao:
    """O que a interface recebe: o relatório sempre; o resultado só se o PNG foi publicado."""

    resultado: "ResultadoConversao | None"
    relatorio: dict
    caminho_relatorio: str | None       # None = não foi possível gravar o histórico local
    erro: dict[str, str] | None = None  # ErroAeroRAW.para_dict()


def _guardar(relatorio: dict) -> str | None:
    """Falha ao guardar o relatório não transforma uma conversão boa em falha."""
    try:
        return str(salvar_relatorio(relatorio))
    except (ErroAeroRAW, OSError, ValueError):
        log.exception("Não foi possível gravar o relatório")
        return None


def relatar_falha(
    caminho_cr2: str,
    erro: dict[str, str],
    opcoes_revelacao: OpcoesRevelacao | None = None,
    opcoes_gravacao: OpcoesGravacao | None = None,
) -> SaidaConversao:
    """Relatório de uma conversão que não publicou PNG (inclusive queda do processo de trabalho)."""
    rel = relatorio_de_falha(caminho_cr2, ErroAeroRAW.de_dict(erro), opcoes_revelacao, opcoes_gravacao)
    return SaidaConversao(None, rel, _guardar(rel), erro)


def converter_com_relatorio(
    caminho_cr2: str,
    opcoes_revelacao: OpcoesRevelacao | None = None,
    opcoes_gravacao: OpcoesGravacao | None = None,
    nucleos: int | None = None,
) -> SaidaConversao:
    """``converter_arquivo`` + relatório técnico guardado no histórico local, também nas falhas."""
    try:
        r = converter_arquivo(caminho_cr2, opcoes_revelacao, opcoes_gravacao, nucleos)
    except ErroAeroRAW as e:
        erro = e.para_dict()
    except MemoryError:
        erro = MemoriaInsuficiente().para_dict()
    except Exception:
        erro = FalhaInesperada(detalhe=traceback.format_exc()).para_dict()
    else:
        rel = montar_relatorio(r)
        return SaidaConversao(r, rel, _guardar(rel))
    return relatar_falha(caminho_cr2, erro, opcoes_revelacao, opcoes_gravacao)


@dataclass(frozen=True)
class ResultadoConversao:
    caminho_cr2: str
    caminho_png: str              # o efetivamente gravado (pode ter " (1)" se o nome existia)
    nome_alterado: bool
    sha256_cr2: str               # igual antes e depois (verificado antes de publicar o PNG)
    info: InfoRevelacao
    sha256_pixels: str            # revelação == PNG decodificado pela libpng
    verificacao: ResultadoVerificacao
    tamanho_png: int
    tamanho_exif: int | None      # None = gravado sem metadados (opção do usuário)
    opcoes_gravacao: OpcoesGravacao
    tempos: dict[str, float]      # revelacao, metadados, gravacao, verificacao, total (s)
    memoria_pico: int | None
    # --- Etapa 5: base do relatório técnico (core/relatorio.py) ---
    opcoes_revelacao: OpcoesRevelacao | None = None
    tamanho_cr2: int = 0
    metadados_cr2: MetadadosCamera | None = None    # None = ExifTool não conseguiu ler o CR2
    metadados_png: dict[str, object] = field(default_factory=dict)  # lidos de volta (ExifTool)
    itens: tuple[ItemVerificacao, ...] = ()          # cada conferência com a sua evidência
    inicio: str = ""                                 # data e hora local (ISO 8601)
    ambiente: dict[str, str] = field(default_factory=dict)  # versões dos componentes


def _item_profundidade(info: InfoRevelacao) -> ItemVerificacao:
    niveis = info.estatisticas.niveis_distintos_por_canal
    evidencia = f"níveis distintos por canal (R, G, B): {niveis[0]}, {niveis[1]}, {niveis[2]}"
    if min(niveis) > 256:
        # mais de 256 valores num canal é impossível com uma etapa de 8 bits no caminho
        return ItemVerificacao("Profundidade efetiva acima de 8 bits", True, evidencia + " (> 256)")
    return ItemVerificacao("Profundidade efetiva acima de 8 bits", None,
                           evidencia + " — imagem com poucos tons: medida não conclusiva")


def _preparar_metadados(caminho_cr2: str, largura: int, altura: int, espaco: EspacoCor, com_exif: bool,
                        sem_dados_pessoais: bool) -> bytes | None:
    """Roda em segundo plano durante a revelação: só programas externos e leituras, nenhum arquivo
    criado (o processo pode ser encerrado no meio sem deixar restos)."""
    try:
        versoes_ambiente()  # guardada em cache: ExifTool -ver (~0,2 s) e OpenCV saem do caminho crítico
    except Exception:
        log.warning("Versões do ambiente indisponíveis agora; o relatório tenta de novo", exc_info=True)
    if not com_exif:
        return None
    return gerar_bloco_exif(caminho_cr2, largura, altura, espaco, remover_dados_pessoais=sem_dados_pessoais)


def converter_arquivo(
    caminho_cr2: str,
    opcoes_revelacao: OpcoesRevelacao | None = None,
    opcoes_gravacao: OpcoesGravacao | None = None,
    nucleos: int | None = None,
) -> ResultadoConversao:
    """CR2 -> PNG RGB 16 bits com ICC e EXIF, gravado de forma atômica e verificado.

    Roda inteiro no processo de trabalho: a imagem nunca atravessa o canal entre processos.
    ``nucleos``: linhas de execução para a curva, as estatísticas e a compressão (None = padrão).

    Esperas sobrepostas (Etapa 8, D-36) — nenhuma muda o que é conferido:
    - bloco EXIF e versões do ambiente (ExifTool, ~1 s) saem durante a revelação;
    - o SHA-256 da revelação é calculado durante a gravação (só lê a imagem);
    - a leitura de volta pelo ExifTool acontece durante a decodificação pela libpng.
    """
    og = opcoes_gravacao or OpcoesGravacao()
    orv = opcoes_revelacao or OpcoesRevelacao()
    inicio = time.perf_counter()
    data_hora = datetime.now().astimezone().isoformat(timespec="seconds")
    tempos: dict[str, float] = {}
    caminho_cr2 = os.path.abspath(caminho_cr2)
    sem_pessoais = og.metadados and og.remover_dados_pessoais
    # Frações de progresso aproximadas (a gravação é o passo mais demorado). Cada
    # ``verificar_cancelamento`` é um ponto em que parar não deixa nada no destino.
    progresso.informar("Lendo o arquivo", 0.0)
    sha_cr2 = sha256_arquivo(caminho_cr2)

    final = caminho_destino(caminho_cr2, og.pasta_destino)
    preparar_pasta(final.parent)
    conferir_comprimento(final)  # caminho longo demais: recusa antes da revelação
    if og.duplicados is PoliticaDuplicados.PULAR and final.exists():
        raise DestinoExistente(detalhe=str(final))  # pula antes de qualquer trabalho pesado

    # Lidos uma vez: servem ao recorte (bordas do sensor), à conferência e ao relatório.
    try:
        metadados_cr2: MetadadosCamera | None = ler_metadados(caminho_cr2)
    except FalhaMetadados:
        metadados_cr2 = None  # planejar() tenta de novo e registra o aviso
    # Recorte e dimensões finais saem do cabeçalho: o bloco EXIF não precisa esperar a revelação
    plano = planejar(caminho_cr2, orv, metadados_cr2)

    progresso.verificar_cancelamento()
    auxiliar = paralelo.EmSegundoPlano(_preparar_metadados, caminho_cr2, plano.largura, plano.altura, orv.espaco,
                                       og.metadados, sem_pessoais)
    try:
        progresso.informar("Revelando o RAW", 0.05)
        t = time.perf_counter()
        # Só memória e leituras (o ExifTool auxiliar não cria arquivo): cancelar aqui encerra na hora
        with progresso.encerravel():
            revelacao = revelar(caminho_cr2, orv, metadados_cr2, plano, nucleos)
        tempos["revelacao"] = time.perf_counter() - t
        info = revelacao.info
        altura, largura = revelacao.imagem.shape[:2]

        progresso.verificar_cancelamento()
        progresso.informar("Preparando os metadados", 0.30)
        t = time.perf_counter()
        exif = auxiliar.resultado()
        if exif is not None and (largura, altura) != (plano.largura, plano.altura):
            # a LibRaw entregou outra área (há aviso na revelação): bloco refeito com o tamanho real
            exif = gerar_bloco_exif(caminho_cr2, largura, altura, info.espaco, remover_dados_pessoais=sem_pessoais)
    finally:
        auxiliar.esperar()  # nunca sai daqui com o ExifTool ainda rodando
    icc = perfil_icc(info.espaco)
    auxiliares = [chunk_iccp(info.espaco.value.arquivo_icc.removesuffix(".icc"), icc)]
    if exif is not None:
        auxiliares.append(chunk_exif(exif))
    auxiliares.append(chunk_texto("Software", f"AeroRAW Converter {__version__}"))
    tempos["metadados"] = time.perf_counter() - t  # só a espera que sobrou depois da revelação

    verificar_espaco(final.parent, tamanho_maximo_png(largura, altura, sum(map(len, auxiliares))))
    # a imagem só é referenciada aqui e na linha do SHA-256; é liberada logo após a gravação
    estado = {"imagem": revelacao.imagem}
    del revelacao
    calculo_sha = paralelo.EmSegundoPlano(sha256_pixels, estado["imagem"])
    resultado_verificacao: list[ResultadoVerificacao] = []
    itens: list[ItemVerificacao] = [_item_profundidade(info)]
    lidos: dict[str, object] = {}
    sha_pixels: list[str] = []

    def escrever(arquivo: BinaryIO) -> None:
        t0 = time.perf_counter()
        progresso.verificar_cancelamento()
        progresso.informar("Gravando o PNG", 0.33)
        codificar_png16(arquivo, estado["imagem"], og.compressao, og.filtro, auxiliares,
                        cancelado=progresso.cancelamento_pedido,
                        progresso=lambda f: progresso.informar("Gravando o PNG", 0.33 + 0.52 * f),
                        nucleos=nucleos)
        estado["imagem"] = None
        tempos["gravacao"] = time.perf_counter() - t0

    def verificar(parcial: Path) -> None:
        # Tudo ANTES da publicação: qualquer divergência descarta o .partial.
        t0 = time.perf_counter()
        progresso.verificar_cancelamento()
        progresso.informar("Verificando o PNG", 0.85)
        sha_pixels.append(calculo_sha.resultado())
        leitura = paralelo.EmSegundoPlano(conferir_metadados, parcial, largura, altura, info.espaco,
                                          metadados_cr2, exif is not None, sem_pessoais)
        try:
            v = verificar_png(parcial, largura, altura, sha_pixels[0], icc, exif)
        finally:
            leitura.esperar()  # o ExifTool precisa soltar o arquivo antes de ele ser apagado ou publicado
        resultado_verificacao.append(v)
        itens.extend(v.itens)
        progresso.verificar_cancelamento()
        progresso.informar("Conferindo os metadados", 0.94)
        itens_meta, lido = leitura.resultado()
        itens.extend(itens_meta)
        lidos.update(lido)
        _garantir_inalterado(caminho_cr2, sha_cr2)
        itens.append(ItemVerificacao("Original CR2 inalterado", True,
                                     f"SHA-256 antes = depois ({sha_cr2[:16]}…); aberto somente para leitura"))
        tempos["verificacao"] = time.perf_counter() - t0
        # Último ponto: depois dele o PNG é publicado e a conversão conta como feita.
        progresso.verificar_cancelamento()
        progresso.informar("Publicando", 0.99)

    try:
        publicado = gravar_atomicamente(final, escrever, verificar, og.duplicados)
    finally:
        calculo_sha.esperar()
    tempos["total"] = time.perf_counter() - inicio
    return ResultadoConversao(
        caminho_cr2=caminho_cr2,
        caminho_png=str(publicado),
        nome_alterado=publicado != final,
        sha256_cr2=sha_cr2,
        info=info,
        sha256_pixels=sha_pixels[0],  # revelação == PNG decodificado pela libpng (verificar_png)
        verificacao=resultado_verificacao[0],
        tamanho_png=publicado.stat().st_size,
        tamanho_exif=len(exif) if exif is not None else None,
        opcoes_gravacao=og,
        tempos=tempos,
        memoria_pico=_memoria_pico(),
        opcoes_revelacao=orv,
        tamanho_cr2=os.path.getsize(caminho_cr2),
        metadados_cr2=metadados_cr2,
        metadados_png=lidos,
        itens=tuple(itens),
        inicio=data_hora,
        ambiente=versoes_ambiente(),
    )
