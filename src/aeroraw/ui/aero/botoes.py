"""``BotaoOrbe``: ação de destaque com um orbe do kit e o rótulo sempre visível.

É um ``QPushButton`` comum (texto, sinal ``clicked``, teclado, nome acessível, desativado): só a
pintura muda. O disco vem pronto da memória; a animação existe apenas enquanto o ponteiro entra,
sai ou aperta (220 ms) e não existe se o Windows estiver com as animações desligadas.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from . import moldura, movimento, orbes, simbolos, tokens

# (escala, deslocamento vertical em unidades do kit) por estado — seção 5 do manual
_REPOUSO, _SOBRE, _APERTADO = (1.0, 0.0), (1.07, -3.0), (0.94, 0.0)
_OPACIDADE_DESATIVADO = 0.38
_OPACIDADE_DO_ROTULO_DESATIVADO = 0.60
PROPRIEDADE_CHAPADO = "aeroChapado"  # no QApplication: o tema Simplificado pede discos sem degradê
_TECLADO = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)


class BotaoOrbe(QPushButton):
    def __init__(self, texto: str, material: str, simbolo: str, diametro: int = 40, abaixo: bool = False,
                 sobre_vidro: bool = False, parent: QWidget | None = None) -> None:
        """``abaixo``: rótulo sob o orbe; senão, à direita dele.

        ``sobre_vidro``: rótulo preto com o halo branco do título da janela, legível sobre o que aparecer
        através do vidro em qualquer tema.
        """
        super().__init__(texto, parent)
        self._sobre_vidro = sobre_vidro
        if material not in orbes.MATERIAIS or simbolo not in simbolos.SIMBOLOS:
            raise ValueError(f"orbe desconhecido: {material}/{simbolo}")
        self.material, self.simbolo, self.diametro, self._abaixo = material, simbolo, diametro, abaixo
        self._atual = _REPOUSO
        self._animacao: QVariantAnimation | None = None
        self._foco_visivel = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def definir_simbolo(self, simbolo: str) -> None:
        if simbolo not in simbolos.SIMBOLOS:
            raise ValueError(f"símbolo desconhecido: {simbolo}")
        self.simbolo = simbolo
        self.update()

    # ------------------------------------------------------------------ geometria
    def _folga(self) -> int:
        """Espaço em volta do disco para a sombra e para crescer ao passar o ponteiro."""
        return round(self.diametro * 0.17)

    def sizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        self.ensurePolished()  # sem isto, a largura sai da fonte de antes do tema e o rótulo é cortado
        lado = self.diametro + 2 * self._folga()
        fm = self.fontMetrics()
        largura = fm.horizontalAdvance(self.text().replace("&", "")) if self.text() else 0
        if self._abaixo:
            return QSize(max(lado, largura + 12), lado + (fm.height() + 4 if largura else 0))
        # sobre o vidro, o halo do rótulo também precisa caber
        sobra = moldura.MARGEM_HALO if self._sobre_vidro else 12
        return QSize(lado + (largura + sobra if largura else 0), max(lado, fm.height() + 8))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def _areas(self) -> tuple[QPointF, QRectF]:
        """Canto do disco em repouso e área do rótulo."""
        folga, d = self._folga(), self.diametro
        if self._abaixo:
            altura = self.fontMetrics().height() if self.text() else 0
            topo = (self.height() - (d + 2 * folga + altura)) / 2 + folga
            return (QPointF((self.width() - d) / 2, topo),
                    QRectF(0, topo + d + folga * 0.7, self.width(), altura + 2))
        canto = QPointF(folga, (self.height() - d) / 2)
        x = canto.x() + d + folga * 0.7 + 4
        return canto, QRectF(x, 0, self.width() - x, self.height())

    # ------------------------------------------------------------------ estado e movimento
    def _alvo(self) -> tuple[float, float]:
        if not self.isEnabled() or movimento.reduzido():
            return _REPOUSO
        return _APERTADO if self.isDown() else _SOBRE if self.underMouse() else _REPOUSO

    def _mover(self) -> None:
        alvo = self._alvo()
        if self._animacao is None:
            if alvo == self._atual:
                return
            self._animacao = QVariantAnimation(self)
            self._animacao.setDuration(movimento.DURACAO_ORBE_MS)
            self._animacao.setEasingCurve(movimento.curva())
            self._animacao.valueChanged.connect(self._quadro)
        elif self._animacao.endValue() == QPointF(*alvo):
            return  # já está indo para lá (ou já chegou)
        self._animacao.stop()
        if movimento.reduzido():
            self._atual = alvo
            self._animacao = None
            self.update()
            return
        self._animacao.setStartValue(QPointF(*self._atual))
        self._animacao.setEndValue(QPointF(*alvo))
        self._animacao.start()

    def _quadro(self, valor: QPointF) -> None:
        self._atual = (valor.x(), valor.y())
        self.update()

    def event(self, evento) -> bool:
        resultado = super().event(evento)
        if evento.type() in (evento.Type.HoverEnter, evento.Type.HoverLeave, evento.Type.MouseButtonPress,
                             evento.Type.MouseButtonRelease, evento.Type.KeyPress, evento.Type.KeyRelease,
                             evento.Type.EnabledChange):
            self._mover()
        return resultado

    def focusInEvent(self, evento) -> None:  # noqa: N802
        self._foco_visivel = evento.reason() in _TECLADO
        super().focusInEvent(evento)

    def focusOutEvent(self, evento) -> None:  # noqa: N802
        self._foco_visivel = False
        super().focusOutEvent(evento)

    # ------------------------------------------------------------------ pintura
    def _rotulo_com_halo(self, p: QPainter, rotulo: QRectF) -> None:
        densidade = self.devicePixelRatioF()
        imagem = moldura.titulo_com_halo(self.text(), self.font().toString(), densidade)
        largura, altura = imagem.width() / densidade, imagem.height() / densidade
        x = rotulo.center().x() - largura / 2 if self._abaixo else rotulo.x() - moldura.MARGEM_HALO
        y = rotulo.y() - moldura.MARGEM_HALO if self._abaixo else rotulo.center().y() - altura / 2
        if not self.isEnabled():
            p.setOpacity(_OPACIDADE_DO_ROTULO_DESATIVADO)
        p.drawPixmap(QPointF(round(x * densidade) / densidade, round(y * densidade) / densidade), imagem)
        p.setOpacity(1.0)

    def paintEvent(self, _evento) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        canto, rotulo = self._areas()
        if self.isChecked():  # ligado: uma placa azul atrás, como os itens selecionados
            cores = tokens.atuais()
            p.setPen(QPen(QColor(cores["selecao_borda"]), 1))
            p.setBrush(QColor(cores["selecao2"]))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 4, 4)
        d, (escala, dy) = self.diametro, self._atual
        if self.text() and self._sobre_vidro:
            self._rotulo_com_halo(p, rotulo)  # antes do disco: o halo fica por baixo dele
        if not self.isEnabled():
            p.setOpacity(_OPACIDADE_DESATIVADO)
        p.save()
        centro = canto + QPointF(d / 2, d / 2 + dy * d / orbes.D)
        p.translate(centro)
        p.scale(escala, escala)
        p.translate(-d / 2, -d / 2)
        margem = orbes.MARGEM * d / orbes.D
        p.drawPixmap(QPointF(-margem, -margem), orbes.pixmap(
            self.material, d, self.devicePixelRatioF(), bool(QApplication.instance().property(PROPRIEDADE_CHAPADO))))
        simbolos.desenhar_no_orbe(p, self.simbolo, d)
        p.restore()

        paleta = self.palette()
        if self.text() and not self._sobre_vidro:
            # rótulo desativado usa a cor própria (contraste conferido), não a opacidade do disco
            p.setOpacity(1.0)
            grupo = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
            p.setPen(paleta.color(grupo, QPalette.ColorRole.WindowText))
            alinhamento = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop if self._abaixo else \
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            p.drawText(rotulo, alinhamento | Qt.TextFlag.TextShowMnemonic, self.text())
        if self._foco_visivel:
            p.setPen(QPen(paleta.color(QPalette.ColorRole.Highlight), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 4, 4)
        p.end()
