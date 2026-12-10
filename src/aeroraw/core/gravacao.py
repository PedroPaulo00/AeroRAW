"""Gravação atômica no destino, sem nunca sobrescrever sem autorização (D-14, D-28).

Sequência:
1. grava em ``<nome>.png.<PID>-<aleatório>.partial`` na MESMA pasta do destino (mesmo volume: a
   renomeação é atômica). O PID é o do processo que grava: depois de uma queda, a limpeza apaga
   só os parciais DAQUELE processo, nunca os de outra instância do programa gravando o mesmo nome
   (Etapa 9: antes, a falha de uma conversão apagava o parcial de qualquer processo);
2. descarrega no disco (``flush`` + ``fsync``) e fecha;
3. verifica o arquivo parcial (``core/validator.py``);
4. publica conforme a política de nomes duplicados:
   - RENOMEAR (padrão): ``foto.png``, ``foto (1).png``, ``foto (2).png``…;
   - PULAR: se o nome existe, nada é publicado (``DestinoExistente``);
   - SUBSTITUIR: substitui o existente — só com autorização explícita do usuário.

No Windows, ``os.rename`` falha se o destino existe: a verificação de existência e a publicação
são uma única operação do sistema, sem janela para outro processo gravar no meio.
Em QUALQUER falha ou cancelamento, o ``.partial`` é apagado: nenhum arquivo incompleto fica
com aparência de pronto.
"""
from __future__ import annotations

import errno
import glob
import os
import secrets
import shutil
import time
from enum import Enum
from pathlib import Path
from typing import BinaryIO, Callable, Iterable

from .errors import (
    LIMITE_CAMINHO,
    DestinoExistente,
    ErroAeroRAW,
    EspacoInsuficiente,
    FalhaGravacao,
    caminho_longo_demais,
)

SUFIXO_PARCIAL = ".partial"
_MARGEM_DISCO = 32 * 2**20  # folga além do tamanho máximo do PNG
_MAX_RENOMEACOES = 9999
_ERROS_DISCO_CHEIO = {errno.ENOSPC, 112, 39}  # ERROR_DISK_FULL (112), ERROR_HANDLE_DISK_FULL (39)


class PoliticaDuplicados(str, Enum):
    RENOMEAR = "renomear"
    PULAR = "pular"
    SUBSTITUIR = "substituir"


def caminho_destino(cr2: str | os.PathLike[str], pasta_destino: str | os.PathLike[str] | None = None) -> Path:
    """``foto.CR2`` -> ``<pasta>/foto.png`` (pasta padrão: a do próprio CR2)."""
    origem = Path(os.path.abspath(cr2))
    pasta = Path(os.path.abspath(pasta_destino)) if pasta_destino else origem.parent
    return pasta / (origem.stem + ".png")


def _caminho_longo(caminho: object, detalhe: str) -> FalhaGravacao:
    return FalhaGravacao(
        f"O caminho no destino teria {len(str(caminho))} caracteres, mais que o limite do Windows "
        f"({LIMITE_CAMINHO}). Escolha uma pasta de destino de caminho mais curto.", detalhe)


def _traduzir(erro: OSError, caminho: object) -> ErroAeroRAW:
    detalhe = f"{type(erro).__name__}: {erro} | {caminho}"
    if erro.errno in _ERROS_DISCO_CHEIO or getattr(erro, "winerror", None) in _ERROS_DISCO_CHEIO:
        return EspacoInsuficiente(detalhe=detalhe)
    if caminho_longo_demais(caminho):
        return _caminho_longo(caminho, detalhe)
    return FalhaGravacao(detalhe=detalhe)


def nome_parcial(final: Path) -> Path:
    """``foto.png`` -> ``foto.png.<PID>-<aleatório>.partial`` (ver o topo do módulo)."""
    return final.with_name(f"{final.name}.{os.getpid()}-{secrets.token_hex(4)}{SUFIXO_PARCIAL}")


def conferir_comprimento(final: Path) -> None:
    """Recusa, ANTES do trabalho pesado, um destino cujo arquivo parcial passaria do limite do Windows.

    O parcial tem o nome mais longo da gravação (~25 caracteres além do PNG): um PNG que caberia
    no limite pode não caber como parcial. Sem esta conferência, a falha só aparecia depois da
    revelação inteira (medido na Etapa 9).
    """
    parcial = nome_parcial(final)
    if caminho_longo_demais(parcial):
        raise _caminho_longo(parcial, f"parcial com {len(str(parcial))} caracteres: {parcial}")


def preparar_pasta(pasta: Path) -> None:
    try:
        pasta.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise _traduzir(e, pasta) from e
    if not pasta.is_dir():
        raise FalhaGravacao(detalhe=f"o destino não é uma pasta: {pasta}")


def verificar_espaco(pasta: Path, bytes_necessarios: int) -> None:
    try:
        livre = shutil.disk_usage(pasta).free
    except OSError as e:
        raise _traduzir(e, pasta) from e
    if livre < bytes_necessarios + _MARGEM_DISCO:
        raise EspacoInsuficiente(
            f"Espaço livre insuficiente no destino: são necessários até "
            f"{(bytes_necessarios + _MARGEM_DISCO) / 2**20:.0f} MB e há {livre / 2**20:.0f} MB livres.",
            f"pasta={pasta} necessario={bytes_necessarios} livre={livre}",
        )


def _candidatos(final: Path):
    yield final
    for k in range(1, _MAX_RENOMEACOES + 1):
        yield final.with_name(f"{final.stem} ({k}){final.suffix}")


def _publicar(parcial: Path, final: Path, politica: PoliticaDuplicados) -> Path:
    if politica is PoliticaDuplicados.SUBSTITUIR:
        try:
            os.replace(parcial, final)
        except OSError as e:
            raise _traduzir(e, final) from e
        return final
    for candidato in _candidatos(final):
        try:
            os.rename(parcial, candidato)  # Windows: falha se o candidato já existe
            return candidato
        except FileExistsError:
            if politica is PoliticaDuplicados.PULAR:
                raise DestinoExistente(detalhe=str(final)) from None
        except OSError as e:
            raise _traduzir(e, candidato) from e
    raise FalhaGravacao("Não foi possível escolher um nome livre no destino.", str(final))


def gravar_atomicamente(
    final: Path,
    escrever: Callable[[BinaryIO], None],
    verificar: Callable[[Path], None],
    politica: PoliticaDuplicados = PoliticaDuplicados.RENOMEAR,
) -> Path:
    """Grava, verifica e publica. Devolve o caminho efetivamente publicado."""
    parcial = nome_parcial(final)
    try:
        try:
            # "xb": cria exclusivamente — nunca reaproveita um arquivo existente
            with open(parcial, "xb", buffering=1 << 20) as f:
                escrever(f)
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:
            raise _traduzir(e, parcial) from e
        verificar(parcial)
        return _publicar(parcial, final, politica)
    finally:
        # só existe aqui se algo falhou (inclusive cancelamento ou interrupção)
        try:
            parcial.unlink(missing_ok=True)
        except OSError:
            pass


def limpar_parciais(final: Path, pids: Iterable[int], insistir_s: float = 0.0) -> list[Path]:
    """Apaga parciais deixados por um processo de trabalho encerrado à força (tempo limite, queda).

    ``pids``: os processos de trabalho que gravaram (ou podem ter gravado) ``final``; parciais de
    outros processos — outra instância do programa gravando o mesmo nome — nunca são tocados.
    ``insistir_s``: um programa auxiliar do processo morto (ExifTool) pode segurar o arquivo por
    um instante; tenta de novo até esse prazo.
    """
    padroes = [f"{glob.escape(final.name)}.{pid}-*{SUFIXO_PARCIAL}" for pid in sorted(set(pids))]
    removidos: list[Path] = []
    limite = time.monotonic() + insistir_s
    while padroes:
        presos = False
        for p in (p for padrao in padroes for p in final.parent.glob(padrao)):
            try:
                p.unlink()
                removidos.append(p)
            except FileNotFoundError:
                pass
            except OSError:
                presos = True
        if not presos or time.monotonic() >= limite:
            break
        time.sleep(0.1)
    return removidos
