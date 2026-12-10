"""Spike 06 — PNG completo: curva derivada do perfil ICC v4 + iCCP + eXIf, com verificação cruzada.

1. Lê os parâmetros 'para' (função tipo 3) do rTRC do perfil e monta a LUT inversa
   linear→codificado em 65536 posições: os pixels ficam codificados exatamente
   com a curva que o perfil declara.
2. Revela o CR2 em linear 16 bits (gamma=(1,1)), aplica a LUT por faixas (in-place).
3. Grava PNG com iCCP (perfil comprimido) e eXIf (bloco TIFF do ExifTool).
4. Verifica: libpng decodifica idêntico; ExifTool lê ICC/EXIF; LittleCMS abre o perfil extraído.
"""
import hashlib, json, os, struct, subprocess, sys, zlib
import numpy as np, rawpy, cv2
from PIL import ImageCms
import io
sys.path.insert(0, os.path.dirname(__file__))
from png16_prototipo import escrever_png16, chunk, ler_chunks

cr2, icc_path, saida = sys.argv[1], sys.argv[2], sys.argv[3]
ET = os.path.join("vendor", "exiftool", "exiftool.exe")

def para_tipo3(icc: bytes):
    n = struct.unpack(">I", icc[128:132])[0]
    for i in range(n):
        sig, off, sz = struct.unpack(">4sII", icc[132+12*i:144+12*i])
        if sig == b"rTRC":
            x = icc[off:off+sz]
            assert x[:4] == b"para" and struct.unpack(">H", x[8:10])[0] == 3
            return [struct.unpack(">i", x[12+4*k:16+4*k])[0] / 65536 for k in range(5)]
    raise ValueError("rTRC não encontrado")

def lut_codificacao(g, a, b, c, d):
    """Inversa da função paramétrica ICC tipo 3: Y=(aX+b)^g se X>=d, senão Y=cX."""
    L = np.arange(65536, dtype=np.float64) / 65535.0
    X = np.where(L < c * d, L / c, (np.power(L, 1.0 / g) - b) / a)
    return np.clip(np.rint(X * 65535.0), 0, 65535).astype(np.uint16)

icc = open(icc_path, "rb").read()
# O espaço de saída da LibRaw TEM de corresponder ao perfil incorporado
nome = os.path.basename(icc_path)
espaco = rawpy.ColorSpace.ProPhoto if nome.startswith("ProPhoto") else (
    rawpy.ColorSpace.Adobe if nome.startswith("AdobeCompat") else rawpy.ColorSpace.sRGB)
print("perfil:", nome, "→ espaço LibRaw:", espaco.name)
params = para_tipo3(icc); lut = lut_codificacao(*params)
# Teste de ida e volta da LUT: decodificar com a função direta deve devolver ~ o linear
X = lut.astype(np.float64) / 65535; g, a, b, c, d = params
Y = np.where(X >= d, np.power(np.maximum(a*X + b, 0), g), c*X)
print("parâmetros para:", [round(p, 6) for p in params], "| erro máx. ida-volta da curva (em níveis de 16 bits):", round(float(np.abs(Y*65535 - np.arange(65536)).max()), 3))
print("LUT monotônica:", bool(np.all(np.diff(lut.astype(np.int32)) >= 0)), "| níveis distintos usados:", len(np.unique(lut)))

with rawpy.imread(cr2) as raw:
    rgb = raw.postprocess(demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD, output_bps=16, no_auto_bright=True,
                          use_camera_wb=True, output_color=espaco, gamma=(1, 1))
for y0 in range(0, rgb.shape[0], 256):                       # aplicação em faixas: sem cópia integral
    rgb[y0:y0+256] = lut[rgb[y0:y0+256]]
h, w = rgb.shape[:2]

exif_tmp = os.path.join(saida, "bloco.exif")
if os.path.exists(exif_tmp): os.remove(exif_tmp)
subprocess.run([ET, "-q", "-o", exif_tmp, "-tagsFromFile", cr2, "-exif:all", "-makernotes", "--IFD1:all",
                "-Orientation#=1", f"-ExifImageWidth={w}", f"-ExifImageHeight={h}"], stdin=subprocess.DEVNULL, check=True)
exif = open(exif_tmp, "rb").read()

nome_icc = os.path.splitext(nome)[0].encode("latin-1")
iccp = chunk(b"iCCP", nome_icc + b"\x00\x00" + zlib.compress(icc, 9))
exif_chunk = chunk(b"eXIf", exif)
png = os.path.join(saida, "completo.png")
escrever_png16(png, rgb, nivel=6, filtro="up", chunks_extras=[iccp, exif_chunk])

dec = cv2.imdecode(np.fromfile(png, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
print("libpng: idêntico =", bool(np.array_equal(dec, rgb[..., ::-1])), "| dtype", dec.dtype, "| shape", dec.shape)
print("ordem dos chunks:", [t.decode() for t, _ in ler_chunks(png) if t != b"IDAT"][:6], "...")
icc_lido = None
for t, dd in ler_chunks(png):
    if t == b"iCCP":
        icc_lido = zlib.decompress(dd[dd.index(b"\x00") + 2:])
print("ICC extraído idêntico ao original:", icc_lido == icc)
p = ImageCms.ImageCmsProfile(io.BytesIO(icc_lido)); print("LittleCMS abre ICC extraído:", ImageCms.getProfileDescription(p).strip())
r = subprocess.run([ET, "-j", "-G1", "-Make", "-Model", "-Orientation", "-ExifImageWidth", "-ExifImageHeight", "-ProfileDescription",
                    "-ImageWidth", "-ImageHeight", "-BitDepth", "-ColorType", "-LensModel", "-CanonModelID", png],
                   capture_output=True, text=True, stdin=subprocess.DEVNULL)
print(r.stdout)
r = subprocess.run([ET, "-validate", "-warning", "-a", png], capture_output=True, text=True, stdin=subprocess.DEVNULL)
print("ExifTool -validate:", r.stdout.strip())
