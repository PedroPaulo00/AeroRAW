"""Spike 23 — sRAW/mRAW: brilho, cor e altas luzes comparados ao RAW da mesma cena (5D III)."""
import os, sys, numpy as np, rawpy, cv2

D = "tests/corpus/"
def revelar(p, **kw):
    with rawpy.imread(p) as r:
        r.unpack()
        info = dict(branco=r.white_level, preto=r.black_level_per_channel, wb=[round(x) for x in r.camera_whitebalance],
                    bruto_max=int(r.raw_image_visible.max()), tipo=r.raw_type.name)
        img = r.postprocess(output_bps=16, no_auto_bright=True, use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB,
                            gamma=(1, 1), user_flip=0, adjust_maximum_thr=0.0, **kw)
        s = r.sizes
    return img, info, s

raw, i0, s0 = revelar(D + "EOS_5D_Mark_III__5G4A9394.CR2")
# recorte oficial da câmera (coordenadas do sensor -> da área visível)
x0 = s0.crop_left_margin - s0.left_margin; y0 = s0.crop_top_margin - s0.top_margin
raw_c = raw[y0:y0 + s0.crop_height, x0:x0 + s0.crop_width]
print("RAW", i0, "recorte", raw_c.shape)
for nome in ("EOS_5D_Mark_III__5G4A9395.CR2", "EOS_5D_Mark_III__5G4A9396.CR2"):
    img, info, s = revelar(D + nome)
    ref = cv2.resize(raw_c, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float64)
    a = img.astype(np.float64)
    # máscara: exclui saturados e muito escuros
    ok = (ref.max(2) < 60000) & (a.max(2) < 60000) & (ref.min(2) > 1000)
    razao = (a[ok].mean(0) / ref[ok].mean(0))
    # correlação espacial em luminância (mesma cena/enquadramento?)
    lr = ref.mean(2); la = a.mean(2)
    corr = np.corrcoef(lr.ravel()[::7], la.ravel()[::7])[0, 1]
    sat = (a >= 65535).any(2).mean()
    print(f"{nome}: {info} saída={img.shape[1]}x{img.shape[0]} correlação={corr:.4f} razão média R,G,B sRAW/RAW={razao.round(4)} fração saturada sRAW={sat:.5f} RAW={(ref>=65000).any(2).mean():.5f}")
