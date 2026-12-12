"""Janela principal.

Lista de fotos (arquivos e pastas, arrastar e soltar), prévia, informações, opções, conversão em
lote com progresso e cancelamento, triagem (borradas e olhos fechados), avaliação por IA local, comparação revelação × PNG,
relatório e histórico.

A janela nunca abre um CR2 diretamente: leitura e comparação passam pelos canais do ``executor``, a
triagem pelo canal dela (``triagem_na_tela``) e a conversão pela fila (``jobs/fila.py``), todos em processos de trabalho. Perguntas ao usuário
passam por ``self.perguntar`` e a abertura de pastas por ``self.abrir_pasta`` (substituíveis nos
testes).
"""
from __future__ import annotations

import logging
import os
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QIcon, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QLabel,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import settings
from ..config.modes import OpcoesGravacao, OpcoesRevelacao
from ..config.paths import pasta_dados
from ..core.errors import ErroAeroRAW
from ..core.gravacao import PoliticaDuplicados
from ..core.raw_decoder import TipoRaw
from ..jobs.fila import (
    LIMITE_ARQUIVOS_POR_IMPORTACAO,
    Evento,
    Lote,
    Pedido,
    Resumo,
    Varredura,
    chave_de_caminho,
    destinos_existentes,
    destinos_repetidos,
    listar_cr2,
)
from ..jobs.previa import (
    ImagemTela,
    ItemLista,
    comparar_revelacao_png,
    item_da_lista,
    itens_da_lista,
    previa_camera,
)
from ..jobs.tasks import SaidaConversao
from ..triagem.resultado import Classificacao, MedidasTriagem, Nitidez, Olhos, Sensibilidade, classificar
from .aero import vidro
from .aero.moldura import LADO, TOPO, Moldura
from .auxiliares import perguntar
from .dialogo_ia import DialogoIA
from .dialogos import DialogoComparacao, DialogoHistorico, DialogoRelatorio, DialogoSobre
from .executor import PRIORIDADE_ALTA, Canal
from .icones import icone
from .imagens import qimage
from .painel_opcoes import PainelOpcoes
from .partes import (
    ALTURA_DA_DOCA,
    LEGENDA_PREVIA,
    PAPEL_APROVADA,
    PAPEL_CHAVE,
    PAPEL_ETIQUETAS,
    PAPEL_FRACAO,
    PAPEL_SITUACAO,
    BarraAcoes,
    Doca,
    MenuPrincipal,
    PainelFotos,
    PainelPrevia,
    RealceDeSoltar,
    TelaVazia,
)
from .sistema import abrir_pasta
from .temas import TEMAS, aplicar_tema
from .triagem_na_tela import (
    APROVADAS,
    FILTROS,
    TODAS,
    FilaTriagem,
    aprovada,
    descricao,
    etiquetas,
    grupos,
)

__all__ = ["LEGENDA_PREVIA", "Foto", "JanelaPrincipal"]

log = logging.getLogger("aeroraw.interface")

LIMITE_CONVERSAO_S = 1800.0
LARGURA_ESTREITA = 930       # abaixo disto não cabem lista, prévia e opções lado a lado
LARGURA_MINIMA, ALTURA_MINIMA = 680, 560  # 680: cabe na metade de uma tela de 1366 pixels
_PREVIAS_EM_MEMORIA = 3
_ESCURO = "aero_escuro"
# Leitura da lista em grupos (Etapa 8): o ExifTool parte uma vez por grupo. O primeiro grupo é
# pequeno para as primeiras miniaturas aparecerem logo; os seguintes, maiores, mas não tanto que a
# prévia pedida pelo usuário (prioridade alta) espere muito pelo grupo em andamento.
_PRIMEIRO_GRUPO, _GRUPO = 4, 12


@dataclass
class Foto:
    caminho: str
    lista: ItemLista | None = None
    erro_leitura: ErroAeroRAW | None = None
    saida: SaidaConversao | None = None
    ocupacao: str = ""           # "Na fila" / "Gravando o PNG… 40%" / "Comparando…"
    nota: str = ""               # desfecho sem relatório (cancelada antes de começar, por exemplo)
    nota_tipo: str = "aviso"
    fracao: float | None = None  # andamento da conversão (0 a 1)
    # --- triagem ---
    medidas: MedidasTriagem | None = None
    classe: Classificacao | None = None   # as medidas lidas com a sensibilidade em uso
    erro_triagem: ErroAeroRAW | None = None
    escolha: bool | None = None  # aprovação marcada pelo usuário; None segue a sugestão


def _mb(n: int) -> str:
    return f"{n / 2**20:.1f} MB".replace(".", ",")


def _n(quantidade: int, um: str, varios: str) -> str:
    """Quantidade com o texto no número certo: "1 foto adicionada", "3 fotos adicionadas"."""
    return f"{quantidade} {um if quantidade == 1 else varios}"


def _duracao(segundos: float) -> str:
    if segundos < 60:
        return f"{segundos:.1f} s".replace(".", ",")
    minutos, resto = divmod(round(segundos), 60)
    return f"{minutos} min {resto:02d} s"


def _icone_de_foto(imagem: QImage) -> QIcon:
    """Mesma imagem no estado selecionado: sem isso o Qt tinge a miniatura e falseia as cores."""
    mapa = QPixmap.fromImage(imagem)
    resultado = QIcon()
    for modo in (QIcon.Mode.Normal, QIcon.Mode.Selected, QIcon.Mode.Active):
        resultado.addPixmap(mapa, modo)
    return resultado


class JanelaPrincipal(Moldura, QMainWindow):
    _evento_lote = Signal(int, object)  # (número do lote, Evento): traz os eventos para esta linha

    def __init__(self, config: settings.Configuracoes | None = None) -> None:
        config = config or settings.carregar()
        # Antes de criar qualquer componente: o Qt só dá a fonte do programa aos criados depois dela
        aplicar_tema(QApplication.instance(), config.tema)
        super().__init__()
        self.config = config
        self.fotos: dict[str, Foto] = {}
        self._previas: OrderedDict[str, QImage | None] = OrderedDict()
        self._previas_pedidas: set[str] = set()
        self._itens: dict[str, QListWidgetItem] = {}
        self.lote: Lote | None = None
        self.ultimo_resumo: Resumo | None = None
        self._numero_lote = 0
        self._concluidas = 0
        self._ativas: dict[str, tuple[str, float]] = {}  # chave -> (etapa, fração)
        self._do_lote: set[str] = set()
        self._comparando: str | None = None
        self._filtro = TODAS
        self._grupos: dict[str, set[str]] = {chave: set() for chave, _ in FILTROS}  # fotos de cada filtro
        self._com_triagem: set[str] = set()  # fotos com análise ou marca: enquanto houver, há filtros
        self._estreita: bool | None = None    # ainda não medida
        self._selo: str | None = None
        self._tema_claro = config.tema if config.tema != _ESCURO else "aero_claro"  # para onde o botão volta
        self.dialogo: QDialog | None = None   # diálogo aberto no momento
        self.perguntar = self._perguntar_padrao
        self.abrir_pasta = abrir_pasta
        self._evento_lote.connect(self._tratar_evento)
        self.leve = Canal("leve", parent=self)
        self.pesado = Canal("pesado", reciclar=True, parent=self)
        self.triagem = FilaTriagem(self._recebeu_triagem, self._terminou_triagem, parent=self)

        self.setWindowTitle("AeroRAW Converter")
        self.setWindowIcon(icone("app"))
        self.setAcceptDrops(True)
        self.iniciar_moldura(config.vidro, simplificado=config.tema == "simplificado")
        self.setMinimumSize(LARGURA_MINIMA, ALTURA_MINIMA)
        # 1180 de largura útil, ou o que couber na tela (notebooks de 1366 × 768)
        tela = self.screen().availableGeometry()
        self.resize(min(1180 + 2 * LADO, tela.width()), min(700 + TOPO + ALTURA_DA_DOCA, tela.height()))
        self._montar()
        self._adaptar()
        self.vidro_mudou()
        self.vazia.fotos.setFocus()  # Espaço já abre a escolha de fotos
        self._atualizar_icones()
        self.opcoes.alterado.connect(self._mudaram_as_opcoes)
        self._mudaram_as_opcoes()
        self._atualizar()

    # ================================================================ construção
    def _montar(self) -> None:
        fundo = QWidget()
        fundo.setObjectName("fundo")
        self.setCentralWidget(fundo)
        raiz = QVBoxLayout(fundo)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)

        self.barra = BarraAcoes()
        self.botao_adicionar, self.botao_adicionar_pasta = self.barra.fotos, self.barra.pasta
        self.botao_remover, self.botao_comparar = self.barra.remover, self.barra.comparar
        self.botao_relatorio, self.botao_destino = self.barra.relatorio, self.barra.destino
        self.botao_historico, self.botao_opcoes = self.barra.historico, self.barra.opcoes
        raiz.addWidget(self.barra)

        # Centro: o convite inicial ou as fotos (lista e prévia). Ao lado, as opções.
        self.vazia = TelaVazia()
        self.painel_fotos, self.painel_previa = PainelFotos(), PainelPrevia()
        self.lista = self.painel_fotos.lista
        self.visor, self.campos = self.painel_previa.visor, self.painel_previa.campos
        self.botao_analisar, self.filtro = self.painel_fotos.analisar, self.painel_fotos.filtro
        self.botao_avaliar = self.painel_fotos.avaliar
        self.sensibilidade = self.painel_fotos.sensibilidade
        self.botao_aprovadas = self.painel_fotos.converter_aprovadas
        self.sensibilidade.setCurrentIndex(self.sensibilidade.findData(self.config.sensibilidade))
        self.sensibilidade.currentIndexChanged.connect(lambda _: self._mudou_a_sensibilidade())
        self.filtro.currentIndexChanged.connect(lambda _: self._filtrar(self.filtro.currentData()))
        self.lista.itemDelegate().alternar.connect(lambda linha: self._aprovar([linha]))
        self.lista.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu_da_lista)
        self.lista.espaco.connect(lambda: self._aprovar(self._linhas_marcadas()))
        self.lista.currentItemChanged.connect(lambda *_: self._selecionou())
        self.lista.itemSelectionChanged.connect(self._atualizar_botoes)
        fotos = QSplitter(Qt.Orientation.Horizontal)
        fotos.addWidget(self.painel_fotos)
        fotos.addWidget(self.painel_previa)
        fotos.setStretchFactor(1, 1)
        fotos.setSizes([285, 530])  # 285: cabe “Borrada · olhos fechados” no item
        fotos.setChildrenCollapsible(False)
        self.centro = QStackedWidget()
        self.centro.addWidget(self.vazia)
        self.centro.addWidget(fotos)

        corpo = QSplitter(Qt.Orientation.Horizontal)
        corpo.setContentsMargins(8, 8, 8, 8)
        corpo.addWidget(self.centro)
        self.painel_opcoes = self._coluna_opcoes()
        corpo.addWidget(self.painel_opcoes)
        corpo.setStretchFactor(0, 1)
        corpo.setSizes([820, 345])
        corpo.setChildrenCollapsible(False)
        raiz.addWidget(corpo, 1)

        self.doca = Doca()
        self.mensagem, self.painel_progresso = self.doca.mensagem, self.doca.progresso
        self.rotulo_foto, self.rotulo_geral = self.doca.rotulo_foto, self.doca.rotulo_geral
        self.progresso_foto, self.progresso = self.doca.barra_foto, self.doca.barra_geral
        self.botao_cancelar, self.botao_converter = self.doca.cancelar, self.doca.converter
        self.botao_todas = self.doca.todas
        self.definir_doca(self.doca, ALTURA_DA_DOCA)
        self.realce = RealceDeSoltar(fundo)

        for botao, acao in ((self.botao_adicionar, self.escolher_arquivos), (self.vazia.fotos, self.escolher_arquivos),
                            (self.botao_adicionar_pasta, self.escolher_pasta), (self.vazia.pasta, self.escolher_pasta),
                            (self.botao_remover, self.remover_selecionada), (self.botao_comparar, self.comparar),
                            (self.botao_relatorio, self.mostrar_relatorio), (self.botao_destino, self.abrir_destino),
                            (self.botao_historico, self.mostrar_historico), (self.botao_cancelar, self.cancelar),
                            (self.botao_converter, self.converter), (self.botao_todas, self.converter_todas),
                            (self.botao_analisar, self.analisar), (self.botao_aprovadas, self.converter_aprovadas),
                            (self.botao_avaliar, self.avaliar_com_ia)):
            botao.clicked.connect(lambda _=False, a=acao: a())
        self.botao_opcoes.toggled.connect(self._mostrar_opcoes)

        # Menu do logo: aparência e atalhos. A aparência pode mudar a qualquer momento, até durante o lote
        self.menu = MenuPrincipal(self, self.config.tema)
        self.tema, self.seletor_vidro = self.menu.tema, self.menu.moldura
        self.tema.escolhido.connect(self._aplicar_tema)
        # só a escolha do usuário (activated), não a troca automática feita por vidro_mudou
        self.seletor_vidro.activated.connect(lambda _: self._escolher_vidro(self.seletor_vidro.currentData()))
        self.botao_menu = self.definir_menu(self.abrir_menu)
        self.botao_menu.setAccessibleName("Abrir o menu do AeroRAW Converter")
        self.botao_menu.setToolTip("Menu: tema, moldura, histórico e sobre (F10)")
        self.botao_tema = self.barra.tema
        for botao, acao in ((self.botao_tema, self.alternar_tema), (self.menu.historico, self.mostrar_historico),
                            (self.menu.destino, self.abrir_destino), (self.menu.sobre, self.mostrar_sobre)):
            botao.clicked.connect(lambda _=False, a=acao: a())

        for atalho, acao in ((QKeySequence.StandardKey.Open, self.escolher_arquivos),
                             (QKeySequence("Ctrl+Shift+O"), self.escolher_pasta),
                             (QKeySequence.StandardKey.Delete, self.remover_selecionada),
                             (QKeySequence("Ctrl+Return"), self.converter),
                             (QKeySequence("Ctrl+Shift+Return"), self.converter_todas),
                             (QKeySequence("Ctrl+Shift+A"), self.analisar),
                             (QKeySequence("Ctrl+Shift+I"), self.avaliar_com_ia),
                             (QKeySequence("Ctrl+T"), self.alternar_tema), (QKeySequence("F10"), self.abrir_menu)):
            a = QAction(self)
            a.setShortcut(atalho)
            a.triggered.connect(acao)
            self.addAction(a)
        self._avisar("Arraste fotos .CR2 ou pastas para a janela, ou use “Fotos” e “Pasta”.")

    def _coluna_opcoes(self) -> QScrollArea:
        self.opcoes = PainelOpcoes(self.config)
        tudo = QWidget()
        tudo.setObjectName("rolagem")
        v = QVBoxLayout(tudo)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addWidget(self.opcoes)
        v.addStretch(1)

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # o Tab vai direto aos controles, que rolam sozinhos
        rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        rolagem.setWidget(tudo)
        rolagem.viewport().setAutoFillBackground(False)
        # nunca mais estreita que o conteúdo: sem rolagem horizontal, a borda direita seria cortada
        rolagem.setMinimumWidth(tudo.minimumSizeHint().width() + rolagem.verticalScrollBar().sizeHint().width() + 4)
        return rolagem

    # ================================================================ adaptação à largura
    def resizeEvent(self, evento) -> None:  # noqa: N802 (nome do Qt)
        super().resizeEvent(evento)
        if hasattr(self, "painel_opcoes"):
            self._adaptar()

    def _adaptar(self) -> None:
        """Janela estreita (meia tela, por exemplo): as opções começam fechadas e, abertas, ocupam o lugar da
        prévia. Ao cruzar o limite, volta ao arranjo padrão daquela largura."""
        estreita = self.width() < LARGURA_ESTREITA
        if estreita == self._estreita:
            return
        self._estreita = estreita
        self.botao_opcoes.setChecked(not estreita)
        self._mostrar_opcoes(not estreita)

    def _mostrar_opcoes(self, sim: bool) -> None:
        self.painel_opcoes.setVisible(sim)
        self.painel_previa.setVisible(not (sim and self._estreita))

    # ================================================================ aparência
    def _avisar(self, texto: str, tipo: str | None = None, selo: str | None = None) -> None:
        """Texto do mostrador da doca. ``tipo``: ok, aviso ou erro (cor e selo); ``selo``: outro ícone."""
        self.mensagem.setText(texto)
        self.mensagem.setProperty("situacao", tipo)
        self._repintar(self.mensagem)
        self._selo = selo or tipo
        self.doca.mostrar_selo(self._selo, TEMAS[self.config.tema].lustro)

    def _mudaram_as_opcoes(self) -> None:
        self.doca.saida.setText(self.opcoes.resumo_da_saida())
        self._atualizar_botoes()  # a pasta de destino escolhida habilita o botão de abrir

    def alternar_tema(self) -> None:
        """Botão da barra: do escuro para o claro usado por último, e de qualquer claro para o escuro."""
        self._aplicar_tema(self._tema_claro if self.config.tema == _ESCURO else _ESCURO)

    def abrir_menu(self) -> None:
        embaixo = self.botao_menu.mapToGlobal(self.botao_menu.rect().bottomLeft())
        self.menu.destino.setEnabled(self._pasta_de_destino() is not None)
        self.menu.abrir_em(self.botao_menu, embaixo + QPoint(0, 3))
        self.tema.focar()

    def _aplicar_tema(self, chave: str) -> None:
        if chave != _ESCURO:
            self._tema_claro = chave
        self.config.tema = chave
        self.tema.mostrar(chave)
        aplicar_tema(QApplication.instance(), chave)
        self._atualizar_icones()
        self.definir_vidro(self.config.vidro, simplificado=chave == "simplificado")

    def _escolher_vidro(self, modo: str) -> None:
        self.config.vidro = modo
        self.definir_vidro(modo, simplificado=self.config.tema == "simplificado")

    def vidro_mudou(self) -> None:
        """O seletor mostra o modo que está valendo. Se não for o escolhido, explica por quê."""
        if not hasattr(self, "seletor_vidro"):
            return  # a janela ainda está sendo montada
        self.seletor_vidro.setCurrentIndex(self.seletor_vidro.findData(self.vidro_atual))
        self.seletor_vidro.setEnabled(not self.motivo_do_vidro)
        escolhido = vidro.MODOS[self.vidro_escolhido]
        motivo = (f"{self.motivo_do_vidro} Sua escolha ({escolhido}) volta sozinha quando for possível."
                  if self.motivo_do_vidro else "")
        self.menu.explicar_moldura(motivo)
        self.seletor_vidro.setToolTip(motivo or "O que aparece na borda da janela: a área de trabalho, com ou sem "
                                                "desfoque, ou uma cor só.")

    def _atualizar_icones(self) -> None:
        lustro = TEMAS[self.config.tema].lustro
        self.lista.setProperty("lustro", lustro)
        self.vazia.atualizar()
        self.menu.atualizar(lustro)
        self.barra.mostrar_tema(self.config.tema == _ESCURO)
        self.doca.mostrar_selo(self._selo, lustro)

    # ================================================================ lista
    def dragEnterEvent(self, evento) -> None:  # noqa: N802 (nome do Qt)
        if evento.mimeData().hasUrls():
            evento.acceptProposedAction()
            self.realce.mostrar(True)

    def dragLeaveEvent(self, _evento) -> None:  # noqa: N802
        self.realce.mostrar(False)

    def dropEvent(self, evento) -> None:  # noqa: N802
        self.realce.mostrar(False)
        self.adicionar([u.toLocalFile() for u in evento.mimeData().urls() if u.isLocalFile()])
        evento.acceptProposedAction()

    def escolher_arquivos(self) -> None:
        caminhos, _ = QFileDialog.getOpenFileNames(self, "Adicionar fotos Canon RAW",
                                                   self.config.pasta_ultima_abertura, "Canon RAW (*.cr2)")
        if caminhos:
            self.config.pasta_ultima_abertura = str(Path(caminhos[0]).parent)
            self.adicionar(caminhos)

    def escolher_pasta(self) -> None:
        pasta = QFileDialog.getExistingDirectory(self, "Adicionar todos os CR2 de uma pasta",
                                                 self.config.pasta_ultima_abertura)
        if pasta:
            self.config.pasta_ultima_abertura = pasta
            self.adicionar([pasta])

    def adicionar(self, caminhos: list[str]) -> int:
        """Acrescenta os .CR2; as pastas são varridas depois, fora desta linha.

        Devolve quantas fotos entraram de imediato (sem contar as das pastas).
        """
        pastas = [os.path.abspath(c) for c in caminhos if os.path.isdir(c)]
        arquivos = [c for c in caminhos if not os.path.isdir(c)]
        cr2 = [c for c in arquivos if c.lower().endswith(".cr2")]
        novos = self._acrescentar(cr2)
        partes = [self._texto_adicionadas(novos)] if cr2 or not pastas else []
        if len(cr2) > novos:
            partes.append(_n(len(cr2) - novos, "já estava na lista.", "já estavam na lista."))
        if len(arquivos) > len(cr2):
            partes.append(_n(len(arquivos) - len(cr2), "arquivo ignorado", "arquivos ignorados")
                          + ": só .CR2 é aceito.")
        if pastas:
            partes.append("Procurando fotos nas pastas…")
            self.leve.enviar(listar_cr2, pastas, tempo_limite=600, prioridade=PRIORIDADE_ALTA,
                             ao_terminar=self._varreu)
        self._avisar(" ".join(partes))
        return novos

    @staticmethod
    def _texto_adicionadas(novos: int, de_onde: str = "") -> str:
        return (_n(novos, "foto adicionada", "fotos adicionadas") if novos else "Nenhuma foto nova") + f"{de_onde}."

    def _varreu(self, varredura: Varredura | None, erro: ErroAeroRAW | None) -> None:
        if erro is not None:
            self._avisar(f"Não foi possível ler a pasta: {erro.mensagem}", "erro")
            return
        novos = self._acrescentar(list(varredura.arquivos))
        partes = [self._texto_adicionadas(novos, " das pastas")] if varredura.arquivos else \
            ["Nenhum arquivo .CR2 encontrado nas pastas."]
        repetidas = len(varredura.arquivos) - novos
        if repetidas:
            partes.append(_n(repetidas, "já estava na lista.", "já estavam na lista."))
        if varredura.pastas_ilegiveis:
            partes.append(_n(varredura.pastas_ilegiveis, "pasta não pôde ser lida.", "pastas não puderam ser lidas."))
        if varredura.truncada:
            partes.append(f"Limite de {LIMITE_ARQUIVOS_POR_IMPORTACAO} por importação atingido: "
                          "há mais fotos que não entraram.")
        self._avisar(" ".join(partes))

    def _acrescentar(self, caminhos: list[str]) -> int:
        novas: list[str] = []
        primeiro = None
        self.lista.setUpdatesEnabled(False)  # centenas de fotos de uma vez
        for caminho in caminhos:
            chave = chave_de_caminho(caminho)
            if chave in self.fotos:
                continue
            foto = Foto(os.path.abspath(caminho))
            self.fotos[chave] = foto
            item = QListWidgetItem(icone("espera"), Path(caminho).name)
            item.setData(PAPEL_CHAVE, chave)
            item.setToolTip(foto.caminho)
            self._itens[chave] = item
            self.lista.addItem(item)
            self._grupos[TODAS].add(chave)
            primeiro = primeiro or item
            novas.append(chave)
        self.lista.setUpdatesEnabled(True)
        if novas and self._com_triagem:
            # as recém-chegadas não têm análise: fora de "Todas", entrariam escondidas
            if self._filtro != TODAS:
                self.filtro.setCurrentIndex(0)
            self._mostrar_triagem()
        inicio = 0
        while inicio < len(novas):
            tamanho = _PRIMEIRO_GRUPO if inicio == 0 else _GRUPO
            self._ler_grupo(novas[inicio:inicio + tamanho])
            inicio += tamanho
        if primeiro is not None and self.lista.currentItem() is None:
            self.lista.setCurrentItem(primeiro)
        # depois da seleção: ao receber o foco sem item atual, o Qt escolheria o primeiro SEM o selecionar
        self._mostrar_centro()
        self._atualizar_botoes()
        return len(novas)

    def _mostrar_centro(self) -> None:
        """Com a lista vazia, o convite; com fotos, a lista e a prévia."""
        antes, agora = self.centro.currentIndex(), 1 if self.fotos else 0
        if antes == agora:
            return
        self.centro.setCurrentIndex(agora)
        (self.lista if agora else self.vazia.fotos).setFocus()

    def _ler_grupo(self, chaves: list[str]) -> None:
        caminhos = [self.fotos[c].caminho for c in chaves]
        # o limite do grupo cresce com ele: cada foto tem o seu tempo de abertura do CR2
        limite = self.config.tempo_limite_inspecao_s + 2.0 * len(chaves)
        self.leve.enviar(itens_da_lista, caminhos, self.config.tempo_limite_metadados_s, tempo_limite=limite,
                         ao_terminar=lambda r, e, cs=tuple(chaves): self._leu_grupo(cs, r, e))

    def _leu_grupo(self, chaves: tuple[str, ...], resultados: list | None, erro: ErroAeroRAW | None) -> None:
        if erro is not None:
            # O grupo inteiro falhou (tempo esgotado, processo de trabalho caiu…): cada foto é lida
            # sozinha, para isolar a culpada sem condenar as outras.
            log.warning("Leitura em grupo falhou (%s); lendo uma a uma: %s", erro.codigo, erro.detalhe)
            for chave in chaves:
                foto = self.fotos.get(chave)
                if foto is not None:
                    self.leve.enviar(item_da_lista, foto.caminho, self.config.tempo_limite_metadados_s,
                                     tempo_limite=self.config.tempo_limite_inspecao_s,
                                     ao_terminar=lambda r, e, c=chave: self._leu(c, r, e))
            return
        for chave, (item, falha) in zip(chaves, resultados):
            self._leu(chave, item, ErroAeroRAW.de_dict(falha) if falha is not None else None)

    def _linhas_marcadas(self) -> list[int]:
        """Linhas selecionadas e visíveis: o que o filtro esconde nunca sofre uma ação."""
        return sorted(i.row() for i in self.lista.selectedIndexes() if not self.lista.isRowHidden(i.row()))

    def _marcadas(self) -> list[str]:
        """Chaves das fotos selecionadas, na ordem da lista."""
        # pelo número da linha: ``lista.row(item)`` procura o item e tornaria isto quadrático
        return [self.lista.item(n).data(PAPEL_CHAVE) for n in self._linhas_marcadas()]

    def remover_selecionada(self) -> None:
        """Remove da lista as fotos selecionadas (as que estão sendo processadas ficam)."""
        presas = 0
        # Sem sinais durante a remoção: cada um redesenharia a janela com a lista pela metade.
        # De baixo para cima, os números das linhas que faltam não mudam.
        self.lista.blockSignals(True)
        self.lista.setUpdatesEnabled(False)
        for linha in reversed(self._linhas_marcadas()):
            chave = self.lista.item(linha).data(PAPEL_CHAVE)
            if chave == self._comparando or chave in self._ativas:
                presas += 1
                continue
            if self.lote is not None and chave in self._do_lote:
                # ainda não começou: sai também da fila
                if self.lote.remover(chave):
                    self._do_lote.discard(chave)
                elif self.fotos[chave].ocupacao:
                    presas += 1
                    continue
            self.fotos.pop(chave, None)
            self._previas.pop(chave, None)
            self._itens.pop(chave, None)
            self.lista.takeItem(linha)
            self._com_triagem.discard(chave)
            for conjunto in self._grupos.values():
                conjunto.discard(chave)
        self.lista.setUpdatesEnabled(True)
        self.lista.blockSignals(False)
        self._mostrar_triagem()
        self._mostrar_centro()
        if presas:
            self._avisar(_n(presas, "foto em processamento", "fotos em processamento")
                         + ": remova depois que terminar.", "aviso")
        self._atualizar_progresso()
        self._selecionou()

    def _rotular(self, chave: str) -> None:
        """Texto do item da lista: nome e, na segunda linha, a situação."""
        foto, item = self.fotos.get(chave), self._itens.get(chave)
        if foto is None or item is None:
            return
        resultado = foto.saida.relatorio["resultado"] if foto.saida else None
        if foto.ocupacao:
            situacao = foto.ocupacao
        elif resultado is not None:
            situacao = {"aprovado": "✔ Convertida", "pulado": "Pulada", "cancelado": "Cancelada"}.get(
                resultado, "✖ Falhou")
        elif foto.nota:
            situacao = foto.nota
        elif foto.erro_leitura is not None:
            situacao = "Arquivo inválido"
        else:
            situacao = ""
        nome = Path(foto.caminho).name
        item.setText(f"{nome}\n{situacao}" if situacao else nome)
        tipo = None
        if foto.ocupacao:
            pass
        elif resultado is not None:
            tipo = {"aprovado": "ok", "pulado": "aviso", "cancelado": "aviso"}.get(resultado, "erro")
        elif foto.nota:
            tipo = foto.nota_tipo
        elif foto.erro_leitura is not None:
            tipo = "erro"
        item.setData(PAPEL_SITUACAO, tipo)
        item.setData(PAPEL_FRACAO, foto.fracao if foto.ocupacao else None)

    def _selecionada(self) -> tuple[str, Foto] | None:
        item = self.lista.currentItem()
        if item is None:
            return None
        chave = item.data(PAPEL_CHAVE)
        return (chave, self.fotos[chave]) if chave in self.fotos else None

    def _leu(self, chave: str, resultado: ItemLista | None, erro: ErroAeroRAW | None) -> None:
        foto, item = self.fotos.get(chave), self._itens.get(chave)
        if foto is None or item is None:
            return  # removida enquanto era lida
        foto.lista, foto.erro_leitura = resultado, erro
        if erro is not None:
            item.setIcon(icone("erro"))
            item.setToolTip(f"{foto.caminho}\n{erro.mensagem}")
            if chave in self._com_triagem:  # inválida nunca fica aprovada
                self._situar(chave)
                self._mostrar_triagem()
        elif resultado.miniatura is not None:
            item.setIcon(_icone_de_foto(qimage(resultado.miniatura)))
        else:
            item.setIcon(icone("foto"))
        self._rotular(chave)
        if self._selecionada() is not None and self._selecionada()[0] == chave:
            self._atualizar()
        else:
            self._atualizar_botoes()

    # ================================================================ prévia e informações
    def _selecionou(self) -> None:
        sel = self._selecionada()
        if sel is not None:
            chave, foto = sel
            if chave not in self._previas and chave not in self._previas_pedidas:
                self._previas_pedidas.add(chave)
                self.leve.enviar(previa_camera, foto.caminho, tempo_limite=self.config.tempo_limite_inspecao_s,
                                 prioridade=PRIORIDADE_ALTA,
                                 ao_terminar=lambda r, e, c=chave: self._recebeu_previa(c, r, e))
        self._atualizar()
        self._atualizar_progresso()

    def _recebeu_previa(self, chave: str, imagem: ImagemTela | None, erro: ErroAeroRAW | None) -> None:
        self._previas_pedidas.discard(chave)
        if chave not in self.fotos:
            return
        self._previas[chave] = qimage(imagem) if imagem is not None else None
        while len(self._previas) > _PREVIAS_EM_MEMORIA:  # só algumas prévias ficam na memória
            self._previas.popitem(last=False)
        self._atualizar()

    def _atualizar(self) -> None:
        """Redesenha prévia, campos e botões a partir do estado da foto selecionada."""
        sel = self._selecionada()
        for campo in self.campos.values():
            campo.setText("—")
            campo.setProperty("situacao", None)
        self.campos["Triagem"].hide()
        foto = None
        if sel is None:
            vazio = self._filtro != TODAS and not self._grupos[self._filtro]
            self.visor.definir(None, "Nenhuma foto neste filtro" if vazio else "Nenhuma foto selecionada")
            self.painel_previa.png.hide()
        else:
            chave, foto = sel
            if chave in self._previas:
                self.visor.definir(self._previas[chave], "Este arquivo não tem prévia.")
            else:
                self.visor.definir(None, "Carregando a prévia…")
            self._preencher(foto)
        self._repintar(self.campos["Situação"])
        self._atualizar_botoes()

    @staticmethod
    def _repintar(rotulo: QLabel) -> None:
        """Reaplica a folha de estilo depois de mudar uma propriedade dinâmica."""
        rotulo.style().unpolish(rotulo)
        rotulo.style().polish(rotulo)

    @property
    def ocupado(self) -> bool:
        """Há conversão, comparação ou análise de triagem em andamento."""
        return self.lote is not None or self._comparando is not None or self.triagem.ativa

    def _atualizar_botoes(self) -> None:
        sel = self._selecionada()
        foto = sel[1] if sel else None
        marcadas = self._marcadas()
        convertiveis = [c for c in marcadas if self.fotos[c].erro_leitura is None]
        convertida = foto is not None and foto.saida is not None and foto.saida.resultado is not None
        livre = not self.ocupado
        self.botao_converter.setEnabled(livre and bool(convertiveis))
        n = len(convertiveis)
        texto = "Converter selecionada" if n < 2 else f"Converter {n} selecionadas"
        if texto != self.botao_converter.text():
            self.botao_converter.setText(texto)
        self.botao_todas.setEnabled(livre and any(f.erro_leitura is None for f in self.fotos.values()))
        self.botao_comparar.setEnabled(convertida and livre)
        self.botao_relatorio.setEnabled(foto is not None and foto.saida is not None)
        self.botao_remover.setEnabled(bool(marcadas))
        cancelavel = self.lote is not None or self.triagem.ativa
        self.botao_cancelar.setEnabled(self.triagem.ativa or (self.lote is not None and not self.lote.cancelado))
        self.botao_destino.setEnabled(self._pasta_de_destino() is not None)
        # As opções são fotografadas no início do lote: travar evita achar que mudar vale para ele
        self.opcoes.setEnabled(self.lote is None)
        self.doca.em_andamento(self.ocupado, cancelavel=cancelavel)
        total = len(self.fotos)
        self.painel_fotos.titulo.setText(f"Fotos ({total})" if total else "Fotos")
        aprovadas = len(self._grupos[APROVADAS])
        self.botao_aprovadas.setEnabled(livre and aprovadas > 0)
        texto = f"Converter {_n(aprovadas, 'aprovada', 'aprovadas')}" if aprovadas else "Converter aprovadas"
        if texto != self.botao_aprovadas.text():
            self.botao_aprovadas.setText(texto)
            self.botao_aprovadas.updateGeometry()
        self.botao_avaliar.setEnabled(livre and bool(convertiveis))  # as mesmas: selecionadas e válidas
        pendentes = total > len(self._com_triagem)
        self.botao_analisar.setEnabled(livre and pendentes)
        self.botao_analisar.setToolTip(
            "Procurar fotos borradas e de olhos fechados (Ctrl+Shift+A). Lê só a prévia da câmera; nada é alterado."
            if pendentes else "Todas as fotos da lista já foram analisadas")

    def _preencher(self, foto: Foto) -> None:
        c = self.campos
        c["Arquivo"].setText(Path(foto.caminho).name)
        situacao, tipo = "Lendo o arquivo…", None
        if foto.erro_leitura is not None:
            situacao, tipo = f"{foto.erro_leitura.mensagem}", "erro"
        elif foto.lista is not None:
            i = foto.lista.inspecao
            m, d = i.metadados, i.dimensoes
            c["Câmera"].setText((m.modelo if m else None) or "não informada")
            if m is not None and m.largura_exif and m.altura_exif:
                largura, altura = m.largura_exif, m.altura_exif
                if d.rotacao_libraw in (5, 6):
                    largura, altura = altura, largura
            else:
                largura, altura = d.largura_saida, d.altura_saida
            c["Dimensões originais"].setText(f"{largura} × {altura}")
            c["Tamanho original"].setText(_mb(i.tamanho_bytes))
            situacao = "Pronta para converter" if not i.avisos else "Pronta para converter (com avisos no registro)"
        saida = foto.saida
        self.painel_previa.png.setVisible(saida is not None and saida.resultado is not None)
        if saida is not None and saida.resultado is not None:
            r = saida.resultado
            c["Dimensões exportadas"].setText(f"{r.info.largura} × {r.info.altura}")
            c["Profundidade de cor"].setText("16 bits por canal (RGB)")
            c["Tamanho final"].setText(_mb(r.tamanho_png))
            c["Espaço de cor"].setText(r.info.espaco.nome)
            c["Tempo de processamento"].setText(f"{r.tempos['total']:.1f} s".replace(".", ","))
            c["Metadados"].setText("preservados e conferidos" if r.tamanho_exif else "não gravados (opção)")
            situacao, tipo = f"Convertida e verificada: {Path(r.caminho_png).name}", "ok"
            if r.info.avisos:
                situacao += " · " + " ".join(r.info.avisos)
        elif saida is not None:
            situacao = saida.erro["mensagem"]
            tipo = "aviso" if saida.relatorio["resultado"] in ("pulado", "cancelado") else "erro"
        elif foto.nota:
            situacao, tipo = foto.nota, foto.nota_tipo
        if foto.ocupacao:
            situacao, tipo = foto.ocupacao, None
        triagem = self._descricao(chave_de_caminho(foto.caminho))
        c["Triagem"].setText(triagem.replace("\n", " · "))
        c["Triagem"].setVisible(bool(triagem))
        c["Situação"].setText(situacao)
        c["Situação"].setToolTip(saida.resultado.caminho_png if saida and saida.resultado else "")
        c["Situação"].setProperty("situacao", tipo)

    # ================================================================ conversão
    def _perguntar_padrao(self, titulo: str, texto: str, acao: str, itens: tuple[str, ...] = ()) -> bool:
        # sobre a janela auxiliar aberta (o histórico, por exemplo), se houver
        return perguntar(QApplication.activeModalWidget() or self, titulo, texto, acao, itens)

    def converter(self) -> None:
        """Converte as fotos selecionadas (mesmo que já tenham sido convertidas)."""
        self._iniciar_lote([c for c in self._marcadas() if self.fotos[c].erro_leitura is None])

    def converter_todas(self) -> None:
        """Converte a lista inteira, sem repetir o que já saiu com as mesmas opções."""
        if self.ocupado:
            return
        orv, og = self.opcoes.opcoes_revelacao(), self.opcoes.opcoes_gravacao()
        validas = [c for c, f in self._em_ordem() if f.erro_leitura is None]
        chaves = [c for c in validas if not self._ja_convertida(self.fotos[c], orv, og)]
        if not chaves:
            if validas:
                self._avisar("Nada a converter: todas já foram convertidas com estas opções. "
                             "Para repetir, selecione as fotos e use “Converter selecionada”.", "aviso")
            return
        invalidas = len(self.fotos) - len(validas)
        notas = []
        if len(validas) > len(chaves):
            notas.append(_n(len(validas) - len(chaves), "já convertida ficou de fora.",
                            "já convertidas ficaram de fora."))
        if invalidas:
            notas.append(_n(invalidas, "arquivo inválido ficou de fora.", "arquivos inválidos ficaram de fora."))
        self._iniciar_lote(chaves, notas)

    def converter_aprovadas(self) -> None:
        """Converte as fotos aprovadas na triagem, estejam ou não visíveis no filtro."""
        if self.ocupado:
            return
        orv, og = self.opcoes.opcoes_revelacao(), self.opcoes.opcoes_gravacao()
        aprovadas = [c for c, _ in self._em_ordem() if c in self._grupos[APROVADAS]]
        chaves = [c for c in aprovadas if not self._ja_convertida(self.fotos[c], orv, og)]
        if not chaves:
            if aprovadas:
                self._avisar("Nada a converter: as aprovadas já foram convertidas com estas opções. "
                             "Para repetir, selecione as fotos e use “Converter selecionada”.", "aviso")
            return
        fora = [f for c, f in self.fotos.items() if c not in self._grupos[APROVADAS] and f.erro_leitura is None]
        sem_analise = sum(1 for f in fora if f.medidas is None and f.erro_triagem is None and f.escolha is None)
        notas = []
        if len(aprovadas) > len(chaves):
            notas.append(_n(len(aprovadas) - len(chaves), "já convertida ficou de fora.",
                            "já convertidas ficaram de fora."))
        if len(fora) > sem_analise:
            notas.append(_n(len(fora) - sem_analise, "não aprovada ficou de fora.", "não aprovadas ficaram de fora."))
        if sem_analise:
            notas.append(_n(sem_analise, "foto sem análise ficou de fora.", "fotos sem análise ficaram de fora."))
        self._iniciar_lote(chaves, notas)

    # ================================================================ triagem
    def analisar(self) -> None:
        """Analisa as fotos da lista que ainda não têm análise."""
        if self.ocupado:
            return
        pendentes = [(c, f.caminho) for c, f in self._em_ordem()
                     if f.medidas is None and f.erro_leitura is None
                     and (f.erro_triagem is None or f.erro_triagem.codigo != "triagem_indisponivel")]
        if not pendentes:
            return
        self.triagem.iniciar(pendentes)
        self._avisar(f"Analisando {_n(len(pendentes), 'foto', 'fotos')}: nitidez e olhos fechados. "
                     "Os arquivos não são alterados.", selo="analisar")
        self.rotulo_foto.setText("")
        self.progresso_foto.hide()
        self.progresso.setRange(0, 1000)
        self._atualizar_analise()
        self._atualizar_botoes()

    def _atualizar_analise(self) -> None:
        feitas, total = self.triagem.feitas, self.triagem.total
        self.progresso.setValue(round(1000 * feitas / max(1, total)))
        self.rotulo_geral.setText(f"Análise: {feitas} de {_n(total, 'foto', 'fotos')}")

    def _recebeu_triagem(self, resultados: list) -> None:
        sel = self._selecionada()
        atual = sel[0] if sel else None
        self.lista.setUpdatesEnabled(False)
        for chave, medidas, erro in resultados:
            foto = self.fotos.get(chave)
            if foto is None:
                continue  # removida enquanto era analisada
            foto.medidas, foto.erro_triagem = medidas, erro
            if erro is not None:
                log.warning("Triagem de %s: %s: %s", Path(foto.caminho).name, erro.codigo, erro.detalhe)
            self._situar(chave)
        self.lista.setUpdatesEnabled(True)
        self._atualizar_analise()
        self._mostrar_triagem()
        if any(chave == atual for chave, _, _ in resultados):
            self._atualizar()

    def _terminou_triagem(self, erro: ErroAeroRAW | None) -> None:
        if erro is not None:
            log.error("Triagem interrompida: %s: %s", erro.codigo, erro.detalhe)
            self._avisar(f"A análise não pôde ser feita: {erro.mensagem}", "erro")
        else:
            fotos = _n(len(self._com_triagem), "foto", "fotos")
            self._avisar(f"Análise de {fotos}: {self._resumo_da_triagem()}", "ok")
        self._atualizar()

    def _resumo_da_triagem(self) -> str:
        fotos = [self.fotos[c] for c in self._com_triagem]
        classes = [f.classe for f in fotos if f.classe is not None]
        borradas = sum(c.nitidez is Nitidez.BORRADA for c in classes)
        fechados = sum(c.olhos is Olhos.FECHADOS for c in classes)
        revisar = sum(c.nitidez is Nitidez.INCERTA or c.olhos is Olhos.INCERTO for c in classes)
        partes = [_n(len(self._grupos[APROVADAS]), "aprovada", "aprovadas"), _n(borradas, "borrada", "borradas"),
                  f"{fechados} de olhos fechados", f"{revisar} para revisar"]
        sem = sum(f.medidas is None and f.erro_triagem is not None for f in fotos)
        if sem:
            partes.append(f"{sem} sem análise")
        return f"{', '.join(partes)}."

    def _descricao(self, chave: str) -> str:
        foto = self.fotos.get(chave)
        if foto is None or foto.erro_leitura is not None:
            return ""
        return descricao(foto.classe, foto.erro_triagem, chave in self._grupos[APROVADAS], foto.escolha)

    def _situar(self, chave: str) -> None:
        """Recalcula a triagem de UMA foto: classificação, filtros em que aparece e indicadores do item."""
        foto, item = self.fotos[chave], self._itens[chave]
        foto.classe = (classificar(foto.medidas, Sensibilidade(self.config.sensibilidade))
                       if foto.medidas is not None else None)
        invalida = foto.erro_leitura is not None
        ok = aprovada(foto.classe, foto.erro_triagem, foto.escolha, invalida)
        presentes = grupos(foto.classe, ok)
        for filtro, conjunto in self._grupos.items():
            (conjunto.add if filtro in presentes else conjunto.discard)(chave)
        com_dados = foto.medidas is not None or foto.erro_triagem is not None or foto.escolha is not None
        (self._com_triagem.add if com_dados else self._com_triagem.discard)(chave)
        item.setData(PAPEL_ETIQUETAS, etiquetas(foto.classe, foto.erro_triagem))
        item.setData(PAPEL_APROVADA, ok if com_dados and not invalida else None)
        texto = self._descricao(chave)
        dica = f"{foto.caminho}\n{foto.erro_leitura.mensagem}" if invalida else foto.caminho
        item.setToolTip(f"{dica}\n\n{texto}" if texto else dica)
        item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, texto)

    def _mostrar_triagem(self) -> None:
        """Contagens dos filtros, visibilidade dos controles e o filtro em vigor."""
        em_uso = bool(self._com_triagem)
        self.painel_fotos.mostrar_triagem(em_uso)
        if not em_uso and self._filtro != TODAS:
            self.filtro.setCurrentIndex(0)  # chama _filtrar, que volta aqui
            return
        for i, (chave, nome) in enumerate(FILTROS):
            self.filtro.setItemText(i, f"{nome} ({len(self._grupos[chave])})")
        self._aplicar_filtro()
        self._atualizar_botoes()

    def _filtrar(self, filtro: str) -> None:
        self._filtro = filtro
        self._mostrar_triagem()
        self._atualizar()

    def _aplicar_filtro(self) -> None:
        """Esconde o que não é do filtro; o que sumiu deixa de estar selecionado."""
        lista, presentes = self.lista, self._grupos[self._filtro]
        lista.setUpdatesEnabled(False)
        for linha in range(lista.count()):
            esconder = lista.item(linha).data(PAPEL_CHAVE) not in presentes
            if lista.isRowHidden(linha) != esconder:
                lista.setRowHidden(linha, esconder)
        lista.setUpdatesEnabled(True)
        # conferido sempre: ao remover, o Qt pode passar o item atual para um que está escondido
        selecao = lista.selectionModel()
        selecionadas = sorted(i.row() for i in selecao.selectedIndexes())
        visiveis = [n for n in selecionadas if not lista.isRowHidden(n)]
        atual = lista.currentRow()
        primeiro_visivel = next((n for n in range(lista.count()) if not lista.isRowHidden(n)), -1)
        perdeu_o_atual = lista.isRowHidden(atual) if atual >= 0 else primeiro_visivel >= 0
        if len(visiveis) == len(selecionadas) and not perdeu_o_atual:
            return
        lista.blockSignals(True)
        if len(visiveis) != len(selecionadas):
            selecao.select(self._intervalos(visiveis), QItemSelectionModel.SelectionFlag.ClearAndSelect)
        if perdeu_o_atual:
            novo = visiveis[0] if visiveis else primeiro_visivel
            if novo < 0:
                selecao.clear()
                selecao.clearCurrentIndex()
            else:
                selecao.setCurrentIndex(lista.model().index(novo, 0),
                                        QItemSelectionModel.SelectionFlag.NoUpdate if visiveis
                                        else QItemSelectionModel.SelectionFlag.ClearAndSelect)
        lista.blockSignals(False)
        lista.viewport().update()
        if perdeu_o_atual:
            self._selecionou()  # pede a prévia da nova foto atual

    def _intervalos(self, linhas: list[int]) -> QItemSelection:
        """Linhas em ordem viradas em faixas contínuas (selecionar uma a uma seria quadrático)."""
        selecao, modelo = QItemSelection(), self.lista.model()
        inicio = anterior = None
        for linha in [*linhas, None]:
            if inicio is not None and linha != anterior + 1:
                selecao.select(modelo.index(inicio, 0), modelo.index(anterior, 0))
                inicio = None
            if inicio is None:
                inicio = linha
            anterior = linha
        return selecao

    def _mudou_a_sensibilidade(self) -> None:
        """Só reclassifica o que já foi medido; as marcas do usuário ficam."""
        self.config.sensibilidade = self.sensibilidade.currentData()
        self.lista.setUpdatesEnabled(False)
        for chave in list(self._com_triagem):
            self._situar(chave)
        self.lista.setUpdatesEnabled(True)
        self._mostrar_triagem()
        self._atualizar()

    def _aprovar(self, linhas: list[int], escolha: bool | None = None, sugerida: bool = False) -> None:
        """Marca as fotos das linhas. Sem ``escolha``, alterna: se alguma não está aprovada, aprova todas.

        ``sugerida``: apaga a marca do usuário e volta à sugestão do programa.
        """
        if not self._com_triagem:
            return  # a triagem não está em uso: não há caixa para marcar
        chaves = [self.lista.item(n).data(PAPEL_CHAVE) for n in linhas]
        chaves = [c for c in chaves if self.fotos[c].erro_leitura is None]
        if not chaves:
            return
        if escolha is None and not sugerida:
            escolha = not all(c in self._grupos[APROVADAS] for c in chaves)
        self.lista.setUpdatesEnabled(False)
        for chave in chaves:
            self.fotos[chave].escolha = None if sugerida else escolha
            self._situar(chave)
        self.lista.setUpdatesEnabled(True)
        self._mostrar_triagem()
        self._atualizar()

    def _menu_da_lista(self, ponto: QPoint) -> None:
        linhas = self._linhas_marcadas()
        if not linhas or not self._com_triagem:
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction("Aprovar", lambda: self._aprovar(linhas, True))
        menu.addAction("Tirar das aprovadas", lambda: self._aprovar(linhas, False))
        menu.addAction("Usar a sugestão do programa", lambda: self._aprovar(linhas, sugerida=True))
        menu.popup(self.lista.viewport().mapToGlobal(ponto))

    def _em_ordem(self):
        for i in range(self.lista.count()):
            chave = self.lista.item(i).data(PAPEL_CHAVE)
            yield chave, self.fotos[chave]

    @staticmethod
    def _ja_convertida(foto: Foto, orv: OpcoesRevelacao, og: OpcoesGravacao) -> bool:
        r = foto.saida.resultado if foto.saida else None
        if r is None or r.opcoes_revelacao is None or not os.path.isfile(r.caminho_png):
            return False
        # a política de nomes e o limite de memória não mudam o conteúdo do PNG
        return (replace(r.opcoes_revelacao, ignorar_limite_memoria=False)
                == replace(orv, ignorar_limite_memoria=False)
                and replace(r.opcoes_gravacao, duplicados=og.duplicados) == og)

    def _pedido(self, chave: str) -> Pedido:
        foto = self.fotos[chave]
        pixels = tipo = None
        if foto.lista is not None:
            d = foto.lista.inspecao.dimensoes
            pixels = d.largura_sensor * d.altura_sensor
            m = foto.lista.inspecao.metadados
            if m is not None:
                # sRAW/mRAW (SRAWQuality 1 ou 2) gastam mais memória por pixel que o Bayer; a conversão
                # confirma o tipo real no próprio CR2 antes do pico (pipeline.revelar)
                tipo = TipoRaw.REDUZIDO if m.qualidade_sraw else TipoRaw.BAYER
        return Pedido(chave, foto.caminho, pixels, tipo)

    def _iniciar_lote(self, chaves: list[str], notas: list[str] | None = None) -> None:
        if self.ocupado or not chaves:
            return
        notas = list(notas or [])
        opcoes_revelacao, opcoes_gravacao = self.opcoes.opcoes_revelacao(), self.opcoes.opcoes_gravacao()
        pedidos = [self._pedido(c) for c in chaves]

        substituiveis: list[Path] = []
        if opcoes_gravacao.duplicados is PoliticaDuplicados.SUBSTITUIR:
            substituiveis = destinos_existentes(pedidos, opcoes_gravacao)
            if substituiveis:
                n = len(substituiveis)
                if not self.perguntar(
                        "Substituir arquivos?" if n > 1 else "Substituir o arquivo?",
                        (f"{n} arquivos já existem" if n > 1 else "1 arquivo já existe")
                        + " no destino. O conteúdo atual será perdido.",
                        "Substituir", tuple(f"{d.name}  ({d.parent})" for d in substituiveis)):
                    self._avisar("Conversão não iniciada: os arquivos existentes foram mantidos.", "aviso")
                    return
        repetidos = destinos_repetidos(pedidos, opcoes_gravacao)
        if repetidos:
            um, varios = (("será pulada", "serão puladas")
                          if opcoes_gravacao.duplicados is PoliticaDuplicados.PULAR
                          else ("receberá um número no nome", "receberão um número no nome"))
            repetida = "com nome de saída repetido no lote"
            notas.append(_n(repetidos, f"foto {repetida} {um}.", f"fotos {repetida} {varios}."))

        self._numero_lote += 1
        numero = self._numero_lote
        self.lote = Lote(pedidos, opcoes_revelacao, opcoes_gravacao,
                         ao_evento=lambda e: self._evento_lote.emit(numero, e),
                         paralelismo=self.opcoes.paralelismo.currentData(), substituiveis=substituiveis,
                         tempo_limite=LIMITE_CONVERSAO_S)
        self.ultimo_resumo = None
        self._concluidas, self._ativas, self._do_lote = 0, {}, set(chaves)
        for chave in chaves:
            foto = self.fotos[chave]
            foto.saida, foto.nota, foto.ocupacao = None, "", "Na fila"
            self._rotular(chave)
        nome = Path(pedidos[0].cr2).name
        texto = f"Convertendo {nome}…" if len(pedidos) == 1 else f"Convertendo {len(pedidos)} fotos…"
        self._avisar(" ".join([texto, *notas]), selo="converter")
        self._atualizar_progresso()
        self._atualizar()
        self.lote.iniciar()

    def cancelar(self) -> None:
        if self.triagem.ativa:
            feitas, total = self.triagem.feitas, self.triagem.total
            self.triagem.cancelar()
            self._avisar(f"Análise cancelada: {feitas} de {_n(total, 'foto analisada', 'fotos analisadas')}.",
                         "aviso")
            self._atualizar()
            return
        if self.lote is None or self.lote.cancelado:
            return
        self._avisar("Cancelando… a etapa em curso precisa chegar a um ponto seguro.", selo="cancelar")
        self.lote.cancelar()
        self._atualizar_botoes()

    def _tratar_evento(self, numero: int, evento: Evento) -> None:
        if numero != self._numero_lote or self.lote is None:
            return  # sobra de um lote anterior
        if evento.tipo == "fim":
            self._terminar_lote(evento.resumo)
            return
        chave, foto = evento.chave, self.fotos.get(evento.chave)
        if evento.tipo == "iniciou":
            self._ativas[chave] = ("Iniciando", 0.0)
        elif evento.tipo == "progresso":
            self._ativas[chave] = (evento.etapa, evento.fracao)
        else:
            self._ativas.pop(chave, None)
            if evento.tipo != "reenfileirado":
                self._concluidas += 1

        if foto is not None:
            foto.fracao = None
            if evento.tipo == "iniciou":
                foto.ocupacao, foto.fracao = "Convertendo…", 0.0
            elif evento.tipo == "progresso":
                foto.ocupacao, foto.fracao = f"{evento.etapa}… {evento.fracao:.0%}", evento.fracao
            elif evento.tipo == "reenfileirado":
                foto.ocupacao = "Na fila: faltou memória, será repetida sozinha"
            elif evento.tipo == "nao_iniciado":
                foto.ocupacao, foto.nota, foto.nota_tipo = "", "Cancelada antes de começar", "aviso"
            else:  # terminou
                foto.ocupacao, foto.saida = "", evento.saida
                if evento.saida is None:
                    foto.nota, foto.nota_tipo = evento.erro.mensagem, "erro"
            self._rotular(chave)
        if evento.tipo == "nao_iniciado":
            return  # chegam aos milhares de uma vez; o "fim" redesenha a janela uma só vez
        self._atualizar_progresso()

        sel = self._selecionada()
        if sel is None or sel[0] != chave:
            if evento.tipo != "progresso":
                self._atualizar_botoes()
        elif evento.tipo == "progresso":  # só o texto: redesenhar a prévia a cada 1% seria desperdício
            self.campos["Situação"].setText(foto.ocupacao)
        else:
            self._atualizar()

    def _atualizar_progresso(self) -> None:
        if self.lote is None:
            return
        total = max(1, self.lote.total)
        em_curso = sum(f for _, f in self._ativas.values())
        self.progresso.setRange(0, 1000)
        self.progresso.setValue(round(1000 * min(1.0, (self._concluidas + em_curso) / total)))
        simultaneas = f" ({len(self._ativas)} ao mesmo tempo)" if len(self._ativas) > 1 else ""
        andamento = f"{self._concluidas} de {_n(self.lote.total, 'concluída', 'concluídas')}"
        self.rotulo_geral.setText(f"Geral: {andamento}{simultaneas}")

        # a barra individual acompanha a foto selecionada, se ela estiver em andamento
        sel = self._selecionada()
        chave = sel[0] if sel and sel[0] in self._ativas else next(iter(self._ativas), None)
        self.progresso_foto.setVisible(True)
        if chave is None:
            self.rotulo_foto.setText("Preparando…")
            self.progresso_foto.setValue(0)
            return
        etapa, fracao = self._ativas[chave]
        # o nome encolhe primeiro: a etapa e a porcentagem são o que muda
        metrica = self.rotulo_foto.fontMetrics()
        resto = metrica.horizontalAdvance(f": {etapa} 100%")
        nome = metrica.elidedText(Path(chave if chave not in self.fotos else self.fotos[chave].caminho).name,
                                  Qt.TextElideMode.ElideMiddle, max(60, self.rotulo_foto.width() - resto - 4))
        self.rotulo_foto.setText(f"{nome}: {etapa} {fracao:.0%}")
        self.progresso_foto.setValue(round(1000 * fracao))

    def _terminar_lote(self, resumo: Resumo) -> None:
        self.lote, self.ultimo_resumo = None, resumo
        self._ativas.clear()
        for chave in self._do_lote:
            foto = self.fotos.get(chave)
            if foto is not None and foto.ocupacao:  # não deveria sobrar; nunca fica "Na fila" para sempre
                foto.ocupacao = ""
                self._rotular(chave)
        unica = self.fotos.get(next(iter(self._do_lote))) if len(self._do_lote) == 1 else None
        self._do_lote = set()
        tipo = "erro" if resumo.falhas else "ok" if resumo.convertidas == resumo.total else "aviso"
        self._avisar(self._texto_resumo(resumo, unica), tipo)
        self._atualizar()
        QApplication.alert(self)  # fora de foco, o botão na barra de tarefas pisca (recurso do Windows)

    @staticmethod
    def _texto_resumo(r: Resumo, unica: Foto | None) -> str:
        if unica is not None and r.total == 1:
            nome = Path(unica.caminho).name
            if unica.saida is not None and unica.saida.resultado is not None:
                return f"{nome}: convertida e verificada."
            detalhe = unica.saida.erro["mensagem"] if unica.saida else unica.nota
            return f"{nome}: {detalhe}"
        partes = [_n(r.convertidas, "convertida e verificada", "convertidas e verificadas")]
        for quantidade, um, varias in ((r.puladas, "pulada", "puladas"), (r.falhas, "com falha", "com falha"),
                                       (r.canceladas, "interrompida", "interrompidas"),
                                       (r.nao_iniciadas, "não iniciada", "não iniciadas")):
            if quantidade:
                partes.append(_n(quantidade, um, varias))
        cancelado = r.canceladas or r.nao_iniciadas
        inicio = "Lote cancelado" if cancelado else "Lote concluído"
        return f"{inicio} em {_duracao(r.tempo_s)}: {', '.join(partes)}."

    # ================================================================ avaliação por IA
    def avaliar_com_ia(self) -> None:
        """Janela da IA local com as fotos selecionadas. Enquanto aberta, não há conversão nem triagem."""
        if self.ocupado or self.dialogo is not None:
            return
        caminhos = [self.fotos[c].caminho for c in self._marcadas() if self.fotos[c].erro_leitura is None]
        if caminhos:
            self._abrir_dialogo(DialogoIA(caminhos, self.config, self.perguntar, self))

    # ================================================================ comparação, relatório, destino
    def comparar(self) -> None:
        sel = self._selecionada()
        if sel is None or self.ocupado:
            return
        chave, foto = sel
        if foto.saida is None or foto.saida.resultado is None:
            return
        r = foto.saida.resultado
        self._comparando = chave
        foto.ocupacao = "Comparando: revelando o CR2 de novo e lendo o PNG…"
        self._avisar(foto.ocupacao, selo="comparar")
        self.rotulo_geral.setText("Comparando…")
        self.rotulo_foto.setText("")
        self.progresso_foto.hide()
        self.progresso.setRange(0, 0)  # a comparação não informa andamento
        self._rotular(chave)
        self._atualizar()

        def terminou(dados, erro: ErroAeroRAW | None) -> None:
            self._comparando = None
            foto.ocupacao = ""
            self.progresso.setRange(0, 1000)
            self._rotular(chave)
            if erro is not None:
                self._avisar(f"Não foi possível comparar: {erro.mensagem}", "erro")
            else:
                self._avisar("Comparação concluída: " + ("imagens idênticas." if dados.identicas
                                                         else "AS IMAGENS DIFEREM."),
                             "ok" if dados.identicas else "erro")
                self._abrir_dialogo(DialogoComparacao(dados, self))
            self._atualizar()

        self.pesado.enviar(comparar_revelacao_png, r.caminho_cr2, r.caminho_png, r.opcoes_revelacao,
                           tempo_limite=LIMITE_CONVERSAO_S, ao_terminar=terminou)

    def _pasta_de_destino(self) -> Path | None:
        """Pasta do PNG da foto selecionada; senão a escolhida nas opções; senão a do original."""
        sel = self._selecionada()
        if sel is not None and sel[1].saida is not None and sel[1].saida.resultado is not None:
            return Path(sel[1].saida.resultado.caminho_png).parent
        escolhida = self.opcoes.opcoes_gravacao().pasta_destino
        if escolhida:
            return Path(escolhida)
        return Path(sel[1].caminho).parent if sel is not None else None

    def abrir_destino(self) -> None:
        pasta = self._pasta_de_destino()
        if pasta is None:
            return
        if not self.abrir_pasta(pasta):
            self._avisar(f"A pasta ainda não existe ou não está disponível: {pasta}", "aviso")

    def mostrar_historico(self) -> None:
        self._abrir_dialogo(DialogoHistorico(self.perguntar, self.abrir_pasta, self))

    def mostrar_sobre(self) -> None:
        self._abrir_dialogo(DialogoSobre(lambda: self.abrir_pasta(pasta_dados()), self))

    def mostrar_relatorio(self) -> None:
        sel = self._selecionada()
        if sel is None or sel[1].saida is None:
            return
        saida = sel[1].saida
        self._abrir_dialogo(DialogoRelatorio(saida.relatorio, saida.caminho_relatorio, self))

    def _abrir_dialogo(self, dialogo: QDialog) -> None:
        # Destruído ao fechar: o da comparação segura dezenas de MB de imagens.
        dialogo.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialogo.finished.connect(self._fechou_dialogo)
        self.dialogo = dialogo
        dialogo.open()

    def _fechou_dialogo(self, _codigo: int = 0) -> None:
        self.dialogo = None

    # ================================================================ encerramento
    def encerrar(self) -> None:
        """Para os processos de trabalho sem deixar PNG parcial."""
        if self.lote is not None:
            self.lote.parar()
            self.lote = None
        self.triagem.parar()
        if isinstance(self.dialogo, DialogoIA):
            self.dialogo.parar()
        self.pesado.parar()
        self.leve.parar()
        self._comparando = None

    def closeEvent(self, evento) -> None:  # noqa: N802
        if self.lote is not None:
            if not self.perguntar("Sair durante a conversão?",
                                  "Há uma conversão em andamento. Sair agora a cancela; as fotos já convertidas "
                                  "ficam e nenhum PNG incompleto é deixado no destino.", "Sair"):
                evento.ignore()
                return
        self.opcoes.exportar(self.config)
        try:
            settings.salvar(self.config)
        except OSError:
            log.exception("Não foi possível salvar as configurações")
        self.encerrar()
        evento.accept()
