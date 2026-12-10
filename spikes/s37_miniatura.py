"""Spike s37: tempo e formato da prévia JPEG embutida (usada SÓ na lista, nunca na conversão)."""
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil
import rawpy

CORPUS = Path(__file__).resolve().parent.parent / "tests" / "corpus"
for cr2 in sorted(CORPUS.glob("*.CR2")):
    t0 = time.perf_counter()
    with rawpy.imread(str(cr2)) as raw:
        mini = raw.extract_thumb()
        flip = raw.sizes.flip
    t1 = time.perf_counter()
    dados = np.frombuffer(mini.data, np.uint8) if mini.format == rawpy.ThumbFormat.JPEG else None
    img = cv2.imdecode(dados, cv2.IMREAD_REDUCED_COLOR_4 | cv2.IMREAD_IGNORE_ORIENTATION) if dados is not None else None
    t2 = time.perf_counter()
    print(f"{cr2.name:32s} {mini.format.name} {len(mini.data)/1024:7.0f} KB -> 1/4 {None if img is None else img.shape} "
          f"| extrair {1000*(t1-t0):5.0f} ms | decodificar {1000*(t2-t1):4.0f} ms | flip {flip}")
print(f"RSS: {psutil.Process().memory_info().rss / 2**20:.0f} MB")
