"""Fila de conversão em lote, sem Qt (D-34).

Cada conversão roda num processo de trabalho próprio, encerrado ao terminar (a memória volta ao
Windows). Com paralelismo 1 (padrão) é uma foto por vez; acima disso, mais fotos entram só se a
memória livre comportar a estimativa de todas.

Regras que protegem os arquivos do usuário:
- duas conversões com o MESMO destino nunca rodam ao mesmo tempo (a limpeza de um ``.partial``
  poderia apagar o do outro);
- com "substituir", só são substituídos os arquivos que o usuário viu e autorizou
  (``substituiveis``); um PNG gerado pelo próprio lote nunca é substituído;
- cancelar é cooperativo (D-33); se o processo não responder no prazo, é encerrado e os parciais
  são apagados.

``ao_evento`` é chamado por linhas de execução da fila (e por ``cancelar``): quem usa interface
precisa repassar os eventos para a linha dela.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Iterable

import psutil

from ..config.modes import OpcoesGravacao, OpcoesRevelacao
from ..core.demosaic import estimar_memoria_revelacao
from ..core.errors import ConversaoCancelada, ErroAeroRAW, FalhaInesperada, MemoriaInsuficiente
from ..core.gravacao import PoliticaDuplicados, caminho_destino, limpar_parciais
from ..core.paralelo import nucleos_padrao
from ..core.raw_decoder import TipoRaw
from . import historico
from .tasks import SaidaConversao, converter_com_relatorio, relatar_falha
from .worker import ProcessoTrabalho

log = logging.getLogger("aeroraw.fila")

PARALELISMO_LIMITE = 4
LIMITE_ARQUIVOS_POR_IMPORTACAO = 5000
_RESERVA_MEMORIA = 512 * 2**20       # deixada para o Windows e a interface ao somar conversões
_PIXELS_DESCONHECIDOS = 53_000_000   # foto ainda não lida: supõe a maior câmera CR2 (50 MP)
PRAZO_CANCELAMENTO_S = 5.0           # depois disso o processo que não respondeu é encerrado
_PRAZO_FECHAMENTO_S = 2.0
_INSISTIR_LIMPEZA_S = 3.0
_PASTAS_IGNORADAS = {"$recycle.bin", "system volume information"}


def paralelismo_maximo() -> int:
    return max(1, min(PARALELISMO_LIMITE, os.cpu_count() or 1))


def chave_de_caminho(caminho: str | os.PathLike[str]) -> str:
    """Mesmo arquivo no Windows = mesma chave (sem diferenciar maiúsculas)."""
    return os.path.normcase(os.path.abspath(caminho))


# ---------------------------------------------------------------------------------------------
# Importação de pastas
# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Varredura:
    arquivos: tuple[str, ...]
    pastas_ilegiveis: int
    truncada: bool          # havia mais que o limite; só os primeiros foram devolvidos


def listar_cr2(pastas: list[str], limite: int = LIMITE_ARQUIVOS_POR_IMPORTACAO) -> Varredura:
    """Todos os .CR2 das pastas e subpastas, em ordem de nome. Roda no processo de trabalho.

    Atalhos de pasta (links simbólicos e junções) não são seguidos: poderiam formar ciclos.
    """
    achados: dict[str, str] = {}
    ilegiveis = 0

    def falhou(erro: OSError) -> None:
        nonlocal ilegiveis
        ilegiveis += 1
        log.warning("Pasta não lida: %s", erro)

    for pasta in pastas:
        for raiz, subpastas, arquivos in os.walk(pasta, onerror=falhou):
            subpastas[:] = sorted(
                (s for s in subpastas
                 if s.lower() not in _PASTAS_IGNORADAS
                 and not os.path.islink(os.path.join(raiz, s))
                 and not os.path.isjunction(os.path.join(raiz, s))),
                key=str.lower)
            for nome in sorted(arquivos, key=str.lower):
                if not nome.lower().endswith(".cr2"):
                    continue
                caminho = os.path.abspath(os.path.join(raiz, nome))
                if len(achados) >= limite and chave_de_caminho(caminho) not in achados:
                    return Varredura(tuple(achados.values()), ilegiveis, True)
                achados.setdefault(chave_de_caminho(caminho), caminho)
    return Varredura(tuple(achados.values()), ilegiveis, False)


# ---------------------------------------------------------------------------------------------
# Lote
# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Pedido:
    chave: str                          # identificador de quem pediu
    cr2: str
    pixels_sensor: int | None = None    # para estimar a memória; None = ainda não se sabe
    tipo: TipoRaw | None = None         # Bayer ou reduzido (sRAW/mRAW); None = supõe o pior


@dataclass(frozen=True)
class Resumo:
    total: int = 0
    convertidas: int = 0
    puladas: int = 0
    falhas: int = 0
    canceladas: int = 0                 # interrompidas no meio
    nao_iniciadas: int = 0              # estavam na fila quando houve o cancelamento
    tempo_s: float = 0.0


@dataclass(frozen=True)
class Evento:
    tipo: str                           # iniciou | progresso | reenfileirado | terminou | nao_iniciado | fim
    chave: str = ""
    etapa: str = ""
    fracao: float = 0.0
    saida: SaidaConversao | None = None
    erro: ErroAeroRAW | None = None     # falha do processo de trabalho (queda, tempo)
    resumo: Resumo | None = None


@dataclass(eq=False)
class _Item:
    pedido: Pedido
    destino: Path
    estimativa: int
    sozinho: bool = False               # repetição após falta de memória: roda sem companhia
    acompanhado: bool = False           # outra conversão rodou ao mesmo tempo


def destinos_existentes(pedidos: Iterable[Pedido], opcoes: OpcoesGravacao) -> list[Path]:
    """PNGs que já existem nos destinos do lote (para pedir autorização antes de substituir)."""
    vistos: dict[str, Path] = {}
    for p in pedidos:
        destino = caminho_destino(p.cr2, opcoes.pasta_destino)
        if destino.exists():
            vistos.setdefault(chave_de_caminho(destino), destino)
    return list(vistos.values())


def destinos_repetidos(pedidos: Iterable[Pedido], opcoes: OpcoesGravacao) -> int:
    """Quantas fotos do lote apontam para um nome já usado por outra foto do mesmo lote."""
    chaves = [chave_de_caminho(caminho_destino(p.cr2, opcoes.pasta_destino)) for p in pedidos]
    return len(chaves) - len(set(chaves))


class Lote:
    def __init__(
        self,
        pedidos: Iterable[Pedido],
        opcoes_revelacao: OpcoesRevelacao,
        opcoes_gravacao: OpcoesGravacao,
        ao_evento: Callable[[Evento], None],
        paralelismo: int = 1,
        substituiveis: Iterable[Path] = (),
        tempo_limite: float | None = 1800.0,
        funcao: Callable[..., Any] = converter_com_relatorio,
        memoria_livre: Callable[[], int] = lambda: psutil.virtual_memory().available,
    ) -> None:
        self._orv, self._og = opcoes_revelacao, opcoes_gravacao
        self._ao_evento = ao_evento
        self._tempo_limite = tempo_limite
        self._funcao = funcao
        self._memoria_livre = memoria_livre
        self._pendentes = [
            _Item(p, caminho_destino(p.cr2, opcoes_gravacao.pasta_destino),
                  estimar_memoria_revelacao(opcoes_revelacao.algoritmo, p.pixels_sensor or _PIXELS_DESCONHECIDOS,
                                            p.tipo))
            for p in pedidos
        ]
        self.paralelismo = max(1, min(PARALELISMO_LIMITE, paralelismo, len(self._pendentes) or 1))
        # Núcleos de cada conversão (Etapa 8): cada uma já usa várias linhas de execução na curva,
        # nas estatísticas e na compressão; com conversões simultâneas, os núcleos são divididos
        # entre elas para não disputarem a mesma CPU (o resultado não depende disso).
        self.nucleos = max(1, nucleos_padrao() // self.paralelismo)
        self._substituiveis = {chave_de_caminho(c) for c in substituiveis}
        self._publicados: set[str] = set()
        self._condicao = threading.Condition()
        self._emissao = threading.RLock()  # mantém "nao_iniciado" antes de "fim"
        self._ativos: dict[_Item, ProcessoTrabalho] = {}
        self._processos: set[ProcessoTrabalho] = set()  # inclui os que só geram relatório
        self._linhas: list[threading.Thread] = []
        self._linhas_vivas = 0
        self._cancelado = False
        self._parando = False
        self._temporizador: threading.Timer | None = None
        self._resumo = Resumo(total=len(self._pendentes))
        self._inicio = 0.0
        self.terminado = False
        self.pico_simultaneo = 0

    # ------------------------------------------------------------------ controle
    @property
    def total(self) -> int:
        return self._resumo.total

    @property
    def cancelado(self) -> bool:
        return self._cancelado

    def pids(self) -> list[int]:
        with self._condicao:
            return [p.pid for p in self._ativos.values() if p.pid is not None]

    def destinos_em_uso(self) -> list[Path]:
        with self._condicao:
            return [i.destino for i in self._ativos]

    def iniciar(self) -> None:
        self._inicio = time.monotonic()
        quantidade = self.paralelismo if self._pendentes else 1
        self._linhas_vivas = quantidade
        for n in range(quantidade):
            linha = threading.Thread(target=self._laco, name=f"aeroraw-lote-{n}", daemon=True)
            self._linhas.append(linha)
            linha.start()

    def remover(self, chave: str) -> bool:
        """Tira da fila uma foto que ainda não começou."""
        with self._condicao:
            for i, item in enumerate(self._pendentes):
                if item.pedido.chave == chave:
                    del self._pendentes[i]
                    self._resumo = replace(self._resumo, total=self._resumo.total - 1)
                    self._condicao.notify_all()
                    return True
        return False

    def cancelar(self) -> None:
        """Cancela o lote: nada novo começa e o que está em curso para no próximo ponto seguro."""
        with self._emissao:
            with self._condicao:
                if self._cancelado or self.terminado:
                    return
                self._cancelado = True
                fora, self._pendentes = self._pendentes, []
                self._resumo = replace(self._resumo, nao_iniciadas=self._resumo.nao_iniciadas + len(fora))
                ativos = dict(self._ativos)
                self._condicao.notify_all()
            for item in fora:
                self._emitir(Evento("nao_iniciado", item.pedido.chave))
        for processo in ativos.values():
            processo.pedir_cancelamento()
        self._temporizador = threading.Timer(PRAZO_CANCELAMENTO_S, self._forcar, args=(ativos,))
        self._temporizador.daemon = True
        self._temporizador.start()

    def _forcar(self, alvos: dict[_Item, ProcessoTrabalho]) -> None:
        with self._condicao:
            presos = [p for item, p in alvos.items() if self._ativos.get(item) is p]
        for processo in presos:
            log.warning("Cancelamento sem resposta em %.0f s: encerrando o processo", PRAZO_CANCELAMENTO_S)
            processo.interromper()

    def parar(self, espera_s: float = 15.0) -> None:
        """Encerramento do programa: para tudo, sem novos eventos, e não deixa parciais."""
        with self._condicao:
            self._parando = self._cancelado = True
            self._pendentes = []
            processos = list(self._processos)
            # a lista de PIDs é a do próprio ProcessoTrabalho: um filho que ainda vai nascer entra nela
            destinos = [(i.destino, p.pids) for i, p in self._ativos.items()]
            self._condicao.notify_all()
        if self._temporizador is not None:
            self._temporizador.cancel()
        for processo in processos:
            processo.pedir_cancelamento()
        agora = time.monotonic()
        gentil, limite = agora + _PRAZO_FECHAMENTO_S, agora + espera_s
        while any(t.is_alive() for t in self._linhas) and time.monotonic() < limite:
            if time.monotonic() > gentil:
                with self._condicao:
                    processos = list(self._processos)
                for processo in processos:
                    processo.interromper()
            for linha in self._linhas:
                linha.join(timeout=0.05)
        for destino, pids in destinos:
            limpar_parciais(destino, pids, insistir_s=_INSISTIR_LIMPEZA_S)
        self.terminado = True

    def esperar(self, limite_s: float | None = None) -> bool:
        """Bloqueia até a fila terminar (ferramentas e testes; nunca na linha da interface)."""
        fim = None if limite_s is None else time.monotonic() + limite_s
        for linha in self._linhas:
            linha.join(None if fim is None else max(0.0, fim - time.monotonic()))
        return not any(t.is_alive() for t in self._linhas)

    # ------------------------------------------------------------------ execução
    def _emitir(self, evento: Evento) -> None:
        if self._parando:
            return
        with self._emissao:
            try:
                self._ao_evento(evento)
            except Exception:  # um erro de quem escuta não derruba a fila
                log.exception("Falha ao tratar o evento %s", evento.tipo)

    def _proximo(self) -> _Item | None:
        """Primeiro item que pode começar agora (chamar com a condição travada)."""
        if any(i.sozinho for i in self._ativos):
            return None
        em_uso = {chave_de_caminho(i.destino) for i in self._ativos}
        for indice, item in enumerate(self._pendentes):
            if chave_de_caminho(item.destino) in em_uso:
                continue  # espera quem está gravando esse nome; outra foto pode passar à frente
            if self._ativos:
                comprometida = sum(i.estimativa for i in self._ativos)
                if item.sozinho or item.estimativa + comprometida + _RESERVA_MEMORIA > self._memoria_livre():
                    return None  # mantém a ordem: não fura a fila com uma foto menor
            del self._pendentes[indice]
            return item
        return None

    def _laco(self) -> None:
        try:
            while True:
                with self._condicao:
                    item = self._proximo()
                    while item is None:
                        # Sem pendentes não há mais o que fazer; uma repetição por falta de memória
                        # é atendida pela própria linha que a recolocou na fila.
                        if self._cancelado or not self._pendentes:
                            return
                        self._condicao.wait(0.5)
                        item = self._proximo()
                    processo = ProcessoTrabalho()
                    if self._ativos:
                        for outro in (*self._ativos, item):
                            outro.acompanhado = True
                    self._ativos[item] = processo
                    self._processos.add(processo)
                    self.pico_simultaneo = max(self.pico_simultaneo, len(self._ativos))
                    if self._cancelado:
                        processo.pedir_cancelamento()
                try:
                    self._converter(item, processo)
                finally:
                    with self._condicao:
                        self._ativos.pop(item, None)
                        self._processos.discard(processo)
                        self._condicao.notify_all()
        finally:
            self._linha_terminou()

    def _linha_terminou(self) -> None:
        with self._condicao:
            self._linhas_vivas -= 1
            ultima = self._linhas_vivas == 0
        if not ultima:
            return
        if self._temporizador is not None:
            self._temporizador.cancel()
        self.terminado = True
        self._resumo = replace(self._resumo, tempo_s=time.monotonic() - self._inicio)
        self._emitir(Evento("fim", resumo=self._resumo))

    def _opcoes_do_item(self, item: _Item) -> OpcoesGravacao:
        if self._og.duplicados is not PoliticaDuplicados.SUBSTITUIR:
            return self._og
        chave = chave_de_caminho(item.destino)
        with self._condicao:
            autorizado = chave in self._substituiveis and chave not in self._publicados
        return self._og if autorizado else replace(self._og, duplicados=PoliticaDuplicados.RENOMEAR)

    def _converter(self, item: _Item, processo: ProcessoTrabalho) -> None:
        chave, cr2 = item.pedido.chave, item.pedido.cr2
        opcoes = self._opcoes_do_item(item)
        self._emitir(Evento("iniciou", chave))
        saida: SaidaConversao | None = None
        erro: ErroAeroRAW | None = None
        try:
            saida = processo.executar(
                self._funcao, cr2, self._orv, opcoes, self.nucleos, tempo_limite=self._tempo_limite,
                ao_progredir=lambda etapa, f: self._emitir(Evento("progresso", chave, etapa, f)))
        except ErroAeroRAW as e:
            erro = e
        except Exception as e:  # nunca derruba a linha de execução
            log.exception("Falha ao converter %s", cr2)
            erro = FalhaInesperada(detalhe=f"{type(e).__name__}: {e}")
        finally:
            processo.encerrar()

        if erro is not None:  # o processo caiu, passou do tempo ou foi encerrado
            limpar_parciais(item.destino, processo.pids, insistir_s=_INSISTIR_LIMPEZA_S)
            if self._parando:
                return
            if self._cancelado:
                erro = ConversaoCancelada(detalhe=f"processo encerrado: {erro.detalhe}")
            saida = self._relatar(cr2, erro, opcoes)
        if self._parando:
            return

        if self._repetir_por_memoria(item, saida):
            self._emitir(Evento("reenfileirado", chave))
            return
        self._contabilizar(item, saida, erro)
        if saida is not None:
            historico.registrar(saida.relatorio, saida.caminho_relatorio)
        self._emitir(Evento("terminou", chave, saida=saida, erro=erro))

    def _relatar(self, cr2: str, erro: ErroAeroRAW, opcoes: OpcoesGravacao) -> SaidaConversao | None:
        processo = ProcessoTrabalho()
        with self._condicao:
            self._processos.add(processo)
        try:
            return processo.executar(relatar_falha, cr2, erro.para_dict(), self._orv, opcoes, tempo_limite=120)
        except Exception:
            log.exception("Não foi possível gerar o relatório da falha de %s", cr2)
            return None
        finally:
            processo.encerrar()
            with self._condicao:
                self._processos.discard(processo)

    def _repetir_por_memoria(self, item: _Item, saida: SaidaConversao | None) -> bool:
        """Faltou memória com conversões simultâneas: tenta de novo, uma única vez, sozinha."""
        if saida is None or saida.erro is None or saida.erro["codigo"] != MemoriaInsuficiente.codigo:
            return False
        with self._condicao:
            if item.sozinho or not item.acompanhado or self._cancelado:
                return False
            item.sozinho, item.acompanhado = True, False
            self._pendentes.insert(0, item)
        return True

    def _contabilizar(self, item: _Item, saida: SaidaConversao | None, erro: ErroAeroRAW | None) -> None:
        if saida is not None:
            resultado = saida.relatorio["resultado"]
        else:
            resultado = "cancelado" if isinstance(erro, ConversaoCancelada) else "falha"
        campo = {"aprovado": "convertidas", "pulado": "puladas", "cancelado": "canceladas"}.get(resultado, "falhas")
        with self._condicao:
            self._resumo = replace(self._resumo, **{campo: getattr(self._resumo, campo) + 1})
            if saida is not None and saida.resultado is not None:
                self._publicados.add(chave_de_caminho(saida.resultado.caminho_png))
