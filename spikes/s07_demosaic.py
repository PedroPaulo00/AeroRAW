"""Spike 07 — Tempo e pico de memória de cada algoritmo de demosaicing disponível (processo isolado)."""
import json, sys, time, psutil, rawpy
arq, alg = sys.argv[1], sys.argv[2]
t = time.perf_counter()
with rawpy.imread(arq) as r:
    img = r.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm[alg], output_bps=16, no_auto_bright=True,
                        use_camera_wb=True, output_color=rawpy.ColorSpace.ProPhoto, gamma=(1, 1))
print(json.dumps({"alg": alg, "s": round(time.perf_counter() - t, 2), "pico_MB": round(psutil.Process().memory_info().peak_wset / 2**20), "dims": img.shape}))
