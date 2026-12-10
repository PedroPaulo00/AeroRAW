"""Spike 09 — pyspng (libspng) como decodificador independente de validação.

Verifica: dtype/forma em 16 bits, identidade de pixels, velocidade e detecção de
arquivo corrompido (byte alterado dentro de um IDAT → CRC inválido).
"""
import os, sys, time, numpy as np, pyspng, rawpy
sys.path.insert(0, os.path.dirname(__file__))
from png16_prototipo import escrever_png16
arq, saida = sys.argv[1], sys.argv[2]
with rawpy.imread(arq) as r:
    rgb = r.postprocess(output_bps=16, no_auto_bright=True, use_camera_wb=True, gamma=(1, 1), output_color=rawpy.ColorSpace.ProPhoto)
png = os.path.join(saida, "pyspng_teste.png")
escrever_png16(png, rgb, nivel=1, filtro="up")
dados = open(png, "rb").read()
t = time.perf_counter(); dec = pyspng.load(dados); dt = time.perf_counter() - t
print(f"pyspng: dtype={dec.dtype} shape={dec.shape} idêntico={np.array_equal(dec, rgb)} tempo={dt:.2f}s")
corr = bytearray(dados); corr[len(corr)//2] ^= 0xFF
try:
    pyspng.load(bytes(corr)); print("ARQUIVO CORROMPIDO NÃO DETECTADO")
except Exception as e:
    print("corrupção detectada:", type(e).__name__, str(e)[:80])
os.remove(png)
