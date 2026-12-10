"""Spike 04 — Evidência: Pillow não preserva RGB 16 bits (leitura nem escrita)."""
import os, sys, numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from png16_prototipo import escrever_png16
rgb = (np.arange(64*64*3, dtype=np.uint32).reshape(64, 64, 3) * 97 % 65536).astype(np.uint16)
tmp = os.path.join(os.environ.get("TEMP", "."), "aeroraw_pillow_teste.png")
escrever_png16(tmp, rgb)
im = Image.open(tmp); im.load()
print("Pillow lê PNG RGB16 como modo:", im.mode, "| tipo numpy:", np.asarray(im).dtype)
try:
    Image.fromarray(rgb).save(tmp + ".pil.png"); print("Pillow gravou:", Image.open(tmp + ".pil.png").mode)
except Exception as e:
    print("Pillow falhou ao gravar uint16 HxWx3:", type(e).__name__, e)
os.remove(tmp)
