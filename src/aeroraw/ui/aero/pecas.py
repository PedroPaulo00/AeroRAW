"""Peças de interface que o Qt não tem prontas: texto com reticências, cartão de opção e seção recolhível.

As cores vêm da folha de estilo (``folha``) ou de ``tokens.atuais()``; nada aqui conhece o programa.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPalette,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QLineEdit,
    QMenu,
    QRadioButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStyleOptionComboBox,
    QStyleOptionFrame,
    QStylePainter,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from . import tokens


def quebrar(texto: str, fonte: QFont, largura: float, linhas: int) -> tuple[list[str], bool]:
    """O texto em até ``linhas`` linhas, a última com reticências. O segundo valor diz se algo foi cortado."""
    composicao = QTextLayout(texto, fonte)
    opcao = QTextOption()
    opcao.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    composicao.setTextOption(opcao)
    metrica = QFontMetrics(fonte)
    prontas: list[str] = []
    composicao.beginLayout()
    while True:
        linha = composicao.createLine()
        if not linha.isValid():
            break
        linha.setLineWidth(max(1.0, largura))
        inicio = linha.textStart()
        if len(prontas) == linhas - 1:
            resto = texto[inicio:]
            ultima = metrica.elidedText(resto, Qt.TextElideMode.ElideRight, int(largura))
            prontas.append(ultima)
            composicao.endLayout()
            return prontas, ultima != resto
        prontas.append(texto[inicio:inicio + linha.textLength()].rstrip())
    composicao.endLayout()
    return prontas, False


class RotuloElidido(QLabel):
    """Texto simples em até ``linhas`` linhas. Se não couber, reticências e o texto inteiro na dica.

    Nunca empurra os vizinhos: a largura mínima é pequena e a altura, fixa. ``copiavel``: menu do botão
    direito que copia o texto inteiro (o texto desenhado aqui não pode ser selecionado com o mouse).
    """

    def __init__(self, texto: str = "", linhas: int = 1, copiavel: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.linhas, self.copiavel = linhas, copiavel
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(texto)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def definir_linhas(self, linhas: int) -> None:
        if linhas != self.linhas:
            self.linhas = linhas
            self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        self.ensurePolished()
        return QSize(120, self.linhas * self.fontMetrics().lineSpacing())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, self.sizeHint().height())

    def event(self, evento) -> bool:
        if evento.type() == QEvent.Type.ToolTip and not self.toolTip():
            _, cortado = quebrar(self.text(), self.font(), self.contentsRect().width(), self.linhas)
            if cortado:
                QToolTip.showText(evento.globalPos(), self.text(), self)
            else:
                QToolTip.hideText()
                evento.ignore()
            return True
        return super().event(evento)

    def contextMenuEvent(self, evento) -> None:  # noqa: N802
        if not self.copiavel or not self.text():
            evento.ignore()
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction("Copiar", lambda texto=self.text(): QGuiApplication.clipboard().setText(texto))
        menu.popup(evento.globalPos())

    def paintEvent(self, _evento) -> None:  # noqa: N802
        area = self.contentsRect()
        linhas, _ = quebrar(self.text(), self.font(), area.width(), self.linhas)
        passo = self.fontMetrics().lineSpacing()
        p = QPainter(self)
        p.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        y = area.y() + (area.height() - passo * len(linhas)) / 2 + self.fontMetrics().ascent()
        for i, linha in enumerate(linhas):
            p.drawText(QPointF(area.x(), y + i * passo), linha)
        p.end()


class ListaSuspensa(QComboBox):
    """``QComboBox`` que mostra reticências, em vez de cortar a letra, e a opção inteira na dica."""

    def _largura_do_texto(self) -> int:
        opcao = QStyleOptionComboBox()
        self.initStyleOption(opcao)
        return self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, opcao,
                                           QStyle.SubControl.SC_ComboBoxEditField, self).width() - 4

    def showPopup(self) -> None:  # noqa: N802
        # a lista aberta pode ser mais larga que a caixa: nela, toda opção aparece inteira
        maior = max((self.fontMetrics().horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        self.view().setMinimumWidth(max(self.width(), maior + 36))
        super().showPopup()

    def event(self, evento) -> bool:
        if evento.type() == QEvent.Type.ToolTip and not self.toolTip():
            dica = self.itemData(self.currentIndex(), Qt.ItemDataRole.ToolTipRole)
            cortado = self.fontMetrics().horizontalAdvance(self.currentText()) > self._largura_do_texto()
            partes = [self.currentText()] if cortado else []
            if dica:
                partes.append(dica)
            if partes:
                QToolTip.showText(evento.globalPos(), "\n".join(partes), self)
                return True
        return super().event(evento)

    def paintEvent(self, _evento) -> None:  # noqa: N802
        p, opcao = QStylePainter(self), QStyleOptionComboBox()
        self.initStyleOption(opcao)
        opcao.currentText = self.fontMetrics().elidedText(opcao.currentText, Qt.TextElideMode.ElideRight,
                                                          self._largura_do_texto())
        p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opcao)
        p.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opcao)
        p.end()


class CampoDeCaminho(QLineEdit):
    """Caminho só para leitura. Se não couber, as reticências ficam no COMEÇO: o fim é o que o identifica.

    Com o foco, volta a ser um campo comum, para percorrer e copiar o texto inteiro.
    """

    def __init__(self, texto: str = "", parent: QWidget | None = None) -> None:
        super().__init__(texto, parent)
        self.setReadOnly(True)

    def _area_do_texto(self, opcao: QStyleOptionFrame) -> QRect:
        # 2: a margem que o próprio Qt deixa antes da primeira letra
        return self.style().subElementRect(QStyle.SubElement.SE_LineEditContents, opcao, self).adjusted(2, 0, -2, 0)

    def paintEvent(self, evento) -> None:  # noqa: N802
        opcao = QStyleOptionFrame()
        self.initStyleOption(opcao)
        area = self._area_do_texto(opcao)
        if self.hasFocus() or self.fontMetrics().horizontalAdvance(self.text()) <= area.width():
            super().paintEvent(evento)
            return
        p = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelLineEdit, opcao, p, self)
        p.setPen(self.palette().color(QPalette.ColorRole.Text))
        p.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
                   self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideLeft, area.width()))
        p.end()


class CartaoOpcao(QRadioButton):
    """Botão de opção em forma de cartão: nome, o que ele produz e uma linha de explicação.

    Continua sendo um ``QRadioButton`` (grupo, setas do teclado, leitor de tela): só a pintura e a área
    de clique mudam. Fundo, borda e estados vêm da folha de estilo.
    """

    _MARGEM, _INDICADOR = 10, 24

    def __init__(self, nome: str, resultado: str, descricao: str, parent: QWidget | None = None) -> None:
        super().__init__(nome, parent)
        self.resultado, self.descricao = resultado, descricao
        self.setAccessibleDescription(f"{resultado}. {descricao}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def definir_resultado(self, resultado: str) -> None:
        if resultado != self.resultado:
            self.resultado = resultado
            self.setAccessibleDescription(f"{resultado}. {self.descricao}")
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        self.ensurePolished()
        return QSize(250, 3 * self.fontMetrics().lineSpacing() + 2 * self._MARGEM - 4)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(180, self.sizeHint().height())

    def hitButton(self, ponto) -> bool:  # noqa: N802
        return self.rect().contains(ponto)  # o cartão inteiro

    def event(self, evento) -> bool:
        if evento.type() == QEvent.Type.ToolTip and not self.toolTip():
            largura = self._area_do_texto().width()
            cortados = [t for t in (self.resultado, self.descricao)
                        if self.fontMetrics().horizontalAdvance(t) > largura]
            if cortados:
                QToolTip.showText(evento.globalPos(), "\n".join(cortados), self)
                return True
        return super().event(evento)

    def _area_do_texto(self) -> QRect:
        m = self._MARGEM
        return self.rect().adjusted(m + self._INDICADOR, m - 2, -m, -(m - 2))

    def paintEvent(self, _evento) -> None:  # noqa: N802
        p = QPainter(self)
        estilo, opcao = self.style(), QStyleOptionButton()
        self.initStyleOption(opcao)
        estilo.drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opcao, p, self)
        indicador = QStyleOptionButton(opcao)
        area, passo = self._area_do_texto(), self.fontMetrics().lineSpacing()
        indicador.rect = QRect(self._MARGEM, area.y() + (passo - 15) // 2 + 1, 15, 15)
        estilo.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorRadioButton, indicador, p, self)

        cores, ativo = tokens.atuais(), self.isEnabled()
        forte = QFont(self.font())
        forte.setWeight(QFont.Weight.DemiBold)  # nunca Bold: viraria Segoe UI Black (D-38)
        linhas = ((self.text(), forte, "titulo"), (self.resultado, self.font(), "texto"),
                  (self.descricao, self.font(), "texto_fraco"))
        for i, (texto, fonte, cor) in enumerate(linhas):
            p.setFont(fonte)
            p.setPen(QColor(cores[cor if ativo else "desativado"]))
            texto = QFontMetrics(fonte).elidedText(texto, Qt.TextElideMode.ElideRight, area.width())
            p.drawText(QRectF(area.x(), area.y() + i * passo, area.width() + 1, passo),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine, texto)
        p.end()


class Secao(QWidget):
    """Título com seta que mostra ou esconde o conteúdo; recolhida, mostra um resumo no lugar dele."""

    def __init__(self, titulo: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 4, 0, 0)
        raiz.setSpacing(2)
        self.botao = QToolButton()
        self.botao.setObjectName("secao")
        self.botao.setText(titulo)
        self.botao.setCheckable(True)
        self.botao.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.botao.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.botao.toggled.connect(self._alternar)
        raiz.addWidget(self.botao)
        self.resumo = QLabel()
        self.resumo.setWordWrap(True)
        self.resumo.setProperty("fraco", True)
        self.resumo.setContentsMargins(22, 0, 4, 4)
        raiz.addWidget(self.resumo)
        self.corpo = QWidget()
        self.corpo.setLayout(QVBoxLayout())
        self.corpo.layout().setContentsMargins(0, 0, 0, 0)
        raiz.addWidget(self.corpo)
        self._alternar(False)

    @property
    def aberta(self) -> bool:
        return self.botao.isChecked()

    def abrir(self, sim: bool) -> None:
        self.botao.setChecked(sim)

    def _alternar(self, aberta: bool) -> None:
        self.botao.setArrowType(Qt.ArrowType.DownArrow if aberta else Qt.ArrowType.RightArrow)
        self.corpo.setVisible(aberta)
        self.resumo.setVisible(not aberta)
