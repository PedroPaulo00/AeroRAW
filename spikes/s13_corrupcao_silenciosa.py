"""Spike 13 — Quantas corrupções pequenas no fluxo RAW passam sem erro, e quantas mudam pixels?"""
import hashlib, io, os, subprocess, sys
import numpy as np

ARQ = "tests/corpus/EOS_350D__IMG_1707.CR2"
INI = 3656146

def filho(semente, tam):
    import rawpy
    d = bytearray(open(ARQ, "rb").read())
    rng = np.random.default_rng(semente)
    pos = int(rng.integers(INI + 1000, len(d) - 1000))
    novo = rng.bytes(tam)
    d[pos:pos + tam] = bytes(x ^ 0x55 for x in d[pos:pos + tam]) if tam == 1 else novo
    with rawpy.imread(ARQ) as r:
        ref = r.raw_image.copy()
    try:
        with rawpy.imread(io.BytesIO(bytes(d))) as r:
            r.unpack(); a = r.raw_image
            print(f"SEMERRO {int((a != ref).sum())}")
    except Exception as e:
        print(f"ERRO {type(e).__name__}")

if len(sys.argv) > 1:
    filho(int(sys.argv[1]), int(sys.argv[2])); sys.exit()

for tam in (1, 16, 512):
    erro = silencioso_mudou = igual = aviso_sem_erro = 0
    for s in range(20):
        r = subprocess.run([sys.executable, __file__, str(s), str(tam)], capture_output=True, text=True, timeout=120)
        out = r.stdout.split()
        if not out or out[0] == "ERRO":
            erro += 1
        else:
            if int(out[1]):
                silencioso_mudou += 1
            else:
                igual += 1
            if r.stderr.strip():
                aviso_sem_erro += 1
    print(f"{tam:4d} byte(s) alterado(s), 20 casos: erro={erro} sem_erro_mas_pixels_mudaram={silencioso_mudou} sem_erro_e_iguais={igual} aviso_stderr_sem_erro={aviso_sem_erro}")
