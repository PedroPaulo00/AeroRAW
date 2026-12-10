"""Spike 28 — Folha de contato: recorte de alto detalhe ampliado 4x (vizinho mais próximo).

Referência (meia resolução) vs cada algoritmo, no teste sintético do s27. Imagem 8 bits sRGB
gerada APENAS para documentação/inspeção visual (fora do pipeline).
"""
import sys, numpy as np, rawpy, cv2
sys.path.insert(0, "spikes")
from s27_demosaic_referencia import HOSPEDEIRO, S_HOSP, ALGS, referencia, srgb

ref = referencia(sys.argv[1]); h, w = ref.shape[:2]
# região com mais detalhe: maior energia de gradiente em blocos de 96x96
L = srgb(ref.astype(np.float64)).mean(2)
gy, gx = np.gradient(L); E = gy ** 2 + gx ** 2
B = 96; melhores = []
for y in range(32, h - B - 32, B // 2):
    for x in range(32, w - B - 32, B // 2):
        melhores.append((E[y:y + B, x:x + B].mean(), y, x))
_, y0, x0 = max(melhores)
paineis = [("REFERENCIA", ref[y0:y0 + B, x0:x0 + B])]
for alg in ALGS:
    with rawpy.imread(HOSPEDEIRO) as r:
        r.unpack(); vis = r.raw_image_visible; cores = r.raw_colors_visible; preto = np.array(r.black_level_per_channel)
        c = np.where(cores[:h, :w] == 3, 1, cores[:h, :w])
        g = np.take_along_axis(ref, c[..., None], 2)[..., 0].astype(np.float64); pt = preto[cores[:h, :w]]
        vis[:h, :w] = np.clip(np.rint(pt + g / 65535.0 * (S_HOSP - pt)), 0, 16383).astype(np.uint16)
        out = r.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm[alg], output_bps=16, no_auto_bright=True,
                            user_wb=[1, 1, 1, 1], output_color=rawpy.ColorSpace.raw, gamma=(1, 1), user_flip=0,
                            adjust_maximum_thr=0.0, user_sat=S_HOSP - int(preto.min()))
    paineis.append((alg, out[y0:y0 + B, x0:x0 + B]))
# espaço da câmera exibido direto: comparação relativa entre algoritmos (mesma transformação para todos)
blocos = []
for nome, p in paineis:
    v = (srgb(p.astype(np.float64)) * 255 + 0.5).astype(np.uint8)[..., ::-1]
    v = cv2.resize(v, (B * 4, B * 4), interpolation=cv2.INTER_NEAREST)
    v = cv2.copyMakeBorder(v, 28, 4, 4, 4, cv2.BORDER_CONSTANT, value=(40, 40, 40))
    cv2.putText(v, nome, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    blocos.append(v)
linha1 = np.hstack(blocos[:4]); linha2 = np.hstack(blocos[4:])
cv2.imwrite(sys.argv[2], np.vstack([linha1, linha2]))
print("região", (x0, y0), "salvo em", sys.argv[2])
