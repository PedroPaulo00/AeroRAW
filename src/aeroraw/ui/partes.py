"""Partes da tela principal: barra de ações, menu do logo, tela vazia, lista, prévia com dados e doca (D-40).

Só aparência e organização: nenhuma delas decide nada. Quem liga os botões às ações e preenche os textos
é a ``JanelaPrincipal``.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from . import icones
from .aero import marca, tokens, vidro
from .aero.botoes import BotaoOrbe
from .aero.menu import EscolhaDeTema, ItemDeMenu, PainelFlutuante
from .aero.pecas import ListaSuspensa, RotuloElidido
from .dialogos import Visor
from .temas import TEMAS
from .triagem_na_tela import DICAS_DOS_FILTROS, FILTROS, SENSIBILIDADES

LEGENDA_PREVIA = ("Prévia: JPEG que a câmera guardou dentro do CR2. NÃO é a revelação do AeroRAW "
                  "(cores e contraste podem diferir) e nunca é usada na conversão.")
LEGENDA_CURTA = "Prévia gravada pela câmera; não é a revelação do AeroRAW."
ALTURA_DA_DOCA = 88

# Dados da lista para o desenho de cada foto
PAPEL_CHAVE = Qt.ItemDataRole.UserRole
PAPEL_SITUACAO = Qt.ItemDataRole.UserRole + 1   # "ok", "erro", "aviso" ou None
PAPEL_FRACAO = Qt.ItemDataRole.UserRole + 2     # andamento de 0 a 1, ou None
PAPEL_ETIQUETAS = Qt.ItemDataRole.UserRole + 3  # triagem: pares (texto, "ok"/"aviso"/"erro")
PAPEL_APROVADA = Qt.ItemDataRole.UserRole + 4   # True, False ou None (sem caixa de aprovação)

CAMPOS_DO_ORIGINAL = ("Câmera", "Dimensões originais", "Tamanho original")
CAMPOS_DO_PNG = ("Dimensões exportadas", "Profundidade de cor", "Tamanho final", "Espaço de cor", "Metadados",
                 "Tempo de processamento")
_NOME_CURTO = {"Dimensões originais": "Dimensões", "Tamanho original": "Tamanho",
               "Dimensões exportadas": "Dimensões", "Profundidade de cor": "Cor",
               "Tamanho final": "Tamanho", "Espaço de cor": "Espaço", "Tempo de processamento": "Tempo"}


def botao(texto: str, acao: str, diametro: int = 30, abaixo: bool = True, dica: str = "",
          sobre_vidro: bool = False) -> BotaoOrbe:
    """Orbe da ação, sempre com o material registrado em ``icones.MATERIAL``."""
    b = BotaoOrbe(texto, icones.MATERIAL[acao], acao, diametro, abaixo, sobre_vidro)
    b.setToolTip(dica)
    return b


# ------------------------------------------------------------------ barra de ações
class BarraAcoes(QFrame):
    """Importar à esquerda; examinar o resultado e os painéis à direita."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("cabecalho")
        self.fotos = botao("Fotos", "adicionar", dica="Adicionar fotos .CR2 (Ctrl+O)")
        self.pasta = botao("Pasta", "pasta",
                           dica="Adicionar todos os .CR2 de uma pasta e das subpastas (Ctrl+Shift+O)")
        self.remover = botao("Remover", "remover",
                             dica="Tira da lista as fotos selecionadas (Del). O arquivo no disco não é apagado")
        self.comparar = botao("Comparar", "comparar",
                              dica="Comparar revelação × PNG: revela o CR2 de novo e confere com o PNG gravado")
        self.relatorio = botao("Relatório", "relatorio", dica="Relatório técnico da foto selecionada")
        self.destino = botao("Destino", "pasta", dica="Abrir a pasta de destino no Explorador")
        self.historico = botao("Histórico", "historico", dica="Conversões anteriores")
        self.tema = botao("Escuro", "lua")
        self.opcoes = botao("Opções", "opcoes", dica="Mostrar ou esconder o painel de opções")
        self.opcoes.setCheckable(True)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 3, 8, 3)
        h.setSpacing(4)
        for b in (self.fotos, self.pasta, self.remover):
            h.addWidget(b)
        h.addStretch(1)
        for b in (self.comparar, self.relatorio, self.destino, self.historico):
            h.addWidget(b)
        h.addWidget(_divisor())
        h.addWidget(self.tema)
        h.addWidget(self.opcoes)
        for b in self.findChildren(BotaoOrbe):
            b.setMinimumWidth(60)  # nomes curtos e longos ficam no mesmo ritmo

    def mostrar_tema(self, escuro: bool) -> None:
        """O botão diz para onde vai: no tema claro oferece o escuro, e vice-versa."""
        self.tema.setText("Claro" if escuro else "Escuro")
        self.tema.definir_simbolo("sol" if escuro else "lua")
        self.tema.setToolTip(f"Mudar para o tema {'claro' if escuro else 'escuro'} (Ctrl+T)")


def _divisor() -> QFrame:
    d = QFrame()
    d.setObjectName("divisor")
    d.setFixedWidth(1)
    return d


# ------------------------------------------------------------------ menu do logo
class MenuPrincipal(PainelFlutuante):
    """Aparência e atalhos do programa, abertos pelo logo da barra de título ou por F10."""

    def __init__(self, parent: QWidget, tema: str) -> None:
        super().__init__(parent)
        self.setAccessibleName("Menu do AeroRAW")
        self.tema = EscolhaDeTema([(t.chave, t.nome.removeprefix("Aero ").capitalize(), t.cores)
                                   for t in TEMAS.values()], tema)
        self.tema.amostras["simplificado"].setToolTip(
            "Sem brilhos nem gradientes, para computadores modestos.")
        self.moldura = ListaSuspensa()
        for modo, nome in vidro.MODOS.items():
            self.moldura.addItem(nome, modo)
        self.motivo = QLabel()
        self.motivo.setProperty("fraco", True)
        self.motivo.setWordWrap(True)
        self.motivo.hide()
        self.historico = ItemDeMenu("Histórico de conversões")
        self.destino = ItemDeMenu("Abrir a pasta de destino")
        self.sobre = ItemDeMenu("Sobre o AeroRAW")

        self.corpo.addWidget(self._secao("Tema"))
        self.corpo.addWidget(self.tema)
        linha = QHBoxLayout()
        rotulo = self._secao("&Moldura")
        rotulo.setBuddy(self.moldura)
        linha.addWidget(rotulo)
        linha.addWidget(self.moldura, 1)
        self.corpo.addSpacing(2)
        self.corpo.addLayout(linha)
        self.corpo.addWidget(self.motivo)
        risco = QFrame()
        risco.setObjectName("risco")
        risco.setFixedHeight(5)
        self.corpo.addWidget(risco)
        for item, icone in ((self.historico, "historico"), (self.destino, "pasta"), (self.sobre, "sobre")):
            item.setProperty("icone", icone)
            item.clicked.connect(self.close)  # antes da ação, que pode abrir outra janela
            self.corpo.addWidget(item)

    @staticmethod
    def _secao(texto: str) -> QLabel:
        rotulo = QLabel(texto)
        rotulo.setProperty("secao", True)
        return rotulo

    def atualizar(self, lustro: bool) -> None:
        for item in (self.historico, self.destino, self.sobre):
            item.setIcon(icones.icone(item.property("icone"), lustro))

    def explicar_moldura(self, motivo: str) -> None:
        self.motivo.setText(motivo)
        self.motivo.setVisible(bool(motivo))


# ------------------------------------------------------------------ tela vazia
class TelaVazia(QFrame):
    """Convite inicial, enquanto não há fotos."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("painel")
        self._logo = QLabel()
        titulo = QLabel("Arraste fotos CR2 ou pastas para cá")
        titulo.setObjectName("titulo")
        ou = QLabel("ou escolha no computador")
        ou.setProperty("fraco", True)
        self.fotos = botao("Escolher fotos", "adicionar", 56, dica="Adicionar fotos .CR2 (Ctrl+O)")
        self.pasta = botao("Escolher pasta", "pasta", 56,
                           dica="Adicionar todos os .CR2 de uma pasta e das subpastas (Ctrl+Shift+O)")
        nota = QLabel("Canon CR2 → PNG de 16 bits por canal.\nTudo acontece neste computador, sem internet.")
        nota.setProperty("fraco", True)
        self._nota = nota
        v = QVBoxLayout(self)
        v.addStretch(3)
        for peca, depois in ((self._logo, 14), (titulo, 2), (ou, 14)):
            v.addWidget(peca)
            v.addSpacing(depois)
        h = QHBoxLayout()
        h.setSpacing(20)
        h.addStretch(1)
        h.addWidget(self.fotos)
        h.addWidget(self.pasta)
        h.addStretch(1)
        v.addLayout(h)
        v.addSpacing(18)
        v.addWidget(nota)
        v.addStretch(4)
        for rotulo in (self._logo, titulo, ou, nota):
            rotulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rotulo.setWordWrap(rotulo is not self._logo)

    def resizeEvent(self, evento) -> None:  # noqa: N802
        super().resizeEvent(evento)
        # em janelas baixas, o espaço é dos botões
        self._logo.setVisible(self.height() >= 390)
        self._nota.setVisible(self.height() >= 390 or self.width() >= 440)

    def atualizar(self) -> None:
        self._logo.setPixmap(marca.pixmap(84, self.devicePixelRatioF()))


# ------------------------------------------------------------------ lista de fotos
class DesenhoDaFoto(QStyledItemDelegate):
    """Miniatura, nome, situação colorida, triagem e andamento. Desenha só as linhas visíveis (listas de 5000).

    A caixa no canto da miniatura aprova ou desaprova a foto (triagem); o clique nela sai por ``alternar``.
    """

    alternar = Signal(int)  # linha da lista

    _MINIATURA = QSize(72, 54)
    _SELO = 20
    _CAIXA = 16

    @classmethod
    def area_da_caixa(cls, item: QRect) -> QRect:
        """Onde a caixa é desenhada, dentro do retângulo do item."""
        return QRect(item.x() + 7, item.y() + 7, cls._CAIXA, cls._CAIXA)

    def editorEvent(self, evento, modelo, opcao, indice) -> bool:  # noqa: N802
        cliques = (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick)
        if (evento.type() in cliques and indice.data(PAPEL_APROVADA) is not None
                and evento.button() == Qt.MouseButton.LeftButton
                and self.area_da_caixa(opcao.rect).adjusted(-3, -3, 3, 3).contains(evento.position().toPoint())):
            if evento.type() == QEvent.Type.MouseButtonRelease:
                self.alternar.emit(indice.row())
            return True
        return super().editorEvent(evento, modelo, opcao, indice)

    def sizeHint(self, _opcao, _indice) -> QSize:  # noqa: N802 (nome do Qt)
        return QSize(160, self._MINIATURA.height() + 12)

    def paint(self, p: QPainter, opcao: QStyleOptionViewItem, indice) -> None:
        o = QStyleOptionViewItem(opcao)
        self.initStyleOption(o, indice)
        # o texto do modelo: em ``o.text`` o Qt troca as quebras de linha por outro caractere
        texto, icone = indice.data(Qt.ItemDataRole.DisplayRole) or "", QIcon(o.icon)
        o.text, o.icon = "", QIcon()
        o.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, o, p, o.widget)

        cores, r = tokens.atuais(), o.rect.adjusted(6, 6, -8, -6)
        quadro = QRect(r.topLeft(), self._MINIATURA)
        p.save()
        tamanhos = icone.availableSizes()
        if len(tamanhos) > 1:  # desenho (lendo, inválida…), e não uma foto
            meio = QRect(0, 0, 32, 32)
            meio.moveCenter(quadro.center())
            if indice.data(PAPEL_SITUACAO) == "erro":  # acompanha o tema, que pode mudar depois da leitura
                icone = icones.icone("erro", o.widget.property("lustro") is not False)
            icone.paint(p, meio)
            foto = meio
        else:
            tamanho = icone.actualSize(self._MINIATURA)
            foto = QRect(quadro.center() - QPointF(tamanho.width() / 2 - .5, tamanho.height() / 2 - .5).toPoint(),
                         tamanho)
            icone.paint(p, foto)
            p.setPen(QPen(QColor(0, 0, 0, 90), 1))
            p.drawRect(QRectF(foto).adjusted(-.5, -.5, .5, .5))
        situacao = indice.data(PAPEL_SITUACAO)
        if situacao and len(tamanhos) <= 1:
            selo = QRect(0, 0, self._SELO, self._SELO)
            selo.moveBottomRight(foto.bottomRight() + QPointF(5, 4).toPoint())
            icones.icone(situacao, o.widget.property("lustro") is not False).paint(p, selo)

        aprovada = indice.data(PAPEL_APROVADA)
        if aprovada is not None:
            self._desenhar_caixa(p, self.area_da_caixa(o.rect), aprovada, cores)

        nome, _, estado = texto.partition("\n")
        metrica, passo = o.fontMetrics, o.fontMetrics.lineSpacing()
        fracao = indice.data(PAPEL_FRACAO)
        # durante a conversão, a linha da triagem dá lugar à barra de andamento
        etiquetas = () if fracao is not None else tuple(indice.data(PAPEL_ETIQUETAS) or ())
        x = quadro.right() + 12
        largura = r.right() - x
        linhas = 1 + bool(estado) + bool(etiquetas)
        altura = passo * linhas + (8 if fracao is not None else 0)
        y = r.y() + (r.height() - altura) // 2
        p.setFont(o.font)
        alinhar = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        selecionada = bool(o.state & QStyle.StateFlag.State_Selected)
        p.setPen(QColor(cores["selecao_texto" if selecionada else "texto"]))
        p.drawText(QRect(x, y, largura, passo), alinhar,
                   metrica.elidedText(nome, Qt.TextElideMode.ElideMiddle, largura))  # "EOS_5D…9396.CR2"
        if estado:
            if situacao and len(tamanhos) <= 1:
                estado = estado.removeprefix("✔ ").removeprefix("✖ ")  # o selo já diz isso
            cor = cores[situacao] if situacao else cores["selecao_texto" if selecionada else "texto_fraco"]
            p.setPen(QColor(cor))
            livre = largura
            etapa, _, porcentagem = estado.rpartition(" ")
            if fracao is not None and etapa and porcentagem.endswith("%"):
                # à direita e sempre inteira: é a parte que muda
                p.drawText(QRect(x, y + passo, largura, passo),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, porcentagem)
                livre, estado = largura - metrica.horizontalAdvance(porcentagem) - 6, etapa.removesuffix("…")
            p.drawText(QRect(x, y + passo, livre, passo), alinhar,
                       metrica.elidedText(estado, Qt.TextElideMode.ElideRight, livre))
        if etiquetas:
            self._desenhar_etiquetas(p, QRect(x, y + passo * (linhas - 1), largura, passo), etiquetas, metrica,
                                     cores, selecionada)
        if fracao is not None:
            trilho = QRectF(x, y + 2 * passo + 4, largura, 4)
            p.fillRect(trilho, QColor(cores["barra_fundo1"]))
            p.fillRect(QRectF(trilho.x(), trilho.y(), trilho.width() * fracao, 4), QColor(cores["primario3"]))
        p.restore()

    @staticmethod
    def _desenhar_etiquetas(p: QPainter, area: QRect, etiquetas, metrica, cores, selecionada: bool) -> None:
        """Cada parte na cor do seu tipo, separadas por "·"; o que não couber vira reticências."""
        alinhar = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        neutra = QColor(cores["selecao_texto" if selecionada else "texto_fraco"])
        x, fim = area.x(), area.x() + area.width()
        for i, (texto, tipo) in enumerate(etiquetas):
            for trecho, cor in (([(" · ", neutra)] if i else []) + [(texto, QColor(cores[tipo]))]):
                sobra = fim - x
                if sobra <= 0:
                    return
                visivel = metrica.elidedText(trecho, Qt.TextElideMode.ElideRight, sobra)
                p.setPen(cor)
                p.drawText(QRect(x, area.y(), sobra, area.height()), alinhar, visivel)
                x += metrica.horizontalAdvance(visivel)

    @staticmethod
    def _desenhar_caixa(p: QPainter, area: QRect, marcada: bool, cores) -> None:
        """Caixa de aprovação, legível sobre qualquer foto: fundo próprio e borda."""
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        caixa = QRectF(area).adjusted(.5, .5, -.5, -.5)
        p.setPen(QPen(QColor(cores["ok" if marcada else "texto_fraco"]), 1.4))
        p.setBrush(QColor(cores["ok" if marcada else "superficie"]))
        p.drawRoundedRect(caixa, 3, 3)
        if marcada:
            p.setPen(QPen(QColor(cores["superficie"]), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            x, y, lado = caixa.x(), caixa.y(), caixa.width()
            p.drawPolyline([QPointF(x + lado * .22, y + lado * .52), QPointF(x + lado * .43, y + lado * .72),
                            QPointF(x + lado * .78, y + lado * .30)])
        p.restore()


def _encolhivel(caixa: ListaSuspensa) -> None:
    """A caixa não alarga o painel: o texto que não couber ganha reticências."""
    caixa.setSizeAdjustPolicy(ListaSuspensa.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    caixa.setMinimumContentsLength(8)


class ListaDeFotos(QListWidget):
    """A lista das fotos. O Espaço aprova ou desaprova as selecionadas, em vez de só mexer na seleção."""

    espaco = Signal()

    def keyPressEvent(self, evento) -> None:  # noqa: N802 (nome do Qt)
        if evento.key() == Qt.Key.Key_Space and evento.modifiers() == Qt.KeyboardModifier.NoModifier:
            if not evento.isAutoRepeat():
                self.espaco.emit()
            evento.accept()
            return
        super().keyPressEvent(evento)


class PainelFotos(QFrame):
    """A lista, com a triagem em volta: analisar em cima; filtro, sensibilidade e aprovadas depois de usada."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("painel")
        v = QVBoxLayout(self)
        v.setContentsMargins(1, 6, 1, 1)
        v.setSpacing(5)
        self.titulo = QLabel("Fotos")
        self.titulo.setProperty("secao", True)
        self.titulo.setContentsMargins(9, 0, 4, 0)
        self.analisar = botao("Analisar", "analisar", 22, False)
        self.avaliar = botao("Avaliar", "avaliar", 22, False,
                             dica="Avaliação por IA das fotos selecionadas, com um modelo deste computador "
                                  "(Ctrl+Shift+I). Opcional")
        v.addWidget(self.titulo)
        acoes = QHBoxLayout()  # linha própria: ao lado do título, os dois alargavam o painel
        acoes.setContentsMargins(4, 0, 4, 0)
        acoes.addWidget(self.analisar)
        acoes.addStretch(1)
        acoes.addWidget(self.avaliar)
        v.addLayout(acoes)

        self.filtro = ListaSuspensa()
        self.filtro.setAccessibleName("Filtro da lista")
        for chave, nome in FILTROS:
            self.filtro.addItem(nome, chave)
            self.filtro.setItemData(self.filtro.count() - 1, DICAS_DOS_FILTROS.get(chave), Qt.ItemDataRole.ToolTipRole)
        _encolhivel(self.filtro)
        linha = QHBoxLayout()
        linha.setContentsMargins(6, 0, 6, 0)
        linha.addWidget(self.filtro)
        v.addLayout(linha)
        self.lista = ListaDeFotos()
        self.lista.setObjectName("fotos")
        self.lista.setItemDelegate(DesenhoDaFoto(self.lista))
        self.lista.setIconSize(QSize(72, 54))
        self.lista.setAccessibleName("Fotos adicionadas")
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # várias fotos de uma vez com Ctrl, Shift ou Ctrl+A
        self.lista.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lista.setUniformItemSizes(True)
        v.addWidget(self.lista, 1)

        self.sensibilidade = ListaSuspensa()
        self.sensibilidade.setAccessibleName("Sensibilidade da triagem")
        for chave, nome in SENSIBILIDADES:
            self.sensibilidade.addItem(nome, chave)
        _encolhivel(self.sensibilidade)
        self.sensibilidade.setToolTip("Quanto maior, mais fotos o programa marca como borradas ou de olhos "
                                      "fechados. Trocar não analisa de novo.")
        self.converter_aprovadas = botao("Converter aprovadas", "converter", 26, False,
                                         dica="Converte só as fotos com a caixa marcada, sem repetir o que já "
                                              "saiu com estas opções")
        self.rodape = QWidget()
        baixo = QVBoxLayout(self.rodape)
        baixo.setContentsMargins(6, 0, 6, 3)
        baixo.setSpacing(1)
        baixo.addWidget(self.sensibilidade)
        baixo.addWidget(self.converter_aprovadas, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(self.rodape)
        self.mostrar_triagem(False)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        # nunca menos que 200, nem menos que o botão de cima e o de baixo pedem (fonte e escala variam)
        conteudo = super().minimumSizeHint()
        return QSize(max(200, conteudo.width()), conteudo.height())

    def mostrar_triagem(self, sim: bool) -> None:
        """Filtro, sensibilidade e "Converter aprovadas" só aparecem depois de a triagem ser usada."""
        self.filtro.setVisible(sim)
        self.rodape.setVisible(sim)


# ------------------------------------------------------------------ prévia e dados
class PainelPrevia(QFrame):
    """Visor, situação e dados. O bloco do PNG só aparece depois de a foto ser convertida."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("painel")
        self.setMinimumWidth(300)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(4)
        self.visor = Visor("Nenhuma foto selecionada")
        # com 110, os dados do PNG ficavam espremidos na janela mínima
        self.visor.setMinimumSize(200, 80)
        v.addWidget(self.visor, 1)
        self.legenda = RotuloElidido(LEGENDA_CURTA)
        self.legenda.setProperty("fraco", True)
        self.legenda.setToolTip(LEGENDA_PREVIA)
        v.addWidget(self.legenda)
        v.addSpacing(4)

        self.campos: dict[str, QLabel] = {}
        arquivo = RotuloElidido(copiavel=True)
        arquivo.setProperty("secao", True)
        situacao = QLabel()
        situacao.setWordWrap(True)
        situacao.setTextFormat(Qt.TextFormat.PlainText)
        situacao.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        triagem = RotuloElidido(linhas=2, copiavel=True)
        triagem.hide()
        self.campos["Arquivo"], self.campos["Situação"] = arquivo, situacao
        self.campos["Triagem"] = triagem
        v.addWidget(arquivo)
        v.addWidget(situacao)
        v.addWidget(triagem)
        v.addSpacing(4)

        dados = QHBoxLayout()
        dados.setSpacing(16)
        self.original = self._bloco("Original CR2", CAMPOS_DO_ORIGINAL)
        self.png = self._bloco("PNG gerado", CAMPOS_DO_PNG)
        dados.addWidget(self.original, 4)
        dados.addWidget(self.png, 5)
        v.addLayout(dados)
        for nome, campo in self.campos.items():
            campo.setAccessibleDescription(nome)

    def _bloco(self, titulo: str, nomes: tuple[str, ...]) -> QWidget:
        bloco = QWidget()
        bloco.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        f = QFormLayout(bloco)
        f.setContentsMargins(0, 0, 0, 0)
        f.setVerticalSpacing(1)
        f.setHorizontalSpacing(8)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        cabeca = QLabel(titulo)
        cabeca.setProperty("secao", True)
        f.addRow(cabeca)
        for nome in nomes:
            rotulo, valor = QLabel(_NOME_CURTO.get(nome, nome)), RotuloElidido("—", copiavel=True)
            rotulo.setProperty("fraco", True)
            self.campos[nome] = valor
            f.addRow(rotulo, valor)
        return bloco


# ------------------------------------------------------------------ doca
class Doca(QWidget):
    """O que está acontecendo (mostrador) e as ações de converter, dentro do vidro de baixo."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("doca")
        h = QHBoxLayout(self)
        h.setContentsMargins(5, 6, 2, 0)
        h.setSpacing(2)
        mostrador = QFrame()
        mostrador.setObjectName("mostrador")
        self.mostrador = mostrador
        dentro = QHBoxLayout(mostrador)
        dentro.setContentsMargins(10, 4, 12, 4)
        dentro.setSpacing(10)
        self.selo = QLabel()
        self.selo.setFixedSize(32, 32)
        dentro.addWidget(self.selo)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        dentro.addLayout(textos, 1)
        self.mensagem = RotuloElidido(linhas=2)
        self.saida = RotuloElidido()
        self.saida.setProperty("fraco", True)
        textos.addStretch(1)
        textos.addWidget(self.mensagem)
        textos.addWidget(self.saida)

        # Duas barras: a da foto em processamento e a do lote inteiro
        self.progresso = QWidget()
        grade = QGridLayout(self.progresso)
        grade.setContentsMargins(0, 0, 0, 0)
        grade.setVerticalSpacing(1)
        grade.setHorizontalSpacing(10)
        self.rotulo_foto, self.rotulo_geral = RotuloElidido(), RotuloElidido()
        self.barra_foto, self.barra_geral = QProgressBar(), QProgressBar()
        for linha, (rotulo, barra, nome) in enumerate((
                (self.rotulo_foto, self.barra_foto, "Progresso da foto atual"),
                (self.rotulo_geral, self.barra_geral, "Progresso geral"))):
            barra.setRange(0, 1000)
            barra.setTextVisible(False)
            barra.setAccessibleName(nome)
            grade.addWidget(rotulo, linha, 0)
            grade.addWidget(barra, linha, 1)
        grade.setColumnStretch(0, 1)
        grade.setColumnStretch(1, 1)
        self.progresso.hide()
        textos.addWidget(self.progresso)
        textos.addStretch(1)
        h.addWidget(mostrador, 1)
        h.addSpacing(4)

        self.cancelar = botao("Cancelar", "cancelar", 44, False, sobre_vidro=True,
                              dica="Para a fila. O que já foi convertido fica; nenhum PNG incompleto é deixado.")
        self.converter = botao("Converter selecionada", "converter", 32, False, sobre_vidro=True,
                               dica="Converte as fotos selecionadas, mesmo as já convertidas (Ctrl+Enter)")
        self.todas = botao("Converter todas", "converter", 48, False, sobre_vidro=True,
                           dica="Converte a lista inteira, sem repetir o que já saiu com estas opções "
                                "(Ctrl+Shift+Enter)")
        for b in (self.cancelar, self.converter, self.todas):
            h.addWidget(b)

    def em_andamento(self, sim: bool, cancelavel: bool) -> None:
        """Durante o lote, Cancelar ocupa o lugar dos botões de converter."""
        self.progresso.setVisible(sim)
        self.saida.setVisible(not sim)
        self.mensagem.definir_linhas(1 if sim else 2)
        self.cancelar.setVisible(cancelavel)
        self.converter.setVisible(not cancelavel)
        self.todas.setVisible(not cancelavel)

    def mostrar_selo(self, nome: str | None, lustro: bool) -> None:
        self.selo.setVisible(nome is not None)
        if nome is not None:
            self.selo.setPixmap(icones.para_tela(nome, 32, self.devicePixelRatioF(), lustro))


# ------------------------------------------------------------------ arrastar e soltar
class RealceDeSoltar(QWidget):
    """Aviso por cima do conteúdo enquanto fotos são arrastadas sobre a janela."""

    def __init__(self, pai: QWidget) -> None:
        super().__init__(pai)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def mostrar(self, sim: bool) -> None:
        if sim:
            self.setGeometry(self.parentWidget().rect())
            self.raise_()
        self.setVisible(sim)

    def paintEvent(self, _evento) -> None:  # noqa: N802
        cores = tokens.atuais()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        veu = QColor(cores["superficie"])
        veu.setAlphaF(.94)  # o que está atrás não pode competir com o aviso
        p.fillRect(self.rect(), veu)
        p.setPen(QPen(QColor(cores["destaque"]), 3, Qt.PenStyle.DashLine))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(12, 12, -12, -12), 10, 10)
        lado = 64
        meio = QRectF(self.rect()).center()
        p.drawPixmap(QPointF(meio.x() - lado / 2, meio.y() - lado),
                     icones.para_tela("adicionar", lado, self.devicePixelRatioF()))
        fonte = self.font()
        fonte.setPointSizeF(15)
        p.setFont(fonte)
        p.setPen(QColor(cores["texto"]))
        p.drawText(QRectF(0, meio.y() + 10, self.width(), 40), Qt.AlignmentFlag.AlignCenter,
                   "Solte para adicionar à lista")
        p.end()
