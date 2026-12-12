"""Executa tarefas no processo de trabalho sem travar a interface (D-30).

Cada ``Canal`` tem uma linha de execução própria (``threading``) que conversa com um
``ProcessoTrabalho``. O resultado volta à linha da interface por um sinal do Qt.

- canal "leve" (lista e prévia): o processo fica vivo e é encerrado após alguns segundos ocioso;
- canal "pesado" (conversão e comparação): o processo é encerrado depois de CADA tarefa, para
  devolver toda a memória ao Windows (importante em máquinas com 4 GB).
"""
from __future__ import annotations

import itertools
import logging
import queue
import threading
import time
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

from ..core.errors import ErroAeroRAW, FalhaInesperada
from ..jobs.worker import ProcessoTrabalho

log = logging.getLogger("aeroraw.interface")

Resposta = Callable[[Any, "ErroAeroRAW | None"], None]

PRIORIDADE_ALTA, PRIORIDADE_NORMAL = 0, 1


class Canal(QObject):
    _terminou = Signal(object, object, object)  # (ao_terminar, resultado, erro)

    def __init__(self, nome: str, reciclar: bool = False, ocioso_s: float = 20.0,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._processo = ProcessoTrabalho()
        self._reciclar = reciclar
        self._ocioso_s = ocioso_s
        self._fila: queue.PriorityQueue = queue.PriorityQueue()
        self._ordem = itertools.count()
        self._parando = threading.Event()
        self._pendentes = 0
        self._terminou.connect(self._entregar)
        self._linha = threading.Thread(target=self._laco, name=f"aeroraw-{nome}", daemon=True)
        self._linha.start()

    @property
    def ocupado(self) -> bool:
        return self._pendentes > 0

    @property
    def pid(self) -> int | None:
        return self._processo.pid

    def enviar(self, funcao: Callable[..., Any], *args: Any, ao_terminar: Resposta,
               tempo_limite: float | None = None, prioridade: int = PRIORIDADE_NORMAL) -> None:
        self._pendentes += 1
        self._fila.put((prioridade, next(self._ordem), (funcao, args, tempo_limite, ao_terminar)))

    def _laco(self) -> None:
        while not self._parando.is_set():
            try:
                _, _, item = self._fila.get(timeout=self._ocioso_s)
            except queue.Empty:
                self._processo.encerrar()  # ocioso: libera a memória do processo
                continue
            if item is None or self._parando.is_set():
                break
            funcao, args, tempo_limite, ao_terminar = item
            resultado = erro = None
            try:
                resultado = self._processo.executar(funcao, *args, tempo_limite=tempo_limite)
            except ErroAeroRAW as e:
                erro = e
            except Exception as e:  # nunca derruba a linha de execução
                log.exception("Falha ao executar %s", getattr(funcao, "__name__", funcao))
                erro = FalhaInesperada(detalhe=f"{type(e).__name__}: {e}")
            if self._reciclar:
                self._processo.encerrar()
            if not self._parando.is_set():
                self._terminou.emit(ao_terminar, resultado, erro)
            # Solta as referências antes de voltar a esperar: o resultado de uma comparação tem
            # dezenas de MB e ficaria preso aqui até o próximo pedido.
            item = funcao = args = ao_terminar = resultado = erro = None
        self._processo.encerrar()

    def _entregar(self, ao_terminar: Resposta, resultado: Any, erro: ErroAeroRAW | None) -> None:
        self._pendentes -= 1
        if not self._parando.is_set():
            ao_terminar(resultado, erro)

    def cancelar(self, espera_s: float = 2.0) -> None:
        """Como ``parar``, mas primeiro pede à tarefa que pare: o processo sai como cancelado, e não
        como se tivesse caído. O canal não serve mais depois disto."""
        self._parando.set()
        self._processo.pedir_cancelamento()
        self._fila.put((-1, -1, None))
        self._linha.join(timeout=espera_s)
        self.parar()

    def parar(self, espera_s: float = 10.0) -> None:
        """Interrompe o que estiver rodando e encerra o processo. Respostas pendentes são descartadas."""
        self._parando.set()
        self._fila.put((-1, -1, None))
        limite = time.monotonic() + espera_s
        # Em laço: o pedido pode estar justamente iniciando o processo filho neste instante.
        while self._linha.is_alive() and time.monotonic() < limite:
            self._processo.interromper()
            self._linha.join(timeout=0.1)
        self._pendentes = 0
