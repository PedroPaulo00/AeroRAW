"""Spike 20 — Onde o sensor realmente satura? Histograma do topo de cada canal CFA.

Compara: branco usado pela LibRaw (white_level), branco da câmera (linear_max) e os
valores do ExifTool (NormalWhiteLevel / SpecularWhiteLevel da Canon), com o
"acúmulo" (pico) de pixels no topo do histograma bruto, que é a assinatura do corte.
"""
import glob, json, os, subprocess, sys
import numpy as np, rawpy

ET = os.path.abspath("vendor/exiftool/exiftool.exe")
arquivos = sorted(glob.glob(sys.argv[1] + "/*.CR2"))
for p in arquivos:
    r = subprocess.run([ET, "-config", "", "-j", "-n", "-NormalWhiteLevel", "-SpecularWhiteLevel",
                        "-LinearityUpperMargin", "-ISO", "-Model", p], capture_output=True, stdin=subprocess.DEVNULL)
    e = json.loads(r.stdout)[0]
    with rawpy.imread(p) as raw:
        raw.unpack()
        if raw.raw_type != rawpy.RawType.Flat:
            print(f"{os.path.basename(p)[:30]:30s} sRAW/mRAW — ver s25"); continue
        img = raw.raw_image_visible; cores = raw.raw_colors_visible
        bl = raw.black_level_per_channel; wl = raw.white_level; cw = raw.camera_white_level_per_channel
        linha = []
        for c in range(4):
            v = img[cores == c]
            mx = int(v.max()); n_max = int((v == mx).sum())
            # pico: o valor mais frequente entre os 0,1% mais altos
            topo = v[v >= np.percentile(v, 99.9)]
            vals, cont = np.unique(topo, return_counts=True)
            pico = int(vals[cont.argmax()]); n_pico = int(cont.max())
            linha.append(f"c{c}:max={mx}(n={n_max}) pico={pico}(n={n_pico})")
    print(f"{e.get('Model','?')[:22]:22s} ISO{e.get('ISO')} LibRaw={wl} câmera={cw and cw[0]} Normal={e.get('NormalWhiteLevel')} Specular={e.get('SpecularWhiteLevel')} margem={e.get('LinearityUpperMargin')} preto={bl[0]}")
    print("      " + " | ".join(linha))
