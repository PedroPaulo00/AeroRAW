"""Spike 33 — Recorte da LibRaw (sizes.crop_*) vs bordas da Canon (SensorInfo) vs JPEG da câmera."""
import glob, json, os, subprocess, sys
import rawpy
ET = os.path.abspath("vendor/exiftool/exiftool.exe")
for p in sorted(glob.glob("tests/corpus/*.CR2")) + sorted(glob.glob(sys.argv[1] + "/*.CR2")):
    e = json.loads(subprocess.run([ET, "-config", "", "-j", "-n", "-SensorLeftBorder", "-SensorTopBorder", "-SensorRightBorder",
                                   "-SensorBottomBorder", "-ExifImageWidth", "-ExifImageHeight", p],
                                  capture_output=True, stdin=subprocess.DEVNULL).stdout)[0]
    with rawpy.imread(p) as r:
        s = r.sizes
    L, T, R, B = (e.get(k) for k in ("SensorLeftBorder", "SensorTopBorder", "SensorRightBorder", "SensorBottomBorder"))
    canon = (R - L + 1, B - T + 1)
    jpeg = (e.get("ExifImageWidth"), e.get("ExifImageHeight"))
    libraw = (s.crop_width, s.crop_height)
    print(f"{os.path.basename(p)[:28]:28s} Canon={canon} JPEG={jpeg} LibRaw={libraw} "
          f"{'OK' if canon == jpeg else 'CANON≠JPEG'} {'' if libraw == jpeg else '<- LibRaw diverge'}")
