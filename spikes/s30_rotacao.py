"""Spike 30 — A rotação da LibRaw (flip) é uma permutação pura equivalente a np.rot90?"""
import os, shutil, subprocess, tempfile, numpy as np, rawpy
ET = os.path.abspath("vendor/exiftool/exiftool.exe")
ORIG = "tests/corpus/EOS_350D__IMG_1707.CR2"
kw = dict(demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, output_bps=16, no_auto_bright=True, use_camera_wb=True,
          output_color=rawpy.ColorSpace.ProPhoto, gamma=(1, 1), adjust_maximum_thr=0.0)
with rawpy.imread(ORIG) as r:
    base = r.postprocess(user_flip=0, **kw)
candidatos = {"rot90 k=1 (anti-horário)": lambda a: np.rot90(a, 1), "rot90 k=2 (180°)": lambda a: np.rot90(a, 2),
              "rot90 k=3 (horário)": lambda a: np.rot90(a, 3)}
with tempfile.TemporaryDirectory() as tmp:
    for o in (3, 6, 8):
        c = os.path.join(tmp, f"o{o}.CR2"); shutil.copy(ORIG, c)
        subprocess.run([ET, "-config", "", "-q", "-overwrite_original", "-n", f"-IFD0:Orientation={o}", c], check=True, stdin=subprocess.DEVNULL)
        with rawpy.imread(c) as r:
            flip = r.sizes.flip
            girada = r.postprocess(**kw)  # usa a orientação do arquivo
        iguais = [n for n, f in candidatos.items() if f(base).shape == girada.shape and np.array_equal(f(base), girada)]
        print(f"Orientation={o} flip={flip}: saída LibRaw {girada.shape[1]}x{girada.shape[0]} idêntica a: {iguais or 'NENHUMA'}")
