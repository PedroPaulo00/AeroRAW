"""Spike 03 — Revelação 16 bits + codificação PNG + decodificação independente + comparação.

Uso: python s03_ida_e_volta.py ARQUIVO.CR2 ENCODER NIVEL FILTRO SAIDA_DIR
  ENCODER: proprio | opencv
Imprime uma linha JSON com tempos, tamanhos, pico de memória e resultado da verificação.
Cada execução roda em processo separado para medir o pico de memória isoladamente.
"""
import hashlib, json, os, sys, time
import numpy as np, psutil, rawpy, cv2
sys.path.insert(0, os.path.dirname(__file__))
from png16_prototipo import escrever_png16, ler_chunks

arq, encoder, nivel, filtro, saida = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]
proc = psutil.Process()
t0 = time.perf_counter()
with rawpy.imread(arq) as raw:
    rgb = raw.postprocess(
        demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
        output_bps=16,              # padrão do rawpy é 8 bits — obrigatório forçar 16
        no_auto_bright=True,        # evita o "auto brilho" que corta ~1% das altas luzes
        use_camera_wb=True,
        output_color=rawpy.ColorSpace.ProPhoto,
        gamma=(1, 1),               # saída linear; curva de transferência aplicada à parte
        highlight_mode=rawpy.HighlightMode.Clip,
    )
t_dec = time.perf_counter() - t0
mem_pos_decode = proc.memory_info().peak_wset
assert rgb.dtype == np.uint16 and rgb.shape[2] == 3
h_pix = hashlib.sha256(np.ascontiguousarray(rgb).tobytes()).hexdigest()

png = os.path.join(saida, os.path.basename(arq) + f".{encoder}.L{nivel}.{filtro}.png")
t1 = time.perf_counter()
if encoder == "proprio":
    escrever_png16(png, rgb, nivel=nivel, filtro=filtro)
else:
    ok, buf = cv2.imencode(".png", rgb[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, nivel])
    assert ok
    buf.tofile(png); del buf
t_enc = time.perf_counter() - t1

# Decodificação independente via OpenCV (libpng) — leitura em memória para suportar caminhos Unicode
t2 = time.perf_counter()
dec = cv2.imdecode(np.fromfile(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
t_ver = time.perf_counter() - t2
iguais = bool(dec is not None and dec.dtype == np.uint16 and dec.shape == rgb.shape and np.array_equal(dec, rgb[..., ::-1]))
h_dec = hashlib.sha256(np.ascontiguousarray(dec[..., ::-1]).tobytes()).hexdigest() if dec is not None else None
ihdr = [d for t, d in ler_chunks(png) if t == b"IHDR"][0]
print(json.dumps({
    "arquivo": os.path.basename(arq), "encoder": encoder, "nivel": nivel, "filtro": filtro,
    "dims": f"{rgb.shape[1]}x{rgb.shape[0]}", "dtype": str(rgb.dtype), "max": int(rgb.max()),
    "ihdr_bitdepth": ihdr[8], "ihdr_colortype": ihdr[9],
    "t_revelacao_s": round(t_dec, 2), "t_codificacao_s": round(t_enc, 2), "t_verificacao_s": round(t_ver, 2),
    "png_MB": round(os.path.getsize(png) / 1e6, 1),
    "pico_pos_revelacao_MB": round(mem_pos_decode / 2**20), "pico_total_MB": round(proc.memory_info().peak_wset / 2**20),
    "pixels_identicos": iguais, "sha_pixels_identico": h_pix == h_dec,
}, ensure_ascii=False))
if not os.environ.get("MANTER_PNG"):
    os.remove(png)  # arquivos de benchmark são grandes; mantém apenas se solicitado
