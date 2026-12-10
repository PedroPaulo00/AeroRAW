"""Spike s36: o Qt interpreta os perfis ICC v4 do AeroRAW? Compara a conversão p/ sRGB com a LittleCMS.

Converte uma grade de cores do espaço de saída para sRGB (como a tela fará) pelo Qt (16 bits) e
pela LittleCMS via Pillow (8 bits, só aqui no spike/teste), e mede a diferença em níveis de 8 bits.
"""
import io
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PIL import Image, ImageCms
from PySide6.QtGui import QColorSpace, QImage

from aeroraw.core.color import EspacoCor, perfil_icc

niveis = np.arange(0, 256, 15, dtype=np.uint8)  # 18 níveis -> 5832 cores
grade = np.stack(np.meshgrid(niveis, niveis, niveis, indexing="ij"), axis=-1).reshape(1, -1, 3)
largura = grade.shape[1]
rgbx = np.full((1, largura, 4), 65535, np.uint16)
rgbx[..., :3] = grade.astype(np.uint16) * 257

for espaco in EspacoCor:
    icc = perfil_icc(espaco)
    cs = QColorSpace.fromIccProfile(icc)
    if not cs.isValid():
        print(f"{espaco.name}: Qt NÃO aceitou o perfil")
        continue
    q = QImage(rgbx.tobytes(), largura, 1, largura * 8, QImage.Format.Format_RGBX64)
    q.setColorSpace(cs)
    s = q.convertedToColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))
    saida = np.frombuffer(s.constBits(), np.uint16, count=largura * 4).reshape(1, largura, 4)[..., :3]
    qt8 = np.rint(saida / 257).astype(np.int16)
    t = ImageCms.buildTransform(ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), "RGB", "RGB",
                                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC)
    lcms = np.asarray(ImageCms.applyTransform(Image.fromarray(grade), t)).astype(np.int16)
    dif = np.abs(qt8 - lcms)
    sem = np.abs(grade.astype(np.int16) - lcms)  # o que se veria ignorando o perfil
    print(f"{espaco.name}: Qt x LittleCMS máx {dif.max()}/255, média {dif.mean():.3f}, p99,9 {np.percentile(dif, 99.9):.0f} "
          f"| ignorando o perfil: máx {sem.max()}/255")
