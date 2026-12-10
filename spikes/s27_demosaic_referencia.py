"""Spike 27 — Comparação OBJETIVA dos algoritmos de demosaicing contra referência real.

Referência: revelação em meia resolução (half_size) de um CR2 real — cada pixel vem de um bloco
2x2 do sensor, com R, G, B medidos (sem interpolação). Remontamos o mosaico Bayer dessa referência
dentro do buffer de outro CR2 (o "hospedeiro", 5D Mark III) e revelamos com cada algoritmo.
Métricas na região da referência (sem 16 px de borda):
  - PSNR linear (pico 65535);
  - PSNR perceptual: após curva sRGB (erros nas sombras pesam mais, como para o olho);
  - erro de crominância (artefatos de cor/moiré): média |(R-G) - (R-G)ref| e |(B-G) - (B-G)ref|, em codificação sRGB.
"""
import sys, time, numpy as np, rawpy, psutil

HOSPEDEIRO = "tests/corpus/EOS_5D_Mark_III__5G4A9394.CR2"
S_HOSP = 15463
ALGS = ["LINEAR", "VNG", "PPG", "AHD", "DCB", "DHT", "AAHD"]

def srgb(x):
    x = np.clip(x / 65535.0, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)

def referencia(p):
    with rawpy.imread(p) as r:
        return r.postprocess(half_size=True, output_bps=16, no_auto_bright=True, use_camera_wb=True,
                             output_color=rawpy.ColorSpace.raw, gamma=(1, 1), user_flip=0, adjust_maximum_thr=0.0)

def avaliar(ref):
    h, w = ref.shape[:2]
    res = {}
    for alg in ALGS:
        with rawpy.imread(HOSPEDEIRO) as r:
            r.unpack()
            vis = r.raw_image_visible; cores = r.raw_colors_visible
            preto = np.array(r.black_level_per_channel)
            H, W = vis.shape
            assert h <= H and w <= W
            c = np.where(cores[:h, :w] == 3, 1, cores[:h, :w])
            g = np.take_along_axis(ref, c[..., None], 2)[..., 0].astype(np.float64)
            pt = preto[cores[:h, :w]]
            vis[:h, :w] = np.clip(np.rint(pt + g / 65535.0 * (S_HOSP - pt)), 0, 16383).astype(np.uint16)
            t = time.perf_counter()
            out = r.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm[alg], output_bps=16, no_auto_bright=True,
                                user_wb=[1, 1, 1, 1], output_color=rawpy.ColorSpace.raw, gamma=(1, 1), user_flip=0,
                                adjust_maximum_thr=0.0, user_sat=S_HOSP - int(preto.min()))
            dt = time.perf_counter() - t
        m = 16
        a = out[m:h - m, m:w - m].astype(np.float64); b = ref[m:h - m, m:w - m].astype(np.float64)
        mse = np.mean((a - b) ** 2); psnr = 10 * np.log10(65535.0 ** 2 / mse)
        sa, sb = srgb(a), srgb(b)
        psnr_p = 10 * np.log10(1.0 / np.mean((sa - sb) ** 2))
        croma = np.mean(np.abs((sa[..., 0] - sa[..., 1]) - (sb[..., 0] - sb[..., 1]))) + \
                np.mean(np.abs((sa[..., 2] - sa[..., 1]) - (sb[..., 2] - sb[..., 1])))
        res[alg] = (psnr, psnr_p, croma * 255, dt)
        del out, a, b, sa, sb
    return res

if __name__ == "__main__":
    for p in sys.argv[1:]:
        ref = referencia(p)
        print(f"\nReferência: {p.split('/')[-1]} (meia resolução {ref.shape[1]}x{ref.shape[0]})")
        print(f"{'algoritmo':10s} {'PSNR linear':>12s} {'PSNR perceptual':>16s} {'erro de cor (0-255)':>20s} {'tempo':>7s}")
        for alg, (a, b, c, d) in avaliar(ref).items():
            print(f"{alg:10s} {a:12.2f} {b:16.2f} {c:20.3f} {d:6.2f}s")
