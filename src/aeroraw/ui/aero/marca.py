"""Logo do AeroRAW: uma câmera diante de uma foto (arte fornecida pelo usuário, D-43).

O arquivo ``resources/logo/logo.png`` sai de ``tools/preparar_logo.py``. É o mesmo nos três temas.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap

ARQUIVO = Path(__file__).resolve().parents[2] / "resources" / "logo" / "logo.png"


@lru_cache(maxsize=1)
def _original() -> QImage:
    imagem = QImage(str(ARQUIVO))
    if imagem.isNull():
        raise RuntimeError(f"logo ausente ou ilegível: {ARQUIVO}")
    return imagem.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def _reduzido(lado: int) -> QImage:
    """O logo com ``lado`` pixels. A redução suave do Qt faz a média da área, sem serrilhado."""
    return _original().scaled(lado, lado, Qt.AspectRatioMode.IgnoreAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)


def desenhar(p: QPainter, lado: float) -> None:
    """Logo no quadrado (0, 0, lado, lado) do sistema de coordenadas atual."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(0, 0, lado, lado), _reduzido(max(1, round(lado))))
    p.restore()


@lru_cache(maxsize=24)
def pixmap(tamanho: int, densidade: float = 1.0) -> QPixmap:
    imagem = QPixmap.fromImage(_reduzido(round(tamanho * densidade)))
    imagem.setDevicePixelRatio(densidade)
    return imagem
