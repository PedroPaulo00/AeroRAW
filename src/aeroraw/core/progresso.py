"""Progresso e cancelamento cooperativo de uma tarefa (D-33).

Quem executa a tarefa chama ``informar`` e ``verificar_cancelamento`` em pontos seguros; quem a
hospeda (o processo de trabalho) diz para onde o progresso vai e como saber se houve um pedido de
cancelamento, com ``acompanhar``. Sem hospedeiro (testes, ferramentas de linha de comando) as
duas chamadas não fazem nada.

O cancelamento é cooperativo: a revelação da LibRaw não pode ser interrompida no meio, então o
pedido só é atendido no ponto de conferência seguinte — exceto dentro de um trecho ``encerravel``
(D-36): ali nada foi gravado no destino e nenhum arquivo temporário existe, e o hospedeiro pode
encerrar o processo na hora (os programas auxiliares morrem junto, ``jobs/worker.py``).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator

from .errors import ConversaoCancelada

Emissor = Callable[[str, float], None]

_PASSO_MINIMO = 0.01  # não envia mensagens para variações menores que 1%

_emissor: Emissor | None = None
_pedido: Callable[[], bool] | None = None
_marcar: Callable[[bool], None] | None = None
_ultimo: tuple[str, float] = ("", -1.0)


@contextmanager
def acompanhar(emissor: Emissor | None, pedido_de_cancelamento: Callable[[], bool] | None,
               marcar_encerravel: Callable[[bool], None] | None = None) -> Iterator[None]:
    global _emissor, _pedido, _marcar, _ultimo
    anterior = (_emissor, _pedido, _marcar, _ultimo)
    _emissor, _pedido, _marcar, _ultimo = emissor, pedido_de_cancelamento, marcar_encerravel, ("", -1.0)
    try:
        yield
    finally:
        _emissor, _pedido, _marcar, _ultimo = anterior


@contextmanager
def encerravel() -> Iterator[None]:
    """Trecho em que encerrar o processo à força não deixa nada para trás.

    Só pode envolver trabalho em memória e leituras: nenhum arquivo é criado no destino nem em
    pasta temporária. Com cancelamento pedido, o hospedeiro encerra o processo na hora em vez de
    esperar o próximo ponto de conferência.
    """
    if _marcar is None:
        yield
        return
    _marcar(True)
    try:
        yield
    finally:
        _marcar(False)


def informar(etapa: str, fracao: float) -> None:
    """``fracao``: parte concluída da tarefa inteira, de 0 a 1."""
    global _ultimo
    if _emissor is None:
        return
    # Nunca anda para trás: 0.33 + 0.52 dá 0.8500000000000001, e a etapa seguinte começa em 0.85
    fracao = min(1.0, max(0.0, float(fracao), _ultimo[1]))
    if etapa == _ultimo[0] and fracao - _ultimo[1] < _PASSO_MINIMO:
        return
    _ultimo = (etapa, fracao)
    _emissor(etapa, fracao)


def cancelamento_pedido() -> bool:
    return _pedido is not None and _pedido()


def verificar_cancelamento() -> None:
    if cancelamento_pedido():
        raise ConversaoCancelada(detalhe="cancelamento pedido pelo usuário")
