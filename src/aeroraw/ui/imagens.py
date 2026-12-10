"""Converte as imagens vindas do processo de trabalho em ``QImage`` para exibição.

Imagens de 16 bits (revelação e PNG) estão no espaço de cor de saída (p. ex. ProPhoto): são
convertidas para sRGB pelo perfil ICC, com o motor de cor do Qt (diferença máxima de 1/255 contra
a LittleCMS, spike s36). A conversão vale SÓ para a tela; o arquivo PNG não é tocado.
Limitação: supõe monitor sRGB (o perfil do monitor não é consultado).
"""
from __future__ import annotations

import numpy as np
from PySide6.QtGui import QColorSpace, QImage

from ..jobs.previa import ImagemTela


def qimage(imagem: ImagemTela, icc: bytes | None = None) -> QImage:
    """Devolve uma QImage independente do buffer de origem."""
    if imagem.bits == 8:
        q = QImage(imagem.dados, imagem.largura, imagem.altura, imagem.largura * 3, QImage.Format.Format_RGB888)
        return q.copy()
    rgb = np.frombuffer(imagem.dados, np.uint16).reshape(imagem.altura, imagem.largura, 3)
    rgbx = np.full((imagem.altura, imagem.largura, 4), 65535, np.uint16)
    rgbx[..., :3] = rgb
    q = QImage(rgbx.data, imagem.largura, imagem.altura, imagem.largura * 8, QImage.Format.Format_RGBX64).copy()
    if icc is not None:
        origem = QColorSpace.fromIccProfile(icc)
        if not origem.isValid():
            raise ValueError("perfil ICC não suportado pelo Qt")
        q.setColorSpace(origem)
        q.convertToColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))
    return q
