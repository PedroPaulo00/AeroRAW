"""Spike 31 — Avalia core/white_level.py em todos os CR2 disponíveis e mede a neutralidade."""
import glob, os, sys
sys.path.insert(0, "src")
import numpy as np, rawpy
from aeroraw.core.white_level import nivel_branco_bayer, nivel_branco_reduzido

arquivos = sorted(glob.glob("tests/corpus/*.CR2")) + sorted(glob.glob(sys.argv[1] + "/*.CR2"))
for p in arquivos:
    with rawpy.imread(p) as r:
        r.unpack()
        tab = r.white_level; preto = r.black_level_per_channel
        if r.raw_type == rawpy.RawType.Flat:
            nb = nivel_branco_bayer(r.raw_image_visible, r.raw_pattern, tab, max(preto))
            dados_max = int(r.raw_image_visible.max())
        else:
            nb = nivel_branco_reduzido(r.raw_image_visible, tab)
            dados_max = int(r.raw_image_visible[..., 1].max())
    print(f"{os.path.basename(p)[:30]:30s} tabela={tab:5d} dados_max={dados_max:5d} -> branco={nb.valor:5d} ({nb.origem.value}) cortes={nb.cortes_por_canal}")
