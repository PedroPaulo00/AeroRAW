"""Paralelismo em linhas de execução dentro do processo de trabalho (D-36).

O trabalho pesado por faixas (curva do perfil, estatísticas, compressão deflate, SHA-256) roda em
código C que libera o GIL do Python (NumPy, zlib, hashlib). Por isso várias linhas de execução
usam vários núcleos sem copiar a imagem entre processos.

Regras:
- o RESULTADO nunca depende do número de linhas: a divisão do trabalho é fixa e só a execução é
  paralela (há testes para isso em cada uso);
- no máximo ``janela`` tarefas em andamento: a memória extra fica limitada, qualquer que seja o
  tamanho da imagem;
- um erro numa tarefa cancela as que ainda não começaram e é relançado na linha que consome os
  resultados; interromper o consumo (cancelamento) também.
"""
from __future__ import annotations

import os
import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable, Generic, Iterable, Iterator, TypeVar

T = TypeVar("T")
R = TypeVar("R")

# Acima disso o ganho é pequeno (a gravação mediu 7,2 s com 1 linha, 2,0 s com 4 e 1,5 s com 6
# num processador de 6 núcleos) e cada linha a mais soma memória de trabalho.
NUCLEOS_MAXIMOS = 8


def nucleos_padrao() -> int:
    return max(1, min(NUCLEOS_MAXIMOS, os.cpu_count() or 1))


def resolver(nucleos: int | None) -> int:
    """``None`` = padrão da máquina; qualquer outro valor é limitado a 1–``NUCLEOS_MAXIMOS``."""
    return nucleos_padrao() if nucleos is None else max(1, min(NUCLEOS_MAXIMOS, int(nucleos)))


def em_ordem(funcao: Callable[[T], R], itens: Iterable[T], nucleos: int | None = None,
             janela: int | None = None) -> Iterator[R]:
    """``funcao(item)`` para cada item, em até ``nucleos`` linhas; resultados NA ORDEM dos itens.

    Use dentro de ``contextlib.closing``: ao sair antes do fim, as tarefas que não começaram são
    canceladas e as que estão rodando terminam antes de o controle voltar.
    """
    n = resolver(nucleos)
    if n == 1:
        for item in itens:
            yield funcao(item)
        return
    limite = max(n, janela or n + 1)
    with ThreadPoolExecutor(n, thread_name_prefix="aeroraw-faixa") as executor:
        pendentes: deque[Future] = deque()
        try:
            for item in itens:
                pendentes.append(executor.submit(funcao, item))
                if len(pendentes) >= limite:
                    yield pendentes.popleft().result()
            while pendentes:
                yield pendentes.popleft().result()
        finally:
            for futuro in pendentes:
                futuro.cancel()
            # a saída do "with" espera as tarefas que já estavam rodando


class EmSegundoPlano(Generic[R]):
    """Executa ``funcao(*args, **kwargs)`` numa linha separada.

    ``resultado()`` espera o fim e devolve o valor ou relança o erro. Usado para esconder a espera
    por programas externos (ExifTool) atrás do trabalho de imagem, que roda ao mesmo tempo.
    """

    def __init__(self, funcao: Callable[..., R], *args: Any, **kwargs: Any) -> None:
        self._valor: R | None = None
        self._erro: BaseException | None = None
        self._linha = threading.Thread(target=self._rodar, args=(funcao, args, kwargs),
                                       name=f"aeroraw-{getattr(funcao, '__name__', 'auxiliar')}", daemon=True)
        self._linha.start()

    def _rodar(self, funcao: Callable[..., R], args: tuple, kwargs: dict) -> None:
        try:
            self._valor = funcao(*args, **kwargs)
        except BaseException as e:  # entregue a quem pedir o resultado
            self._erro = e

    def esperar(self) -> None:
        """Espera o fim sem relançar o erro (limpeza antes de apagar um arquivo em uso)."""
        self._linha.join()

    def resultado(self) -> R:
        self._linha.join()
        if self._erro is not None:
            raise self._erro
        return self._valor  # type: ignore[return-value]
