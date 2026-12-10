"""Spike 21 — Qual transformação a LibRaw aplica de fato? (verificação nos sítios verdes)

Com output_color=raw, gamma linear e AHD, o verde de um pixel que É verde no sensor
deve ser: saída = (bruto - preto) * 65535 / (máximo_efetivo - preto)  (multiplicador
do verde = 1). Medimos o máximo efetivo em diferentes configurações de adjust_maximum_thr
e user_sat, para saber exatamente o que cada opção faz.
"""
import sys, numpy as np, rawpy

def maximo_efetivo(p, **kw):
    with rawpy.imread(p) as r:
        r.unpack()
        bruto = r.raw_image_visible.astype(np.float64)
        cores = r.raw_colors_visible.copy()
        preto = np.array(r.black_level_per_channel, dtype=np.float64)
        out = r.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, output_bps=16, no_auto_bright=True,
                            use_camera_wb=True, output_color=rawpy.ColorSpace.raw, gamma=(1, 1),
                            user_flip=0, **kw)
    verde = (cores == 1)
    b = bruto[verde] - preto[1]; o = out[..., 1][verde].astype(np.float64)
    ok = (o > 2000) & (o < 60000) & (b > 0)
    razao = o[ok] / b[ok]
    m = preto[1] + 65535 / np.median(razao)
    # exatidão: quantos sítios batem com floor/round da fórmula
    previsto = np.floor(b[ok] * 65535 / (m - preto[1]))
    iguais = np.mean(np.abs(previsto - o[ok]) <= 1)
    return m, razao.std() / razao.mean(), iguais, int(out.max())

for p in sys.argv[1:]:
    print(p.split("/")[-1])
    for nome, kw in [("padrão (thr=0,75)", {}), ("thr=0 (tabela)", {"adjust_maximum_thr": 0.0}),
                     ("user_sat=14000", {"user_sat": 14000, "adjust_maximum_thr": 0.0})]:
        m, cv, iguais, mx = maximo_efetivo(p, **kw)
        print(f"   {nome:20s} máximo efetivo={m:9.1f}  variação={cv:.2e}  sítios exatos(±1)={iguais:.4f}  max saída={mx}")
