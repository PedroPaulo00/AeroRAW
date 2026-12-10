"""Spike 26 — Quanto de dado REAL é cortado? (a) pelo balanço de branco no modo Clip; (b) pelo gamut de cada espaço.

(a) Em sítios CFA não saturados no sensor (bruto < corte - 2), conta quantos saem = 65535 no
    canal correspondente (saída em espaço da câmera): isso é corte causado pela revelação.
(b) Para cada espaço, fração de pixels com algum canal = 0 ou = 65535 que NÃO estavam
    saturados no sensor (gamut/excesso de brilho de cores saturadas).
"""
import glob, os, sys, numpy as np, rawpy

def corte_detectado(raw):
    img = raw.raw_image_visible; cores = raw.raw_colors_visible
    return int(max(img[cores == c].max() for c in range(4)))  # aproximação suficiente aqui

for p in sys.argv[1:]:
    with rawpy.imread(p) as raw:
        raw.unpack()
        if raw.raw_type != rawpy.RawType.Flat:
            continue
        bruto = raw.raw_image_visible.copy(); cores = raw.raw_colors_visible.copy()
        preto = min(raw.black_level_per_channel)
        S = corte_detectado(raw)
        wb = np.array(raw.camera_whitebalance[:3]); wb = wb / wb.min()
    sens_sat = bruto >= S - 2
    # pixel "saturado no sensor" se algum sítio do bloco 2x2 estiver saturado (aproximação conservadora)
    h, w = bruto.shape
    resultados = []
    for espaco in ("raw", "sRGB", "Adobe", "ProPhoto"):
        with rawpy.imread(p) as raw:
            out = raw.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, output_bps=16, no_auto_bright=True,
                                  use_camera_wb=True, output_color=getattr(rawpy.ColorSpace, espaco), gamma=(1, 1),
                                  user_flip=0, adjust_maximum_thr=0.0, user_sat=S - preto)
        viz = np.zeros((h, w), bool)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                viz |= np.roll(np.roll(sens_sat, dy, 0), dx, 1)
        livre = ~viz
        if espaco == "raw":
            c3 = np.where(cores == 3, 1, cores)
            canal = np.take_along_axis(out, c3[..., None], 2)[..., 0]
            a = float(((canal >= 65535) & livre).sum() / livre.sum())
            resultados.append(f"WB-clip(sítios livres)={a:.5f}")
        cortado = ((out == 0) | (out >= 65535)).any(2) & livre
        baixo = ((out == 0).any(2) & livre).mean(); alto = ((out >= 65535).any(2) & livre).mean()
        resultados.append(f"{espaco}: alto={alto:.5f} zero={baixo:.5f}")
    print(f"{os.path.basename(p)[:28]:28s} S={S} wb={wb.round(2)} | " + " | ".join(resultados))
