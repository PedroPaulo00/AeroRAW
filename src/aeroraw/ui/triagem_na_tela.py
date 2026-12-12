"""Triagem na tela (D-45): o que a janela decide a partir das medidas, e a fila de análise.

Nada aqui abre ou mede uma foto: as funções de decisão usam só ``triagem.resultado`` (leve) e a
análise roda num processo de trabalho próprio (``jobs/triagem.analisar_fotos``).

Regras:
- **Aprovada** é a foto que entra em "Converter aprovadas". A sugestão do programa só tira o que ele
  tem certeza de que está ruim (borrada ou de olhos fechados); o duvidoso fica, marcado para revisão.
- A marca feita pelo usuário vale mais que a sugestão e não muda com a sensibilidade.
- Em "Borradas" e "Olhos fechados" entram também os casos duvidosos: são os que pedem conferência.
"""
from __future__ import annotations

from PySide6.QtCore import QObject

from ..core.errors import ErroAeroRAW
from ..jobs.triagem import analisar_fotos
from ..triagem.resultado import Classificacao, Nitidez, Olhos
from .executor import Canal

TODAS, NITIDAS, BORRADAS, OLHOS_FECHADOS, APROVADAS = "todas", "nitidas", "borradas", "olhos", "aprovadas"
FILTROS = ((TODAS, "Todas"), (NITIDAS, "Nítidas"), (BORRADAS, "Borradas"), (OLHOS_FECHADOS, "Olhos fechados"),
           (APROVADAS, "Aprovadas"))
DICAS_DOS_FILTROS = {BORRADAS: "Inclui as duvidosas, marcadas como “Revisar foco”.",
                     OLHOS_FECHADOS: "Inclui os casos duvidosos, marcados como “revisar olhos”.",
                     APROVADAS: "As que têm a caixa marcada."}
SENSIBILIDADES = (("baixa", "Sensibilidade baixa"), ("media", "Sensibilidade média"),
                  ("alta", "Sensibilidade alta"))

_NITIDEZ = {Nitidez.NITIDA: ("Nítida", "ok"), Nitidez.BORRADA: ("Borrada", "erro"),
            Nitidez.INCERTA: ("Revisar foco", "aviso")}
_OLHOS = {Olhos.FECHADOS: ("olhos fechados", "erro"), Olhos.INCERTO: ("revisar olhos", "aviso")}
_NITIDEZ_POR_EXTENSO = {Nitidez.NITIDA: "nítida", Nitidez.BORRADA: "borrada", Nitidez.INCERTA: "duvidosa, revisar"}
_OLHOS_POR_EXTENSO = {Olhos.ABERTOS: "abertos", Olhos.FECHADOS: "fechados", Olhos.INCERTO: "duvidoso, revisar",
                      Olhos.NA: "não se aplica (nenhum rosto)"}


def sugestao(classe: Classificacao) -> bool:
    """O programa aprova a foto? Só reprova o que é certo: borrada ou olhos fechados."""
    return classe.nitidez is not Nitidez.BORRADA and classe.olhos is not Olhos.FECHADOS


def aprovada(classe: Classificacao | None, erro: ErroAeroRAW | None, escolha: bool | None, invalida: bool) -> bool:
    """Situação final da foto: arquivo inválido nunca; a marca do usuário; a sugestão.

    Sem análise não há aprovação. A que foi analisada e não pôde ser julgada (``erro``) fica
    aprovada: não há nada contra ela.
    """
    if invalida:
        return False
    if escolha is not None:
        return escolha
    if classe is not None:
        return sugestao(classe)
    return erro is not None


def grupos(classe: Classificacao | None, esta_aprovada: bool) -> frozenset[str]:
    """Filtros em que a foto aparece. Sem análise, só em "Todas" (e em "Aprovadas", se marcada)."""
    presentes = {TODAS}
    if classe is not None:
        presentes.add(NITIDAS if classe.nitidez is Nitidez.NITIDA else BORRADAS)
        if classe.olhos in (Olhos.FECHADOS, Olhos.INCERTO):
            presentes.add(OLHOS_FECHADOS)
    if esta_aprovada:
        presentes.add(APROVADAS)
    return frozenset(presentes)


def etiquetas(classe: Classificacao | None, erro: ErroAeroRAW | None) -> tuple[tuple[str, str], ...]:
    """Indicador discreto da lista: pares (texto, tipo). Olhos abertos e "sem rosto" não são ditos."""
    if classe is None:
        return (("Sem análise", "aviso"),) if erro is not None else ()
    if classe.nitidez is Nitidez.INCERTA and classe.olhos is Olhos.INCERTO:
        return (("Revisar foco e olhos", "aviso"),)  # as duas dúvidas num texto que cabe no item
    partes = [_NITIDEZ[classe.nitidez]]
    if classe.olhos in _OLHOS:
        texto, tipo = _OLHOS[classe.olhos]
        partes.append((texto, tipo))
    return tuple(partes)


def descricao(classe: Classificacao | None, erro: ErroAeroRAW | None, esta_aprovada: bool,
              escolha: bool | None) -> str:
    """Texto completo, para a prévia e para a dica do item. Vazio: a foto não entrou na triagem."""
    if classe is None and erro is None and escolha is None:
        return ""
    linhas = []
    if classe is not None:
        onde = "" if classe.fonte == "rosto" else ", medida na imagem inteira"
        linhas.append(f"Nitidez: {_NITIDEZ_POR_EXTENSO[classe.nitidez]} ({classe.nota} de 100{onde})")
        linhas.append(f"Olhos: {_OLHOS_POR_EXTENSO[classe.olhos]}")
    elif erro is not None:
        linhas.append(f"Não foi possível analisar: {erro.mensagem}")
    situacao = "Aprovada" if esta_aprovada else "Fora das aprovadas"
    linhas.append(situacao + (" (marcada por você)" if escolha is not None else ""))
    return "\n".join(linhas)


class FilaTriagem(QObject):
    """Envia as fotos ao processo de análise em grupos pequenos.

    Um grupo por vez: o andamento anda, o "Cancelar" vale de imediato (o grupo em curso termina
    sozinho e é descartado) e a leitura da lista e a prévia seguem no canal delas. O processo fica
    vivo entre os grupos, para não carregar os modelos de novo.

    ``ao_resultado([(chave, medidas, erro), ...])`` a cada grupo; ``ao_fim(erro)`` quando acaba
    (``erro`` só se nenhuma foto puder ser analisada). Nada é chamado depois de ``cancelar``.
    """

    GRUPO = 4

    def __init__(self, ao_resultado, ao_fim, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.canal = Canal("triagem", ocioso_s=5.0, parent=self)
        self._ao_resultado, self._ao_fim = ao_resultado, ao_fim
        self._pendentes: list[list[tuple[str, str]]] = []
        self._rodada = 0
        self.ativa = False
        self.feitas = self.total = 0

    def iniciar(self, fotos: list[tuple[str, str]]) -> None:
        """``fotos``: (chave, caminho)."""
        if self.ativa or not fotos:
            return
        self._pendentes = [fotos[i:i + self.GRUPO] for i in range(0, len(fotos), self.GRUPO)]
        self._pendentes.reverse()  # retirada pelo fim, sem deslocar a lista a cada grupo
        self._rodada += 1
        self.ativa, self.feitas, self.total = True, 0, len(fotos)
        self._proximo()

    def cancelar(self) -> None:
        self._rodada += 1
        self._pendentes = []
        self.ativa = False

    def parar(self) -> None:
        self.cancelar()
        self.canal.parar()

    def _proximo(self) -> None:
        if not self._pendentes:
            self._terminar(None)
            return
        grupo = self._pendentes.pop()
        self.canal.enviar(analisar_fotos, [caminho for _, caminho in grupo], tempo_limite=30.0 + 10.0 * len(grupo),
                          ao_terminar=lambda r, e, n=self._rodada, g=grupo: self._terminou(n, g, r, e))

    def _terminar(self, erro: ErroAeroRAW | None) -> None:
        self.ativa, self._pendentes = False, []
        self._ao_fim(erro)

    def _terminou(self, rodada: int, grupo: list[tuple[str, str]], resultados: list | None,
                  erro: ErroAeroRAW | None) -> None:
        if rodada != self._rodada:
            return  # cancelada: o que chegou depois não interessa
        if erro is not None:
            if erro.codigo == "modelo_indisponivel":
                self._terminar(erro)
                return
            if len(grupo) > 1:  # o processo caiu ou demorou demais: uma a uma, para achar a culpada
                self._pendentes.extend([foto] for foto in reversed(grupo))
                self._proximo()
                return
            saida = [(grupo[0][0], None, erro)]
        else:
            saida = [(chave, medidas, ErroAeroRAW.de_dict(falha) if falha is not None else None)
                     for (chave, _), (medidas, falha) in zip(grupo, resultados)]
        self.feitas += len(saida)
        self._ao_resultado(saida)
        if rodada == self._rodada and self.ativa:  # quem recebeu o resultado pode ter cancelado
            self._proximo()
