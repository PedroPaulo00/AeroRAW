"""Spike 10 — OpenCV (libspng) detecta corrupção? E nosso leitor de chunks (CRC-32)?"""
import os, sys, numpy as np, cv2
sys.path.insert(0, os.path.dirname(__file__))
from png16_prototipo import escrever_png16, ler_chunks
rng = np.random.default_rng(1)
rgb = rng.integers(0, 65536, size=(512, 768, 3), dtype=np.uint16)
tmp = os.path.join(sys.argv[1], "corrupcao.png")
escrever_png16(tmp, rgb, nivel=6, filtro="up")
dados = bytearray(open(tmp, "rb").read())
print("intacto → OpenCV idêntico:", np.array_equal(cv2.imdecode(np.frombuffer(bytes(dados), np.uint8), cv2.IMREAD_UNCHANGED)[..., ::-1], rgb))
for pos in (len(dados)//3, len(dados)//2, len(dados) - 40):
    c = bytearray(dados); c[pos] ^= 0x01
    d = cv2.imdecode(np.frombuffer(bytes(c), np.uint8), cv2.IMREAD_UNCHANGED)
    cv = "falhou (None)" if d is None else ("decodificou IDÊNTICO" if np.array_equal(d[..., ::-1], rgb) else "decodificou DIFERENTE")
    open(tmp, "wb").write(c)
    try:
        ler_chunks(tmp); crc = "CRC ok"
    except AssertionError as e:
        crc = f"detectado: {e}"
    print(f"byte {pos} alterado → OpenCV: {cv} | leitor de chunks: {crc}")
os.remove(tmp)
