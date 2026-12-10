"""Spike 22 — Detector de corte do sensor + neutralidade das altas luzes estouradas.

Detector: em cada canal CFA, procura um "acúmulo" (pico isolado) no topo do histograma:
  - contagem no pico >= 16 pixels;
  - pico >= 10x a média das contagens logo abaixo (janela de 64 valores);
  - quase nada acima do pico (+3 em diante < 5% do pico).
Saturação = menor pico entre os canais que cortaram (todos os canais cortam juntos -> neutro).

Neutralidade: nos blocos 2x2 em que TODOS os 4 sítios estão cortados no bruto, a saída
sRGB linear deveria ser branca e neutra. Medimos o desvio (max-min)/max e a média.
"""
import glob, os, sys, numpy as np, rawpy

def detectar(raw):
    img = raw.raw_image_visible; cores = raw.raw_colors_visible
    picos = []
    for c in range(4):
        v = img[cores == c]
        h = np.bincount(v.ravel(), minlength=65536).astype(np.int64)
        topo = int(np.nonzero(h)[0][-1])
        # varre de cima para baixo os candidatos com contagem relevante
        for p in range(topo, max(topo - 2048, 0), -1):
            if h[p] < 16:
                continue
            abaixo = h[max(p - 66, 0):p - 2].mean()
            acima = h[p + 3:].sum()
            if h[p] >= 10 * (abaixo + 1) and acima < 0.05 * h[p]:
                picos.append((c, p, int(h[p])))
            break  # só o primeiro valor relevante a partir do topo
    return picos

def neutralidade(raw, sat_bruto, kw):
    img = raw.raw_image_visible.astype(np.int32)
    h, w = img.shape; h -= h % 2; w -= w % 2
    blocos = img[:h, :w].reshape(h // 2, 2, w // 2, 2).min(axis=(1, 3))
    cortado = blocos >= sat_bruto - 2
    if cortado.sum() < 4:
        return None
    out = raw.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, output_bps=16, no_auto_bright=True,
                          use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB, gamma=(1, 1), user_flip=0, **kw)
    sel = out[:h, :w].reshape(h // 2, 2, w // 2, 2, 3)[:, 0, :, 0, :][cortado].astype(np.float64)
    desvio = (sel.max(1) - sel.min(1)) / np.maximum(sel.max(1), 1)
    return int(cortado.sum()), sel.mean(0).round(0).astype(int).tolist(), float(np.median(desvio)), float(np.mean(desvio > 0.02))

for p in sorted(glob.glob(sys.argv[1] + "/*.CR2")):
    with rawpy.imread(p) as raw:
        raw.unpack()
        if raw.raw_type != rawpy.RawType.Flat:
            continue
        preto = min(raw.black_level_per_channel); tabela = raw.white_level
        picos = detectar(raw)
    nome = os.path.basename(p)[:30]
    if not picos:
        print(f"{nome:30s} tabela={tabela} SEM CORTE detectado"); continue
    sat = min(x[1] for x in picos)
    print(f"{nome:30s} tabela={tabela} corte detectado={sat}  picos={[(c, v, n) for c, v, n in picos]}")
    for rotulo, kw in [("tabela (thr=0)    ", {"adjust_maximum_thr": 0.0}),
                       ("LibRaw padrão     ", {}),
                       ("detectado         ", {"adjust_maximum_thr": 0.0, "user_sat": sat - preto})]:
        with rawpy.imread(p) as raw:
            raw.unpack()
            r = neutralidade(raw, sat, kw)
        if r:
            n, media, dmed, frac = r
            print(f"     {rotulo} blocos cortados={n:7d}  média sRGB={media}  desvio mediano={dmed:.4f}  fração desvio>2%={frac:.3f}")
