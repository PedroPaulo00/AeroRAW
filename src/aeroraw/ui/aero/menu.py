"""Painel flutuante de vidro escuro (menu do logo) e as peças que ele usa (D-41).

A borda azul-petróleo, o degradê diagonal e o raio vêm do painel do kit (seção 7H); a composição é do
projeto: uma coluna só, com aparência em cima e atalhos embaixo. O miolo é opaco, nas cores do tema.
É uma janela ``Popup`` do Qt: clicar fora ou apertar Esc a fecha, e o foco volta para onde estava.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import tokens

SOMBRA = 12                 # margem transparente em volta, onde a sombra é desenhada
_BORDA, _RAIO = 7, 7


class PainelFlutuante(QWidget):
    """Conteúdo em ``corpo``. ``abrir_em`` posiciona o painel sem sair da tela."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._acionador: QWidget | None = None
        miolo = QFrame()
        miolo.setObjectName("miolo")
        fora = QVBoxLayout(self)
        margem = SOMBRA + _BORDA
        fora.setContentsMargins(margem, margem, margem, margem)
        fora.addWidget(miolo)
        self.corpo = QVBoxLayout(miolo)
        self.corpo.setContentsMargins(10, 10, 10, 10)
        self.corpo.setSpacing(6)

    def abrir_em(self, acionador: QWidget, canto: QPoint) -> None:
        """``canto``: onde fica o canto superior esquerdo VISÍVEL, em coordenadas da tela."""
        self._acionador = acionador
        self.ensurePolished()
        self.adjustSize()
        tela = (QGuiApplication.screenAt(canto) or acionador.screen()).availableGeometry()
        visivel = QRect(canto, self.size() - QSize(2 * SOMBRA, 2 * SOMBRA))
        x = max(tela.left(), min(visivel.x(), tela.right() - visivel.width()))
        y = max(tela.top(), min(visivel.y(), tela.bottom() - visivel.height()))
        self.move(x - SOMBRA, y - SOMBRA)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay, False)
        self.show()

    def mousePressEvent(self, evento) -> None:  # noqa: N802 (nome do Qt)
        ponto = evento.globalPosition().toPoint()
        if not self.rect().adjusted(SOMBRA, SOMBRA, -SOMBRA, -SOMBRA).contains(evento.position().toPoint()):
            a = self._acionador
            if a is not None and a.rect().contains(a.mapFromGlobal(ponto)):
                # o clique que fecha não pode ser repetido no botão, que abriria o painel de novo
                self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
            self.close()
            return
        super().mousePressEvent(evento)

    def keyPressEvent(self, evento) -> None:  # noqa: N802
        tecla = evento.key()
        if tecla == Qt.Key.Key_F10:  # a mesma tecla que abre; do Esc cuida o Qt
            self.close()
        elif tecla in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self.focusNextPrevChild(tecla == Qt.Key.Key_Down)
        else:
            super().keyPressEvent(evento)

    def paintEvent(self, _evento) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        painel = QRectF(self.rect()).adjusted(SOMBRA, SOMBRA, -SOMBRA, -SOMBRA)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(SOMBRA, 0, -1):  # sombra suave para baixo, sem filtro de desfoque
            p.setBrush(QColor(0, 0, 0, 5 + (SOMBRA - i)))
            p.drawRoundedRect(painel.adjusted(-i, -i + 3, i, min(i + 2, SOMBRA - 1)), _RAIO + i, _RAIO + i)
        g = QLinearGradient(painel.topLeft(), painel.bottomRight())
        for posicao, cor in ((0, "#448EA7"), (.5, "#12374B"), (1, "#285D77")):
            g.setColorAt(posicao, QColor(cor))
        p.setBrush(g)
        p.setPen(QPen(QColor("#173747"), 1))
        p.drawRoundedRect(painel.adjusted(.5, .5, -.5, -.5), _RAIO, _RAIO)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        p.drawRoundedRect(painel.adjusted(1.5, 1.5, -1.5, -1.5), _RAIO - 1, _RAIO - 1)
        p.end()


class ItemDeMenu(QAbstractButton):
    """Uma linha do menu: ícone, texto e, à direita, o atalho do teclado."""

    _ICONE, _ALTURA = 24, 36

    def __init__(self, texto: str, atalho: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setText(texto)
        self.atalho = atalho
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setObjectName("itemDeMenu")

    def sizeHint(self) -> QSize:  # noqa: N802
        self.ensurePolished()
        fm = self.fontMetrics()
        extra = fm.horizontalAdvance(self.atalho) + 18 if self.atalho else 0
        return QSize(self._ICONE + 34 + fm.horizontalAdvance(self.text()) + extra, self._ALTURA)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def keyPressEvent(self, evento) -> None:  # noqa: N802
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        elif evento.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Escape):
            evento.ignore()  # quem anda entre os itens é o painel
        else:
            super().keyPressEvent(evento)

    def paintEvent(self, _evento) -> None:  # noqa: N802
        cores = tokens.atuais()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        if self.isEnabled() and (self.underMouse() or self.hasFocus()):
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            g.setColorAt(0, QColor(cores["selecao1"]))
            g.setColorAt(1, QColor(cores["selecao2"]))
            p.setBrush(g)
            p.setPen(QPen(QColor(cores["destaque" if self.hasFocus() else "selecao_borda"]), 1))
            p.drawRoundedRect(r, 3, 3)
        lado = self._ICONE
        if not self.isEnabled():
            p.setOpacity(.4)
        self.icon().paint(p, QRect(8, (self.height() - lado) // 2, lado, lado))
        p.setOpacity(1)
        centro = Qt.AlignmentFlag.AlignVCenter
        p.setPen(QColor(cores["texto" if self.isEnabled() else "desativado"]))
        p.drawText(self.rect().adjusted(lado + 18, 0, -8, 0), Qt.AlignmentFlag.AlignLeft | centro, self.text())
        if self.atalho:
            p.setPen(QColor(cores["texto_fraco"]))
            p.drawText(self.rect().adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignRight | centro, self.atalho)
        p.end()


class _Amostra(QRadioButton):
    """Miniatura de uma janela nas cores de um tema, com o nome embaixo."""

    def __init__(self, chave: str, nome: str, cores: dict[str, str]) -> None:
        super().__init__(nome)
        self.chave, self._cores = chave, cores
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        self.ensurePolished()
        return QSize(max(84, self.fontMetrics().horizontalAdvance(self.text()) + 14),
                     60 + self.fontMetrics().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def hitButton(self, ponto) -> bool:  # noqa: N802
        return self.rect().contains(ponto)

    def paintEvent(self, _evento) -> None:  # noqa: N802
        tema, c = tokens.atuais(), self._cores
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.isChecked() or self.underMouse():
            p.setPen(QPen(QColor(tema["destaque" if self.isChecked() else "realce_borda"]), 1))
            p.setBrush(QColor(tema["selecao2" if self.isChecked() else "realce"]))
            p.drawRoundedRect(r, 4, 4)
        if self.hasFocus():
            p.setPen(QPen(QColor(tema["destaque"]), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 4, 4)

        altura_do_nome = self.fontMetrics().height()
        w = QRectF(7, 7, self.width() - 14, self.height() - 20 - altura_do_nome)
        p.setPen(QPen(QColor("#2C5263"), 1))
        p.setBrush(QColor("#8FD3DE" if c["selecao1"] != c["selecao2"] else "#62BDBD"))
        p.drawRoundedRect(w.adjusted(.5, .5, -.5, -.5), 3, 3)
        dentro = w.adjusted(3, 8, -3, -3)
        p.fillRect(dentro, QColor(c["superficie"]))
        p.fillRect(QRectF(dentro.x(), dentro.y(), dentro.width() * .34, dentro.height()), QColor(c["fundo1"]))
        x, largura = dentro.x() + dentro.width() * .42, dentro.width() * .5
        p.fillRect(QRectF(x, dentro.y() + 5, largura, 2), QColor(c["texto"]))
        p.fillRect(QRectF(x, dentro.y() + 10, largura * .75, 2), QColor(c["texto_fraco"]))
        p.fillRect(QRectF(x, dentro.bottom() - 8, largura * .55, 4), QColor(c["primario3"]))

        p.setPen(QColor(tema["selecao_texto" if self.isChecked() else "texto"]))
        nome = QFontMetrics(self.font()).elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width() - 6)
        p.drawText(QRectF(0, self.height() - altura_do_nome - 7, self.width(), altura_do_nome),
                   Qt.AlignmentFlag.AlignCenter, nome)
        p.end()


class EscolhaDeTema(QWidget):
    """Os temas lado a lado. ``escolhido`` só é emitido quando o usuário muda a escolha."""

    escolhido = Signal(str)

    def __init__(self, temas: list[tuple[str, str, dict[str, str]]], atual: str) -> None:
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self._grupo = QButtonGroup(self)
        self.amostras: dict[str, _Amostra] = {}
        for chave, nome, cores in temas:
            a = _Amostra(chave, nome, cores)
            a.setAccessibleDescription("Tema da janela")
            self.amostras[chave] = a
            self._grupo.addButton(a)
            h.addWidget(a)
        self.mostrar(atual)
        self._grupo.buttonToggled.connect(lambda b, ligado: self.escolhido.emit(b.chave) if ligado else None)

    def atual(self) -> str:
        return self._grupo.checkedButton().chave

    def mostrar(self, chave: str) -> None:
        """Marca o tema em uso sem avisar que foi escolhido."""
        antes = self._grupo.blockSignals(True)
        self.amostras[chave].setChecked(True)
        self._grupo.blockSignals(antes)

    def focar(self) -> None:
        self._grupo.checkedButton().setFocus(Qt.FocusReason.PopupFocusReason)
