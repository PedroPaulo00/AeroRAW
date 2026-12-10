"""Processo de trabalho isolado (D-12).

Se a LibRaw travar ou violar a memória num arquivo malformado, apenas o processo
filho morre: o principal recebe ``FalhaProcessoTrabalho`` e o próximo pedido
inicia um filho novo. Encerrar o filho também devolve toda a memória ao Windows.

Um pedido por vez por instância; o paralelismo (``jobs/fila.py``) usa várias instâncias.

Durante um pedido o filho pode enviar mensagens de progresso (``core/progresso.py``). O pedido de
cancelamento segue por um canal próprio, de mão única (D-33): o filho o consulta nos pontos de
conferência, e matar o filho nunca deixa uma trava presa no principal.
Usa o método "spawn" (o único do Windows): as funções enviadas precisam ser
funções de módulo e o programa principal precisa de ``if __name__ == "__main__"``.

Etapa 8 (D-36):
- o filho roda com prioridade ABAIXO DO NORMAL: usa os núcleos livres sem disputar com a janela
  e com os outros programas do usuário;
- o filho entra num "Job Object" do Windows que encerra os processos dele (ExifTool) quando ele
  morre: encerrar o filho à força nunca deixa um ExifTool órfão segurando um arquivo;
- dentro de um trecho ``encerravel`` (revelação), uma linha de vigia do próprio filho confere o
  pedido de cancelamento a cada 50 ms e, havendo pedido, encerra o processo na hora com o código
  ``CODIGO_CANCELADO``; o principal entrega ``ConversaoCancelada``. Quem decide é o filho, que
  sabe exatamente onde está: o principal nunca encerra com base num aviso atrasado.
"""
from __future__ import annotations

import logging
import multiprocessing as mp
import os
import sys
import threading
import time
import traceback
from multiprocessing.connection import Connection, wait
from typing import Any, Callable

from ..core import progresso
from ..core.errors import (
    ConversaoCancelada,
    ErroAeroRAW,
    FalhaInesperada,
    FalhaProcessoTrabalho,
    MemoriaInsuficiente,
    TempoEsgotado,
)

log = logging.getLogger("aeroraw.worker")

CODIGO_CANCELADO = 0xAE      # saída do filho encerrado por cancelamento num trecho encerrável
_VIGIA_S = 0.05


def _silenciar_dialogos_de_falha() -> None:
    """Evita a janela "o programa parou de funcionar" quando o filho quebra."""
    if sys.platform == "win32":
        import ctypes

        # SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)


def _baixar_prioridade() -> None:
    try:
        import psutil

        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 10)
    except Exception:  # sem permissão ou plataforma sem suporte: segue na prioridade normal
        log.warning("Não foi possível baixar a prioridade do processo de trabalho", exc_info=True)


# Mantido vivo enquanto o processo existir: fechar o último identificador encerra o Job e os filhos.
_JOB = None


def _amarrar_filhos_ao_processo() -> bool:
    """Coloca este processo num Job Object com "encerrar ao fechar" (só Windows).

    Os programas que ele iniciar (ExifTool) entram no mesmo Job; quando este processo morre — mesmo
    encerrado à força — o Windows fecha o identificador do Job e encerra todos eles.
    """
    global _JOB
    if sys.platform != "win32" or _JOB is not None:
        return _JOB is not None
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _Basico(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _ContadoresIO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount",
                                                   "OtherOperationCount", "ReadTransferCount",
                                                   "WriteTransferCount", "OtherTransferCount")]

    class _Estendido(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _Basico), ("IoInfo", _ContadoresIO),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
    # Tipos declarados: sem eles o ctypes passa identificadores de 64 bits como int de 32 (o
    # pseudo-identificador de GetCurrentProcess, -1, estoura a conversão).
    kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.argtypes = ()
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        log.warning("CreateJobObject falhou (%s)", ctypes.get_last_error())
        return False
    info = _Estendido()
    info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel32.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                          ctypes.byref(info), ctypes.sizeof(info))
    ok = ok and kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess())
    if not ok:  # ex.: Windows antigo sem Jobs aninhados; os parciais ainda são limpos pelo principal
        log.warning("Job Object indisponível (%s): ExifTool pode sobreviver a um encerramento forçado",
                    ctypes.get_last_error())
        kernel32.CloseHandle(job)
        return False
    _JOB = job
    return True


def _laco_filho(conexao: Connection, controle: Connection) -> None:
    _silenciar_dialogos_de_falha()
    _baixar_prioridade()
    try:
        _amarrar_filhos_ao_processo()
    except Exception:  # proteção extra: não ter o Job nunca impede a conversão
        log.warning("Não foi possível criar o Job Object do processo de trabalho", exc_info=True)
    envio = threading.Lock()  # linhas auxiliares da tarefa também podem informar algo

    def enviar(mensagem: tuple) -> None:
        try:
            with envio:
                conexao.send(mensagem)
        except (EOFError, OSError):
            pass  # o principal se foi: a tarefa termina e o laço sai

    def emitir(etapa: str, fracao: float) -> None:
        enviar(("progresso", (etapa, fracao)))

    def cancelado() -> bool:
        # A mensagem não é consumida: uma vez pedido, o cancelamento continua valendo.
        # poll(0) só espia o canal (PeekNamedPipe): pode ser chamado por duas linhas ao mesmo tempo.
        try:
            return controle.poll(0)
        except (EOFError, OSError):
            return True  # o principal se foi: parar é o correto

    vigia_trava = threading.Lock()
    vigia: list = []  # [evento de parada, linha] enquanto um trecho encerrável está aberto

    def vigiar(parar: threading.Event) -> None:
        while not parar.wait(_VIGIA_S):
            with vigia_trava:  # marcar_encerravel(False) espera esta trava: nunca sai fora do trecho
                if not parar.is_set() and cancelado():
                    os._exit(CODIGO_CANCELADO)

    def marcar_encerravel(sim: bool) -> None:
        if sim and not vigia:
            parar = threading.Event()
            linha = threading.Thread(target=vigiar, args=(parar,), name="aeroraw-vigia", daemon=True)
            vigia[:] = [parar, linha]
            linha.start()
        elif not sim and vigia:
            parar, linha = vigia
            with vigia_trava:
                parar.set()
            linha.join()
            vigia.clear()

    while True:
        try:
            pedido = conexao.recv()
        except (EOFError, OSError):
            return  # processo principal encerrou
        if pedido is None:
            return
        funcao, args, kwargs = pedido
        try:
            with progresso.acompanhar(emitir, cancelado, marcar_encerravel):
                resposta = ("ok", funcao(*args, **kwargs))
        except ErroAeroRAW as e:
            resposta = ("erro", e.para_dict())
        except MemoryError:
            resposta = ("erro", MemoriaInsuficiente().para_dict())
        except Exception:
            resposta = ("erro", FalhaInesperada(detalhe=traceback.format_exc()).para_dict())
        try:
            with envio:
                conexao.send(resposta)
        except (EOFError, BrokenPipeError):
            return
        except Exception:  # resultado não serializável
            with envio:
                conexao.send(("erro", FalhaInesperada(detalhe=traceback.format_exc()).para_dict()))


class ProcessoTrabalho:
    def __init__(self) -> None:
        self._contexto = mp.get_context("spawn")
        self._processo: mp.process.BaseProcess | None = None
        self._conexao: Connection | None = None
        self._controle: Connection | None = None
        self._cancelar = False
        self._trava = threading.Lock()
        self._trava_controle = threading.Lock()
        # Todo processo filho já iniciado por esta instância, mesmo depois de descartado: quem
        # limpa os parciais de uma conversão que caiu precisa saber QUEM os gravou (gravacao.py).
        self.pids: list[int] = []

    @property
    def pid(self) -> int | None:
        return self._processo.pid if self._processo is not None else None

    def _garantir_processo(self) -> None:
        if self._processo is not None and self._processo.is_alive():
            return
        self._descartar()
        principal, filho = self._contexto.Pipe()
        escuta, controle = self._contexto.Pipe(duplex=False)
        processo = self._contexto.Process(target=_laco_filho, args=(filho, escuta), name="aeroraw-trabalho",
                                          daemon=True)
        processo.start()
        if processo.pid is not None:
            self.pids.append(processo.pid)
        filho.close()  # essencial: assim a morte do filho encerra a conexão (EOF)
        escuta.close()
        self._processo, self._conexao = processo, principal
        with self._trava_controle:
            self._controle = controle
            if self._cancelar:  # pedido feito antes de o processo existir
                self._enviar_cancelamento()

    def pedir_cancelamento(self) -> None:
        """Pede que a tarefa em curso pare no próximo ponto de conferência. Não bloqueia.

        Vale para esta instância até o fim: quem cancela descarta o ``ProcessoTrabalho``.
        """
        with self._trava_controle:
            if self._cancelar:
                return
            self._cancelar = True
            self._enviar_cancelamento()

    def _enviar_cancelamento(self) -> None:
        if self._controle is not None:
            try:
                self._controle.send_bytes(b"cancelar")
            except OSError:
                pass  # o processo já terminou

    def executar(self, funcao: Callable[..., Any], *args: Any, tempo_limite: float | None = None,
                 ao_progredir: Callable[[str, float], None] | None = None, **kwargs: Any) -> Any:
        """Executa ``funcao(*args, **kwargs)`` no processo filho e devolve o resultado.

        ``ao_progredir(etapa, fracao)`` é chamado nesta mesma linha de execução a cada mensagem de
        progresso. ``tempo_limite`` vale para o pedido inteiro.

        Levanta o erro tipado ocorrido no filho, ``TempoEsgotado`` ou
        ``FalhaProcessoTrabalho``.
        """
        with self._trava:
            self._garantir_processo()
            assert self._conexao is not None and self._processo is not None
            try:
                self._conexao.send((funcao, args, kwargs))
                prazo = None if tempo_limite is None else time.monotonic() + tempo_limite
                while True:
                    # Espera uma mensagem OU a morte do filho. Só o canal não basta: se o filho
                    # morre ainda na partida, no Windows ele pode nunca sinalizar o fim (D-32).
                    resta = None if prazo is None else max(0.0, prazo - time.monotonic())
                    prontos = wait([self._conexao, self._processo.sentinel], resta)
                    if not prontos or (prazo is not None and time.monotonic() > prazo):
                        self._descartar()
                        log.error("Tempo limite de %s s excedido em %s", tempo_limite, funcao.__name__)
                        raise TempoEsgotado(detalhe=f"{funcao.__name__}: limite de {tempo_limite} s")
                    if self._conexao not in prontos and not self._conexao.poll(0):
                        raise EOFError("o processo de trabalho terminou sem responder")
                    situacao, carga = self._conexao.recv()
                    if situacao != "progresso":
                        break
                    if ao_progredir is not None:
                        ao_progredir(*carga)
            except (EOFError, OSError) as e:
                self._processo.join(timeout=5)
                codigo = self._processo.exitcode
                self._descartar()
                if codigo == CODIGO_CANCELADO:
                    log.info("Processo de trabalho encerrado por cancelamento em %s", funcao.__name__)
                    raise ConversaoCancelada(detalhe="processo encerrado num trecho sem nada gravado") from e
                log.error("Processo de trabalho caiu em %s (código %s)", funcao.__name__, codigo)
                raise FalhaProcessoTrabalho(detalhe=f"código de saída {codigo}") from e
            except ErroAeroRAW:
                raise
            except BaseException:
                # Interrupção ou pedido não serializável: descarta o filho para que
                # uma resposta atrasada nunca seja entregue ao pedido seguinte
                self._descartar()
                raise
        if situacao == "ok":
            return carga
        erro = ErroAeroRAW.de_dict(carga)
        log.warning("%s: %s | %s", erro.codigo, erro.mensagem, erro.detalhe)
        raise erro

    def interromper(self) -> None:
        """Mata o filho SEM esperar a trava (fechar o programa no meio de uma conversão).

        Quem estiver aguardando em ``executar`` recebe ``FalhaProcessoTrabalho`` e faz a limpeza.
        Um ``.partial`` deixado no destino é apagado por quem pediu a conversão.
        """
        processo = self._processo
        if processo is not None and processo.is_alive():
            processo.kill()

    def _descartar(self) -> None:
        """Encerra o filho imediatamente."""
        with self._trava_controle:
            if self._controle is not None:
                self._controle.close()
                self._controle = None
        if self._conexao is not None:
            self._conexao.close()
        if self._processo is not None:
            if self._processo.is_alive():
                self._processo.kill()
            self._processo.join(timeout=5)
        self._processo = self._conexao = None

    def encerrar(self) -> None:
        """Encerramento normal: pede ao filho que saia e força se necessário."""
        with self._trava:
            if self._conexao is not None and self._processo is not None and self._processo.is_alive():
                try:
                    self._conexao.send(None)
                    self._processo.join(timeout=5)
                except OSError:
                    pass
            self._descartar()

    def __enter__(self) -> "ProcessoTrabalho":
        return self

    def __exit__(self, *_: object) -> None:
        self.encerrar()
