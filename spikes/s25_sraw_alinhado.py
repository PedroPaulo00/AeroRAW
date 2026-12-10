"""Spike 25 — sRAW/mRAW vs RAW após alinhamento (correlação de fase), por canal e por faixa de brilho."""
import numpy as np, rawpy, cv2

D = "tests/corpus/"
def revelar(p, **kw):
    with rawpy.imread(p) as r:
        img = r.postprocess(output_bps=16, no_auto_bright=True, use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB,
                            gamma=(1, 1), user_flip=0, adjust_maximum_thr=0.0, **kw)
        s = r.sizes
    return img, s

raw, s0 = revelar(D + "EOS_5D_Mark_III__5G4A9394.CR2", user_sat=15463 - 2047)
x0 = s0.crop_left_margin - s0.left_margin; y0 = s0.crop_top_margin - s0.top_margin
raw_c = raw[y0:y0 + s0.crop_height, x0:x0 + s0.crop_width]
import sys
SAT = int(sys.argv[1]) if len(sys.argv) > 1 else 0
for nome, kw in [(n, {"user_sat": SAT} if SAT else {}) for n in ("EOS_5D_Mark_III__5G4A9395.CR2", "EOS_5D_Mark_III__5G4A9396.CR2")]:
    img, s = revelar(D + nome, **kw)
    h, w = img.shape[:2]
    ref = cv2.resize(raw_c, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32)
    a = img.astype(np.float32)
    lr = np.log1p(ref.mean(2)); la = np.log1p(a.mean(2))
    janela = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(lr, la, janela)
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    ref_al = cv2.warpAffine(ref, M, (w, h), flags=cv2.INTER_LINEAR)
    m = 40 + int(max(abs(dx), abs(dy)))
    ra, aa = ref_al[m:-m, m:-m].reshape(-1, 3), a[m:-m, m:-m].reshape(-1, 3)
    corr = np.corrcoef(ra.mean(1)[::5], aa.mean(1)[::5])[0, 1]
    ok = (ra.max(1) < 55000) & (aa.max(1) < 55000) & (ra.min(1) > 500)
    # razão robusta por canal: mediana pixel a pixel
    razoes = np.median(aa[ok] / ra[ok], axis=0)
    print(f"{nome}: deslocamento=({dx:.1f},{dy:.1f}) correlação após alinhar={corr:.4f}  razão mediana R,G,B = {razoes.round(4)}")
    L = ra[ok].mean(1)
    for lo, hi in [(500, 3000), (3000, 10000), (10000, 25000), (25000, 55000)]:
        sel = (L >= lo) & (L < hi)
        if sel.sum() > 1000:
            print(f"     brilho {lo:5d}-{hi:5d}: n={sel.sum():7d} razão={np.median(aa[ok][sel] / ra[ok][sel], axis=0).round(4)}")
    sat_s = (a >= 65535).any(2); sat_r = (ref_al >= 65000).any(2)
    print(f"     pixels saturados: sRAW={sat_s.sum()} RAW(alinhado, reduzido)={sat_r.sum()}  valores sRAW acima de 16383 no bruto: ver s23")
print("esperado se as unidades fossem as mesmas do RAW sem preto:", round((15463 - 2047) / 16383, 4))
