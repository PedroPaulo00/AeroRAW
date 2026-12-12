"""Símbolos originais da interface, desenhados por código numa grade de 24 × 24.

Uma metáfora por ação em todo o programa; traço de 2 unidades com pontas redondas e margem óptica
de ~2 (seção 7D do manual do kit). Servem tanto dentro dos orbes (brancos) quanto sozinhos, na cor
do texto, em botões convencionais.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

_P = QPointF


def _seta(p: QPainter) -> None:
    p.drawLine(_P(4, 12), _P(19, 12))
    p.drawPolyline([_P(13, 6), _P(19.5, 12), _P(13, 18)])


def _foto(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(3, 5, 18, 14), 2, 2)
    p.drawPolyline([_P(4, 17), _P(9, 11.5), _P(13, 15.5), _P(15.5, 13), _P(20, 17)])
    p.drawPoint(_P(15.8, 9))


def _adicionar(p: QPainter) -> None:
    p.drawLine(_P(12, 5), _P(12, 19))
    p.drawLine(_P(5, 12), _P(19, 12))


def _remover(p: QPainter) -> None:
    p.drawLine(_P(5, 12), _P(19, 12))


def _pasta(p: QPainter) -> None:
    c = QPainterPath(_P(3, 18))
    for x, y in ((3, 6), (9, 6), (11, 8.5), (21, 8.5), (21, 18)):
        c.lineTo(x, y)
    c.closeSubpath()
    p.drawPath(c)


def _comparar(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(3, 5, 7.5, 14), 1.2, 1.2)
    p.drawRoundedRect(QRectF(13.5, 5, 7.5, 14), 1.2, 1.2)


def _analisar(p: QPainter) -> None:
    """Lupa."""
    p.drawEllipse(_P(10.5, 10.5), 6.2, 6.2)
    p.drawLine(_P(15.4, 15.4), _P(20, 20))


def _avaliar(p: QPainter) -> None:
    """Estrela."""
    p.drawPolygon([_P(12, 3.5), _P(14.4, 9), _P(20.4, 9.6), _P(15.9, 13.6), _P(17.2, 19.6), _P(12, 16.4),
                   _P(6.8, 19.6), _P(8.1, 13.6), _P(3.6, 9.6), _P(9.6, 9)])


def _relatorio(p: QPainter) -> None:
    p.drawRoundedRect(QRectF(5, 3, 14, 18), 1.6, 1.6)
    p.drawPolyline([_P(8.4, 12.2), _P(11, 15), _P(15.6, 9)])


def _historico(p: QPainter) -> None:
    p.drawEllipse(_P(12, 12), 8.5, 8.5)
    p.drawPolyline([_P(12, 7), _P(12, 12), _P(15.6, 14.2)])


def _cancelar(p: QPainter) -> None:
    p.drawLine(_P(6, 6), _P(18, 18))
    p.drawLine(_P(18, 6), _P(6, 18))


def _ok(p: QPainter) -> None:
    p.drawPolyline([_P(5, 12.6), _P(10, 17.5), _P(19, 7)])


def _espera(p: QPainter) -> None:
    caneta = p.pen()
    caneta.setWidthF(3.2)
    p.setPen(caneta)
    for x in (6, 12, 18):
        p.drawPoint(_P(x, 12))


def _aviso(p: QPainter) -> None:
    p.drawLine(_P(12, 5), _P(12, 13.5))
    p.drawPoint(_P(12, 18.5))


def _menu(p: QPainter) -> None:
    for y in (6.5, 12, 17.5):
        p.drawLine(_P(4, y), _P(20, y))


def _opcoes(p: QPainter) -> None:
    """Três controles deslizantes."""
    for y, x in ((6, 15), (12, 8.5), (18, 14)):
        p.drawLine(_P(4, y), _P(x - 2.4, y))
        p.drawLine(_P(x + 2.4, y), _P(20, y))
        p.drawEllipse(_P(x, y), 2.1, 2.1)


def _lua(p: QPainter) -> None:
    c = QPainterPath()
    c.moveTo(14.6, 3.6)
    c.arcTo(QRectF(3.4, 3.4, 17.2, 17.2), 72, 276)
    c.arcTo(QRectF(8.6, 1.4, 14.2, 14.2), 284, -170)
    c.closeSubpath()
    p.drawPath(c)


def _sol(p: QPainter) -> None:
    p.drawEllipse(_P(12, 12), 4.2, 4.2)
    for i in range(8):
        x, y = math.cos(math.radians(45 * i)), math.sin(math.radians(45 * i))
        p.drawLine(_P(12 + 7.4 * x, 12 + 7.4 * y), _P(12 + 9.6 * x, 12 + 9.6 * y))


def _pergunta(p: QPainter) -> None:
    c = QPainterPath(_P(7.6, 8.4))
    c.cubicTo(_P(7.8, 2.4), _P(16.6, 2.6), _P(16.4, 8.2))
    c.cubicTo(_P(16.3, 11.2), _P(12, 11.4), _P(12, 15))
    p.drawPath(c)
    p.drawPoint(_P(12, 19.6))


def _sobre(p: QPainter) -> None:
    p.drawPoint(_P(12, 5.5))
    p.drawLine(_P(12, 11), _P(12, 19))


SIMBOLOS = {
    "foto": _foto, "adicionar": _adicionar, "remover": _remover, "pasta": _pasta, "converter": _seta,
    "comparar": _comparar, "relatorio": _relatorio, "historico": _historico, "cancelar": _cancelar,
    "erro": _cancelar, "ok": _ok, "espera": _espera, "aviso": _aviso, "menu": _menu,
    "opcoes": _opcoes, "lua": _lua, "sol": _sol, "sobre": _sobre, "pergunta": _pergunta, "analisar": _analisar,
    "avaliar": _avaliar,
}


def desenhar(p: QPainter, nome: str, area: QRectF, cor: QColor, traco: float = 2.0) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(area.topLeft())
    p.scale(area.width() / 24, area.height() / 24)
    p.setPen(QPen(cor, traco, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    SIMBOLOS[nome](p)
    p.restore()


def desenhar_no_orbe(p: QPainter, nome: str, diametro: float) -> None:
    """Símbolo branco no centro do disco (0, 0, diametro, diametro), acima dos reflexos.

    O contorno escuro discreto garante a leitura sobre a cúpula clara, sem competir com ela.
    """
    lado = diametro * 0.50
    area = QRectF((diametro - lado) / 2, (diametro - lado) / 2, lado, lado)
    grosso = 2.4 if diametro >= 30 else 3.0  # em tamanhos pequenos o traço engrossa para não sumir
    desenhar(p, nome, area.translated(0, diametro * 0.016), QColor(0, 20, 45, 120), grosso + 1.6)
    desenhar(p, nome, area, QColor("white"), grosso)


@lru_cache(maxsize=128)
def pixmap(nome: str, tamanho: int, cor: str, densidade: float = 1.0) -> QPixmap:
    """Símbolo avulso, numa cor só."""
    lado = round(tamanho * densidade)
    imagem = QPixmap(lado, lado)
    imagem.fill(Qt.GlobalColor.transparent)
    p = QPainter(imagem)
    desenhar(p, nome, QRectF(0, 0, lado, lado), QColor(cor))
    p.end()
    imagem.setDevicePixelRatio(densidade)
    return imagem
