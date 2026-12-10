"""Animação: duração, curva e a preferência do Windows por menos movimento."""
from __future__ import annotations

import ctypes

from PySide6.QtCore import QEasingCurve, QPointF

DURACAO_ORBE_MS = 220
_SPI_GETCLIENTAREAANIMATION = 0x1042


def reduzido() -> bool:
    """Verdadeiro se o usuário desligou os efeitos de animação do Windows.

    Consultado a cada uso (custa microssegundos): a mudança vale sem reiniciar o programa. Se o
    Windows não responder, anima normalmente.
    """
    ligada = ctypes.c_int(1)
    try:
        ok = ctypes.WinDLL("user32").SystemParametersInfoW(_SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(ligada), 0)
    except (AttributeError, OSError):
        return False
    return bool(ok) and not ligada.value


def curva() -> QEasingCurve:
    """A curva ``ease`` do CSS usada no kit: (0,25; 0,10; 0,25; 1)."""
    c = QEasingCurve(QEasingCurve.Type.BezierSpline)
    c.addCubicBezierSegment(QPointF(0.25, 0.10), QPointF(0.25, 1.0), QPointF(1.0, 1.0))
    return c
