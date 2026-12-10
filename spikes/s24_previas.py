"""Spike 24 — Prévias pequenas (8 bits, sRGB) SOMENTE para inspeção visual humana. Fora do pipeline."""
import os, sys, numpy as np, rawpy, cv2

def previa(p, destino, largura=640, **kw):
    with rawpy.imread(p) as r:
        img = r.postprocess(output_bps=16, no_auto_bright=True, use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB,
                            gamma=(1, 1), adjust_maximum_thr=0.0, half_size=True, **kw)
    a = img.astype(np.float32) / 65535
    a = np.where(a <= 0.0031308, 12.92 * a, 1.055 * np.power(a, 1 / 2.4) - 0.055)  # curva sRGB para exibir
    h = int(a.shape[0] * largura / a.shape[1])
    a = cv2.resize(a, (largura, h), interpolation=cv2.INTER_AREA)
    cv2.imwrite(destino, (np.clip(a, 0, 1)[..., ::-1] * 255 + 0.5).astype(np.uint8))

if __name__ == "__main__":
    saida = sys.argv[1]; os.makedirs(saida, exist_ok=True)
    for p in sys.argv[2:]:
        previa(p, os.path.join(saida, os.path.basename(p) + ".png"))
