"""Spike 12 — Reação da LibRaw a CR2 danificados. Cada caso roda em processo próprio.

Uso interno: sem argumentos gera os casos e chama a si mesmo por caso.
"""
import io, os, struct, subprocess, sys
import numpy as np

def rodar(caminho):
    import rawpy
    etapa = "abrir"
    try:
        with open(caminho, "rb") as f, rawpy.imread(f) as r:
            etapa = "unpack"; r.unpack()
            etapa = "ler"; a = r.raw_image_visible; resumo = f"min={a.min()} max={a.max()} média={a.mean():.1f}"
            etapa = "postprocess"; r.postprocess(half_size=True, output_bps=16)
        print(f"SEM ERRO | {resumo}")
    except Exception as e:
        print(f"ERRO em {etapa}: {type(e).__name__}: {e}")

if len(sys.argv) > 1:
    rodar(sys.argv[1]); sys.exit()

orig = open("tests/corpus/EOS_5D_Mark_III__5G4A9394.CR2", "rb").read()
ini_raw, n = 3309636, len(orig)
meio = ini_raw + (n - ini_raw) // 2
def alt(pos, bloco):
    b = bytearray(orig); b[pos:pos+len(bloco)] = bloco; return bytes(b)
rng = np.random.default_rng(7)
casos = {
    "intacto": orig,
    "trunc_99pct": orig[:int(n*0.99)], "trunc_menos_2_bytes": orig[:-2], "trunc_50pct": orig[:n//2],
    "trunc_inicio_raw": orig[:ini_raw+100], "trunc_10pct": orig[:n//10], "so_cabecalho": orig[:16], "vazio": b"",
    "zeros_64k_no_raw": alt(meio, bytes(65536)), "lixo_64k_no_raw": alt(meio, rng.bytes(65536)),
    "um_byte_no_raw": alt(meio, bytes([orig[meio] ^ 0x10])),
    "huffman_destruido": alt(ini_raw+4, rng.bytes(200)),
    "ifd_destruido": alt(72036, rng.bytes(200)),
    "texto": b"isto nao e uma foto" * 1000,
    "jpeg_renomeado": orig[93772:1572932],
}
pasta = sys.argv[0] and os.path.join(os.environ["TEMP"], "aeroraw_s12"); os.makedirs(pasta, exist_ok=True)
for nome, dados in casos.items():
    p = os.path.join(pasta, nome + ".CR2")
    open(p, "wb").write(dados)
    r = subprocess.run([sys.executable, "-X", "utf8", __file__, p], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    err = " / ".join(r.stderr.strip().splitlines()[:2])
    print(f"{nome:22s} rc={r.returncode:<11d} {r.stdout.strip()}" + (f"  [stderr: {err[:120]}]" if err else ""))
    os.remove(p)
