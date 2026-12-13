"""Janela "Avaliação por IA" (D-47). Decisões e textos em ``ia_na_tela``; o trabalho em ``jobs/avaliacao``.

- Recebe as fotos selecionadas. Fica por cima da janela principal: enquanto está aberta não há conversão
  nem triagem disputando memória.
- Canal próprio, uma foto por vez. Cancelar (ou fechar) descarta o canal e o processo dele, e a conexão
  com o servidor local fecha junto.
- Tudo o que vem do modelo é dado de fora: sempre texto puro.
- A janela não abre CR2 nem carrega o OpenCV ou o cliente de rede.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import settings
from ..core.errors import ErroAeroRAW
from ..ia import endereco
from ..ia.prompt import CRITERIOS
from ..ia.resultado import Avaliacao
from ..jobs.avaliacao import (
    OpcoesIA,
    FotoAvaliada,
    avaliacoes_salvas,
    avaliar_e_guardar,
    comparar_avaliacoes,
    listar_modelos,
    ordem_da_comparacao,
)
from . import ia_na_tela as tela
from .aero.pecas import ListaSuspensa, RotuloElidido
from .auxiliares import JanelaAuxiliar
from .executor import Canal

log = logging.getLogger("aeroraw.interface")

LIMITE_AVALIACAO_S = 1800.0
_LIMITE_BUSCA_S = 90.0


def _texto(fraco: bool = False, secao: bool = False) -> QLabel:
    """Rótulo de texto puro, que quebra linha e pode ser copiado."""
    r = QLabel()
    r.setTextFormat(Qt.TextFormat.PlainText)
    r.setWordWrap(True)
    r.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if fraco:
        r.setProperty("fraco", True)
    if secao:
        r.setProperty("secao", True)
    return r


def _tabela(colunas: tuple[str, ...], nome: str) -> QTableWidget:
    t = QTableWidget(0, len(colunas))
    t.setHorizontalHeaderLabels(colunas)
    t.setAccessibleName(nome)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setShowGrid(False)
    t.setTabKeyNavigation(False)
    t.verticalHeader().hide()
    cabecalho = t.horizontalHeader()
    cabecalho.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    cabecalho.setHighlightSections(False)
    return t


class DialogoComparacaoIA(JanelaAuxiliar):
    def __init__(self, texto: str, fotos: list[tuple[str, Avaliacao]], parent: QWidget | None = None) -> None:
        super().__init__("Comparação das fotos", parent)
        self.cabecalho("avaliar", "Comparação das fotos", "Texto escrito pelo modelo a partir das avaliações. "
                                                          "Os números são os da lista abaixo, pela nota.")
        # o modelo chama as fotos pelo número: sem esta legenda, "a foto 1" não diria qual é
        self.legenda = _texto(fraco=True)
        self.legenda.setText("\n".join(f"{n}. {nome}: {tela.nota_por_extenso(a.nota_geral)}"
                                       for n, (nome, a) in enumerate(fotos, 1)))
        self.corpo.addWidget(self.legenda)
        area = QScrollArea()
        area.setWidgetResizable(True)
        self.texto = _texto()
        self.texto.setText(texto)
        self.texto.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.texto.setContentsMargins(8, 6, 8, 6)
        area.setWidget(self.texto)
        area.viewport().setAutoFillBackground(False)
        self.corpo.addWidget(area, 1)
        self.botao("Fechar", self.accept, principal=True).setFocus()
        self.tamanho_inicial(620, 460)


class DialogoIA(JanelaAuxiliar):
    def __init__(self, caminhos: list[str], config: settings.Configuracoes, perguntar: Callable[..., bool],
                 parent: QWidget | None = None, canal: Canal | None = None) -> None:
        super().__init__("Avaliação por IA", parent, maximizavel=True)
        self.caminhos, self.config, self._perguntar = list(caminhos), config, perguntar
        self.avaliacoes: list[Avaliacao | None] = [None] * len(caminhos)
        self.falhas: list[str] = [""] * len(caminhos)
        self.medidos: list[float] = []
        self.canal = canal or self._novo_canal()
        self._rodada = 0
        self._fila: list[int] = []
        self._em_curso: str | None = None  # None, "salvas", "modelos", "avaliar" ou "comparar"
        self._foto = -1                    # a que está sendo avaliada
        self._total = self._feitas = self._nao_guardadas = 0
        self._inicio = 0.0
        self._pronto = False               # há um modelo utilizável
        self.comparacao: DialogoComparacaoIA | None = None

        n = len(caminhos)
        self.cabecalho("avaliar", "Avaliação por IA",
                       f"{n} {'foto selecionada' if n == 1 else 'fotos selecionadas'}. A IA roda neste computador; "
                       "nada vai para a internet.")
        self._montar_opcoes()
        self._montar_resultados()

        self.estado = RotuloElidido(linhas=2)
        self.barra = QProgressBar()
        self.barra.setTextVisible(False)
        self.barra.setAccessibleName("Andamento da avaliação")
        self.barra.hide()
        self.corpo.addWidget(self.estado)
        self.corpo.addWidget(self.barra)

        self.botao_comparar = self.botao("Comparar em texto", self.comparar, a_esquerda=True,
                                         dica="Pede ao modelo um comentário comparando as fotos já avaliadas")
        self.botao_repetir = self.botao("Avaliar de novo", self.avaliar_de_novo, a_esquerda=True,
                                        dica="Refaz a avaliação das fotos marcadas na tabela")
        self.botao_cancelar = self.botao("Cancelar", self.cancelar)
        self.botao_avaliar = self.botao("Avaliar", self.avaliar)
        self.botao_fechar = self.botao("Fechar", self.reject, principal=True)
        self.botao_fechar.setFocus()

        self._relogio = QTimer(self)
        self._relogio.setInterval(1000)
        self._relogio.timeout.connect(self._mostrar_andamento)
        self._preencher_tabela()
        self._atualizar()
        self.tamanho_inicial(1040, 700)
        self._carregar_salvas()

    # ================================================================ construção
    def _montar_opcoes(self) -> None:
        self.ligada = QCheckBox("Usar a IA deste computador")
        self.ligada.setChecked(self.config.ia_ativada)
        self.ligada.toggled.connect(self._ligar)
        self.corpo.addWidget(self.ligada)

        self.opcoes = QWidget()
        h = QHBoxLayout(self.opcoes)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.modelo = ListaSuspensa()
        self.modelo.setMinimumContentsLength(14)
        self.finalidade = ListaSuspensa()
        self.finalidade.setMinimumContentsLength(11)
        for chave, nome in tela.FINALIDADES:
            self.finalidade.addItem(nome, chave)
        self.servidor = QLineEdit(self.config.ia_endereco)
        self.servidor.setMaxLength(200)
        self.servidor.setMinimumWidth(150)
        self.servidor.setToolTip("Endereço do programa de IA. Só este computador é aceito. O Ollama usa "
                                 f"{endereco.PADRAO}.")
        self.servidor.editingFinished.connect(self._mudou_o_endereco)
        self.procurar = self._botao_solto("Procurar de novo", self.buscar_modelos)
        for rotulo, campo, peso in (("&Modelo", self.modelo, 2), ("&Finalidade", self.finalidade, 1),
                                    ("&Servidor", self.servidor, 2)):
            r = QLabel(rotulo)
            r.setBuddy(campo)
            h.addWidget(r)
            h.addWidget(campo, peso)
        h.addWidget(self.procurar)
        self.modelo.activated.connect(lambda _: setattr(self.config, "ia_modelo", self.modelo.currentData() or ""))
        self.corpo.addWidget(self.opcoes)

    def _botao_solto(self, texto: str, acao) -> QWidget:
        b = QPushButton(texto)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False: acao())
        return b

    def _montar_resultados(self) -> None:
        esquerda = QWidget()
        v = QVBoxLayout(esquerda)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        filtros = QHBoxLayout()
        self.ordem, self.minimo = ListaSuspensa(), ListaSuspensa()
        self.ordem.setAccessibleName("Ordem das fotos")
        self.minimo.setAccessibleName("Filtro pela nota")
        for caixa, opcoes in ((self.ordem, tela.ORDENS), (self.minimo, tela.MINIMOS)):
            for chave, nome in opcoes:
                caixa.addItem(nome, chave)
            caixa.currentIndexChanged.connect(lambda _: self._preencher_tabela())
            filtros.addWidget(caixa, 1)
        v.addLayout(filtros)
        self.tabela = _tabela(("Foto", "Nota"), "Fotos e notas")
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        cabecalho = self.tabela.horizontalHeader()
        cabecalho.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        cabecalho.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tabela.itemSelectionChanged.connect(self._mostrar_detalhe)
        self.tabela.itemSelectionChanged.connect(self._atualizar)
        v.addWidget(self.tabela, 1)

        painel = QWidget()
        painel.setObjectName("rolagem")
        d = QVBoxLayout(painel)
        d.setContentsMargins(8, 4, 8, 4)
        d.setSpacing(5)
        self.instrucoes = _texto()
        d.addWidget(self.instrucoes)
        self.titulo_foto = _texto(secao=True)
        self.resumo = _texto()
        self.intencao = _texto(fraco=True)
        for peca in (self.titulo_foto, self.resumo, self.intencao):
            d.addWidget(peca)
        # grade de rótulos, e não uma tabela: o texto quebra sozinho em qualquer largura
        self.criterios = QWidget()
        self.criterios.setAccessibleName("Notas por critério")
        grade = QGridLayout(self.criterios)
        grade.setContentsMargins(0, 4, 0, 4)
        grade.setHorizontalSpacing(10)
        grade.setVerticalSpacing(6)
        for coluna, nome in enumerate(("Critério", "Nota", "Observação")):
            cabeca = _texto(fraco=True)
            cabeca.setText(nome)
            grade.addWidget(cabeca, 0, coluna)
        self.celulas = [(_texto(), _texto(secao=True), _texto()) for _ in CRITERIOS]
        for linha, celulas in enumerate(self.celulas, 1):
            for coluna, celula in enumerate(celulas):
                grade.addWidget(celula, linha, coluna, Qt.AlignmentFlag.AlignTop)
        grade.setColumnStretch(0, 2)
        grade.setColumnStretch(2, 5)
        d.addWidget(self.criterios)
        self.partes: dict[str, QLabel] = {}
        self._titulos: list[QLabel] = []
        for chave, nome in (("ponto_forte", "Ponto forte"), ("limitacao", "O que mais limita"),
                            ("melhoria", "Uma melhoria prática"), ("confianca", "Confiança")):
            titulo = _texto(secao=True)
            titulo.setText(nome)
            self._titulos.append(titulo)
            self.partes[chave] = _texto()
            d.addWidget(titulo)
            d.addWidget(self.partes[chave])
        self.origem = _texto(fraco=True)
        d.addWidget(self.origem)
        d.addStretch(1)
        self.detalhe = QScrollArea()
        self.detalhe.setWidgetResizable(True)
        self.detalhe.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.detalhe.setWidget(painel)
        self.detalhe.viewport().setAutoFillBackground(False)
        quadro = QFrame()
        quadro.setObjectName("painel")
        q = QVBoxLayout(quadro)
        q.setContentsMargins(1, 1, 1, 1)
        q.addWidget(self.detalhe)

        self.divisor = QSplitter(Qt.Orientation.Horizontal)
        self.divisor.addWidget(esquerda)
        self.divisor.addWidget(quadro)
        self.divisor.setStretchFactor(1, 1)
        self.divisor.setSizes([330, 640])
        self.divisor.setChildrenCollapsible(False)
        self.divisor.setMinimumHeight(180)
        self.corpo.addWidget(self.divisor, 1)

    # ================================================================ estado
    def opcoes_ia(self) -> OpcoesIA:
        return OpcoesIA(ativada=self.ligada.isChecked(), endereco=self.config.ia_endereco,
                        modelo=self.modelo.currentData() or "", finalidade=self.finalidade.currentData())

    def pendentes(self) -> list[int]:
        return [i for i, a in enumerate(self.avaliacoes) if a is None]

    def marcadas(self) -> list[int]:
        linhas = sorted(i.row() for i in self.tabela.selectionModel().selectedRows())
        return [self.tabela.item(n, 0).data(Qt.ItemDataRole.UserRole) for n in linhas]

    @property
    def avaliando(self) -> bool:
        return self._em_curso in ("avaliar", "comparar")

    def _atualizar(self) -> None:
        if not hasattr(self, "botao_fechar"):
            return
        ligada, ocupado = self.ligada.isChecked(), self.avaliando
        self.ligada.setEnabled(not ocupado)
        self.opcoes.setVisible(ligada)
        self.opcoes.setEnabled(not ocupado)
        self.modelo.setEnabled(self._pronto)
        if not ligada:
            self.instrucoes.setText(tela.APRESENTACAO)
        self.instrucoes.setVisible(not ligada or (not self._pronto and bool(self.instrucoes.text())
                                                  and self._em_curso != "modelos"))
        pode = ligada and self._pronto and self._em_curso is None
        pendentes = len(self.pendentes())
        total = pendentes or len(self.avaliacoes)
        self.botao_avaliar.setText(f"Avaliar {total} {'foto' if total == 1 else 'fotos'}" if pendentes else "Avaliar")
        self.botao_avaliar.setEnabled(pode and pendentes > 0)
        self.botao_avaliar.setVisible(not ocupado)
        self.botao_cancelar.setVisible(ocupado)
        marcadas = self.marcadas()
        self.botao_repetir.setEnabled(pode and any(self.avaliacoes[i] is not None for i in marcadas))
        self.botao_comparar.setEnabled(pode and sum(a is not None for a in self.avaliacoes) >= 2)

    def _informar(self, texto: str, tipo: str | None = None) -> None:
        self.estado.setText(texto)
        self.estado.setProperty("situacao", tipo)
        self.estado.style().unpolish(self.estado)
        self.estado.style().polish(self.estado)

    def _orientar(self) -> None:
        """Na espera: quanto vai levar o que falta."""
        pendentes = len(self.pendentes())
        if self.ligada.isChecked() and self._pronto and pendentes:
            self._informar("A avaliar " + tela.previsao(pendentes, self.medidos))
        else:
            self._informar("")

    # ================================================================ tabela e detalhe
    def _preencher_tabela(self) -> None:
        marcadas = set(self.marcadas()) if self.tabela.rowCount() else set()
        notas = [a.nota_geral if a else None for a in self.avaliacoes]
        indices = tela.linhas_visiveis(notas, self.ordem.currentData(), self.minimo.currentData())
        self.tabela.blockSignals(True)
        self.tabela.clearSelection()
        self.tabela.setRowCount(len(indices))
        for linha, i in enumerate(indices):
            nome = QTableWidgetItem(Path(self.caminhos[i]).name)
            nome.setData(Qt.ItemDataRole.UserRole, i)
            nome.setToolTip(self.caminhos[i])
            if self.avaliacoes[i] is not None:
                nota = tela.nota_por_extenso(notas[i])
            elif self.falhas[i]:
                nota = "falhou"
            else:
                nota = "avaliando…" if i == self._foto and self._em_curso == "avaliar" else "—"
            self.tabela.setItem(linha, 0, nome)
            self.tabela.setItem(linha, 1, QTableWidgetItem(nota))
        modo = self.tabela.selectionMode()
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for linha, i in enumerate(indices):
            if i in marcadas:
                self.tabela.selectRow(linha)
        self.tabela.setSelectionMode(modo)
        self.tabela.blockSignals(False)
        if indices and not self.marcadas():
            self.tabela.selectRow(0)
        self._mostrar_detalhe()
        self._atualizar()

    def _mostrar_detalhe(self) -> None:
        marcadas = self.marcadas()
        linha = self.tabela.currentRow()
        atual = self.tabela.item(linha, 0).data(Qt.ItemDataRole.UserRole) if linha >= 0 else None
        i = atual if atual in marcadas else (marcadas[0] if marcadas else None)
        a = self.avaliacoes[i] if i is not None else None
        for peca in (self.resumo, self.intencao, self.criterios, self.origem, *self._titulos, *self.partes.values()):
            peca.setVisible(a is not None)
        if i is None:
            self.titulo_foto.setText("Nenhuma foto neste filtro.")
            return
        nome = Path(self.caminhos[i]).name
        if a is None:
            self.titulo_foto.setText(f"{nome}: {self.falhas[i] or 'ainda sem avaliação.'}")
            return
        self.titulo_foto.setText(f"{nome}   ·   Nota geral {tela.nota_por_extenso(a.nota_geral)} de 10")
        self.resumo.setText(f"{a.genero} — {a.assunto}")
        self.intencao.setText(f"Intenção: {a.intencao}"
                              + (f"\nFinalidade presumida: {a.finalidade_presumida}" if a.finalidade_presumida else ""))
        for (nome_c, nota, obs), c in zip(self.celulas, a.criterios):
            nome_c.setText(f"{c.nome} ({c.peso}%)")
            nota.setText("não se aplica" if c.nota is None else tela.nota_por_extenso(c.nota))
            obs.setText(c.justificativa)
        for chave in ("ponto_forte", "limitacao", "melhoria"):
            self.partes[chave].setText(getattr(a, chave))
        self.partes["confianca"].setText(f"{a.confianca.capitalize()}. {a.confianca_explicacao}".strip())
        self.origem.setText(tela.procedencia(a))

    # ================================================================ trabalho
    def _novo_canal(self) -> Canal:
        return Canal("ia", ocioso_s=5.0, parent=self)

    def _enviar(self, tipo: str, funcao, *args, limite: float, ao_terminar) -> None:
        self._em_curso = tipo
        rodada = self._rodada

        def terminou(resultado, erro):
            if rodada == self._rodada:  # cancelada: o que chegar depois não interessa
                ao_terminar(resultado, erro)

        self.canal.enviar(funcao, *args, tempo_limite=limite, ao_terminar=terminou)

    def _carregar_salvas(self) -> None:
        """Avaliações guardadas destas fotos. Não usa a rede, ligada ou não."""
        if not self.caminhos:
            return
        self._informar("Lendo as avaliações já guardadas…")
        self._enviar("salvas", avaliacoes_salvas, self.caminhos, limite=60.0 + 2.0 * len(self.caminhos),
                     ao_terminar=self._recebeu_salvas)
        self._atualizar()

    def _recebeu_salvas(self, salvas: list | None, erro: ErroAeroRAW | None) -> None:
        self._em_curso = None
        if erro is not None:
            log.warning("Avaliações guardadas não lidas: %s: %s", erro.codigo, erro.detalhe)
        else:
            self.avaliacoes = list(salvas)
        self._informar("")
        self._preencher_tabela()
        if self.ligada.isChecked():
            self.buscar_modelos()

    def _ligar(self, sim: bool) -> None:
        self.config.ia_ativada = sim
        self._pronto = False
        if self._em_curso == "modelos":
            self._descartar_canal()
        self.instrucoes.setText("")
        self._informar("")
        if sim and self._em_curso is None:
            self.buscar_modelos()
        self._atualizar()

    def _mudou_o_endereco(self) -> None:
        texto = self.servidor.text().strip()
        if texto == self.config.ia_endereco:
            return
        if not endereco.valido(texto):
            self.servidor.setText(self.config.ia_endereco)
            self._informar("Só é aceito um endereço deste computador, como " + endereco.PADRAO + ".", "erro")
            return
        self.config.ia_endereco = texto
        self.buscar_modelos()

    def buscar_modelos(self) -> None:
        if not self.ligada.isChecked() or self.avaliando or self._em_curso == "salvas":
            return
        if self._em_curso == "modelos":
            self._descartar_canal()
        self._pronto = False
        self.modelo.clear()
        self._informar("Procurando o programa de IA neste computador…")
        self._enviar("modelos", listar_modelos, self.opcoes_ia(), limite=_LIMITE_BUSCA_S,
                     ao_terminar=self._recebeu_modelos)
        self._atualizar()

    def _recebeu_modelos(self, resposta: dict | None, erro: ErroAeroRAW | None) -> None:
        self._em_curso = None
        if erro is not None:
            log.info("IA local: %s: %s", erro.codigo, erro.detalhe)
            self.instrucoes.setText(tela.COMO_INSTALAR)
            self._informar(erro.mensagem, "aviso")
            self._atualizar()
            return
        usaveis = [m.nome for m in resposta["modelos"] if m.utilizavel]
        for nome in usaveis:
            self.modelo.addItem(nome, nome)
        self._pronto = bool(usaveis)
        if usaveis:
            self.modelo.setCurrentIndex(max(0, self.modelo.findData(self.config.ia_modelo)))
            self.config.ia_modelo = self.modelo.currentData()
            self.instrucoes.setText("")
            self._orientar()
        else:
            self.instrucoes.setText(tela.SEM_MODELO + tela.COMO_INSTALAR)
            self._informar("Nenhum modelo que possa ser usado.", "aviso")
        self._atualizar()

    def avaliar(self) -> None:
        """Avalia as fotos que ainda não têm avaliação."""
        self._iniciar(self.pendentes())

    def avaliar_de_novo(self) -> None:
        self._iniciar([i for i in self.marcadas() if self.avaliacoes[i] is not None])

    def _iniciar(self, fotos: list[int]) -> None:
        if not fotos or not self._pronto or self._em_curso is not None:
            return
        if len(fotos) > tela.CONFIRMAR_ACIMA_DE and not self._perguntar(
                f"Avaliar {len(fotos)} fotos?",
                tela.previsao(len(fotos), self.medidos) + " Dá para cancelar; as já avaliadas ficam guardadas.",
                "Avaliar"):
            return
        self._fila, self._total, self._feitas, self._nao_guardadas = list(fotos), len(fotos), 0, 0
        for i in fotos:
            self.falhas[i] = ""
        self._relogio.start()
        self._proxima()

    def _proxima(self) -> None:
        if not self._fila:
            self._encerrar_avaliacao()
            return
        self._foto = self._fila.pop(0)
        self._inicio = time.monotonic()
        self._enviar("avaliar", avaliar_e_guardar, self.caminhos[self._foto], self.opcoes_ia(),
                     limite=LIMITE_AVALIACAO_S, ao_terminar=self._avaliou)
        self.barra.show()
        self.barra.setRange(0, self._total if self._total > 1 else 0)  # uma foto: sem fração conhecida
        self.barra.setValue(self._feitas)
        self._preencher_tabela()
        self._mostrar_andamento()

    def _mostrar_andamento(self) -> None:
        if self._em_curso == "avaliar":
            nome = Path(self.caminhos[self._foto]).name
            qual = f"Foto {self._feitas + 1} de {self._total}: " if self._total > 1 else ""
            self._informar(f"{qual}avaliando {nome}… {tela.duracao(time.monotonic() - self._inicio)}. "
                           "Sem placa de vídeo, cada foto leva alguns minutos.")
        elif self._em_curso == "comparar":
            self._informar(f"Comparando as fotos… {tela.duracao(time.monotonic() - self._inicio)}.")

    def _avaliou(self, feita: FotoAvaliada | None, erro: ErroAeroRAW | None) -> None:
        i, self._em_curso = self._foto, None
        if erro is None:
            self.avaliacoes[i] = feita.avaliacao
            self.medidos.append(time.monotonic() - self._inicio)
            if feita.nao_guardada:  # o disco recusou o JSON: a avaliação vale, mas não reaparece depois (D-48)
                self._nao_guardadas += 1
                log.warning("Avaliação de %s não guardada: %s", Path(self.caminhos[i]).name, feita.nao_guardada)
        else:
            log.warning("Avaliação de %s: %s: %s", Path(self.caminhos[i]).name, erro.codigo, erro.detalhe)
            if erro.codigo in tela.ERROS_QUE_PARAM:
                self._fila = []
                self._encerrar_avaliacao(erro)
                return
            self.falhas[i] = tela.resumo_da_falha(erro)
        self._feitas += 1
        self._proxima()

    def _encerrar_avaliacao(self, erro: ErroAeroRAW | None = None) -> None:
        self._relogio.stop()
        self.barra.hide()
        self._foto = -1
        self._preencher_tabela()
        if erro is not None:
            self._informar(erro.mensagem, "erro")
            return
        falhas = sum(bool(f) for f in self.falhas)
        texto = f"Pronto: {self._total - falhas} de {self._total} {'foto avaliada' if self._total == 1 else 'fotos avaliadas'}."
        if self._nao_guardadas:
            texto += (" 1 avaliação não pôde ser guardada (disco cheio ou sem permissão): ela some ao fechar esta janela."
                      if self._nao_guardadas == 1 else
                      f" {self._nao_guardadas} avaliações não puderam ser guardadas (disco cheio ou sem permissão): "
                      "elas somem ao fechar esta janela.")
        self._informar(texto, "aviso" if falhas or self._nao_guardadas else "ok")

    def comparar(self) -> None:
        pares = [(Path(c).name, a) for c, a in zip(self.caminhos, self.avaliacoes) if a is not None]
        if len(pares) < 2 or not self._pronto or self._em_curso is not None:
            return
        self._inicio = time.monotonic()
        self._comparadas = ordem_da_comparacao(pares)
        self._enviar("comparar", comparar_avaliacoes, pares, self.opcoes_ia(), limite=LIMITE_AVALIACAO_S,
                     ao_terminar=self._comparou)
        self.barra.setRange(0, 0)
        self.barra.show()
        self._relogio.start()
        self._mostrar_andamento()
        self._atualizar()

    def _comparou(self, texto: str | None, erro: ErroAeroRAW | None) -> None:
        self._em_curso = None
        self._relogio.stop()
        self.barra.hide()
        self._atualizar()
        if erro is not None:
            self._informar(erro.mensagem, "erro")
            return
        self._informar("Comparação pronta.", "ok")
        self.comparacao = DialogoComparacaoIA(texto, self._comparadas, self)
        self.comparacao.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.comparacao.finished.connect(lambda _: setattr(self, "comparacao", None))
        self.comparacao.open()

    def _descartar_canal(self) -> None:
        """Encerra o processo de trabalho em curso (a conexão fecha junto) e prepara outro."""
        self._rodada += 1
        self._em_curso = None
        self.canal.cancelar()
        self.canal = self._novo_canal()

    def cancelar(self) -> None:
        if not self.avaliando:
            return
        self._descartar_canal()
        self._fila = []
        self._relogio.stop()
        self.barra.hide()
        self._foto = -1
        self._preencher_tabela()
        self._informar("Cancelado. As avaliações já feitas ficaram guardadas.", "aviso")

    # ================================================================ fechar
    def parar(self) -> None:
        self._rodada += 1
        self._relogio.stop()
        self.canal.cancelar()

    def reject(self) -> None:  # Esc, o X e "Fechar"
        if self.avaliando and not self._perguntar(
                "Parar a avaliação?", "A avaliação em andamento é cancelada. As já feitas ficam guardadas.", "Parar"):
            return
        super().reject()

    def done(self, codigo: int) -> None:
        self.parar()
        super().done(codigo)
