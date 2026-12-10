"""Spike 14 — Caminhos Unicode (rawpy e ExifTool) e orientação forçada em cópia temporária."""
import io, json, os, shutil, subprocess, sys, tempfile
import rawpy

ET = os.path.abspath("vendor/exiftool/exiftool.exe")
ORIG = "tests/corpus/EOS_350D__IMG_1707.CR2"

def exiftool(*args):
    entrada = "\n".join(args) + "\n"
    r = subprocess.run([ET, "-config", "", "-@", "-"], input=entrada.encode("utf-8"), capture_output=True, timeout=60)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")

with tempfile.TemporaryDirectory() as tmp:
    pasta = os.path.join(tmp, "Fotos São João — 写真 & (teste) ç")
    os.makedirs(pasta)
    p = os.path.join(pasta, "ação 夏.CR2"); shutil.copy(ORIG, p)
    try:
        with rawpy.imread(p) as r:
            r.unpack(); print("rawpy caminho str Unicode: OK", r.sizes.width)
    except Exception as e:
        print("rawpy caminho str Unicode: FALHA", type(e).__name__, e)
    with open(p, "rb") as f, rawpy.imread(f) as r:
        print("rawpy via objeto arquivo: OK", r.sizes.width)
    rc, out, err = exiftool("-charset", "filename=utf8", "-j", "-n", "-Make", "-Model", "-Orientation", p)
    print("exiftool Unicode:", rc, " ".join(out.split()), err.strip())
    for o in (1, 3, 6, 8):
        c = os.path.join(tmp, f"o{o}.CR2"); shutil.copy(ORIG, c)
        rc, out, err = exiftool("-overwrite_original", "-n", f"-Orientation={o}", f"-IFD0:Orientation={o}", c)
        rc2, out2, _ = exiftool("-j", "-n", "-a", "-G1", "-Orientation", "-CameraOrientation", c)
        with rawpy.imread(c) as r:
            s = r.sizes
            img = r.postprocess(half_size=True, output_bps=16)
        print(f"orientação={o}: rc={rc} flip={s.flip} sizes={s.width}x{s.height} postprocess(half)={img.shape[1]}x{img.shape[0]} tags={json.loads(out2)[0]}")
