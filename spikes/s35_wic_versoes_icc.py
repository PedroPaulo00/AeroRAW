"""Spike 35 — Por que o WIC/ICM do Windows não converteu o ProPhoto v4 (s34)? Versão do perfil,
tipo de curva ou espaço de cor?

Para cada perfil (v2 e v4), a imagem de teste do s34 é codificada com a curva do PRÓPRIO perfil
(para tipo 3, gama única ou tabela) e decodificada pelo WIC (WPF ColorConvertedBitmap) e pelo
Firefox. Erro = diferença para o sRGB esperado (8 bits).
Uso: python -X utf8 spikes/s35_wic_versoes_icc.py PASTA_TEMPORARIA [perfil.icc ...]
"""
import json
import os
import struct
import subprocess
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from aeroraw.core.png_writer import chunk_iccp, codificar_png16  # noqa: E402

pasta = os.path.abspath(sys.argv[1])
os.makedirs(pasta, exist_ok=True)
PERFIS = sys.argv[2:] or [
    "src/aeroraw/resources/icc/ProPhoto-v4.icc", "spikes/icc_download/ProPhoto-v2-micro.icc",
    "src/aeroraw/resources/icc/AdobeCompat-v4.icc", "spikes/icc_download/AdobeCompat-v2.icc",
    "spikes/icc_download/sRGB-v2-micro.icc", "C:/Windows/System32/spool/drivers/color/sRGB Color Space Profile.icm",
]
ALVOS = np.array([(0.02, 0.02, 0.02), (0.18, 0.18, 0.18), (0.5, 0.5, 0.5), (0.9, 0.9, 0.9), (0.8, 0.05, 0.05),
                  (0.05, 0.6, 0.05), (0.05, 0.05, 0.8), (0.6, 0.35, 0.25), (0.05, 0.5, 0.6), (0.8, 0.7, 0.05)])
LADO = 32


def tags(icc):
    n = struct.unpack(">I", icc[128:132])[0]
    t = {}
    for k in range(n):
        s, o, z = struct.unpack(">4sII", icc[132 + 12 * k:144 + 12 * k])
        t[s] = icc[o:o + z]
    return t


def matriz(t):
    col = lambda x: [struct.unpack(">i", t[x][8 + 4 * j:12 + 4 * j])[0] / 65536 for j in range(3)]  # noqa: E731
    return np.array([col(b"rXYZ"), col(b"gXYZ"), col(b"bXYZ")]).T


def codificar(t, linear):
    """Inversa da TRC do perfil: linear (0–1) -> codificado (0–1)."""
    trc = t[b"rTRC"]
    if trc[:4] == b"para":
        g, a, b, c, d = (struct.unpack(">i", trc[12 + 4 * k:16 + 4 * k])[0] / 65536 for k in range(5))
        return np.where(linear < c * d, linear / c, (np.power(linear, 1 / g) - b) / a)
    n = struct.unpack(">I", trc[8:12])[0]
    if n == 1:
        return np.power(linear, 1 / (struct.unpack(">H", trc[12:14])[0] / 256))
    tabela = np.array(struct.unpack(f">{n}H", trc[12:12 + 2 * n])) / 65535
    return np.interp(linear, tabela, np.linspace(0, 1, n))


srgb = tags(open("src/aeroraw/resources/icc/sRGB-v4.icc", "rb").read())
esperado8 = np.rint(codificar(srgb, ALVOS) * 255).astype(int)
nomes = []
for caminho in PERFIS:
    icc = open(caminho, "rb").read()
    t = tags(icc)
    lin = (np.linalg.inv(matriz(t)) @ matriz(srgb) @ ALVOS.T).T
    v16 = np.clip(np.rint(codificar(t, np.clip(lin, 0, 1)) * 65535), 0, 65535).astype(np.uint16)
    img = np.zeros((LADO, LADO * len(ALVOS), 3), dtype=np.uint16)
    for i, v in enumerate(v16):
        img[:, i * LADO:(i + 1) * LADO] = v
    nome = f"v{icc[8]}_" + os.path.splitext(os.path.basename(caminho))[0].replace(" ", "_")
    nomes.append(nome)
    with open(os.path.join(pasta, nome + ".png"), "wb") as f:
        codificar_png16(f, img, chunks_auxiliares=[chunk_iccp("perfil", icc)])

ps = r"""
Add-Type -AssemblyName PresentationCore
$saida = @{}
foreach ($p in $args) {
  $fs = [System.IO.File]::OpenRead($p)
  $dec = [System.Windows.Media.Imaging.BitmapDecoder]::Create($fs, [System.Windows.Media.Imaging.BitmapCreateOptions]::PreservePixelFormat, [System.Windows.Media.Imaging.BitmapCacheOption]::OnLoad)
  $fs.Close()
  $q = $dec.Frames[0]
  $srgb = New-Object System.Windows.Media.ColorContext([System.Windows.Media.PixelFormats]::Bgra32)
  $erro = ""
  # ColorConvertedBitmap não aceita Rgb48 como entrada: Rgba64 mantém os 16 bits por canal
  $q64 = New-Object System.Windows.Media.Imaging.FormatConvertedBitmap($q, [System.Windows.Media.PixelFormats]::Rgba64, $null, 0)
  try { $f = New-Object System.Windows.Media.Imaging.ColorConvertedBitmap($q64, $q.ColorContexts[0], $srgb, [System.Windows.Media.PixelFormats]::Bgra32) }
  catch { $erro = $_.Exception.InnerException.Message; $f = $q }
  $c = New-Object System.Windows.Media.Imaging.FormatConvertedBitmap($f, [System.Windows.Media.PixelFormats]::Bgra32, $null, 0)
  $w = $c.PixelWidth; $buf = New-Object byte[] ($w * $c.PixelHeight * 4); $c.CopyPixels($buf, $w * 4, 0)
  $a = @(); for ($i = 0; $i -lt 10; $i++) { $o = (16 * $w + $i * 32 + 16) * 4; $a += ,@($buf[$o+2], $buf[$o+1], $buf[$o]) }
  $saida[[System.IO.Path]::GetFileNameWithoutExtension($p)] = @{ amostras = $a; erro = $erro }
}
$saida | ConvertTo-Json -Depth 5 -Compress
"""
script = os.path.join(pasta, "wic.ps1")
open(script, "w", encoding="utf-8-sig").write(ps)
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                    *[os.path.join(pasta, n + ".png") for n in nomes]], capture_output=True, text=True, encoding="utf-8")
wic = json.loads(r.stdout) if r.returncode == 0 else {}
if r.returncode != 0:
    print("WIC: ERRO", r.stderr[-600:])

html = os.path.join(pasta, "pagina.html")
with open(html, "w", encoding="utf-8") as f:
    f.write("<!doctype html><html><body style='margin:0;background:#000'>")
    for n in nomes:
        f.write(f"<div style='height:{LADO + 8}px'><img src='{n}.png' style='display:block'></div>")
    f.write("</body></html>")
captura = os.path.join(pasta, "captura.png")
if os.path.exists(captura):
    os.remove(captura)
perfil_ff = os.path.join(pasta, "perfil_firefox")
os.makedirs(perfil_ff, exist_ok=True)
subprocess.run([r"C:\Program Files\Mozilla Firefox\firefox.exe", "-no-remote", "-profile", perfil_ff, "--headless",
                "--window-size", f"400,{(LADO + 8) * len(nomes) + 20}", "--screenshot", captura,
                "file:///" + html.replace("\\", "/")], capture_output=True, timeout=120)
tela = np.asarray(Image.open(captura).convert("RGB")) if os.path.exists(captura) else None

print(f"{'perfil':48s} {'WIC máx':>8s} {'Firefox máx':>12s}")
for k, n in enumerate(nomes):
    w = "—"
    if n in wic:
        d = np.abs(np.array(wic[n]["amostras"], dtype=int) - esperado8).max()
        w = f"{d}" + (f" (exceção: {wic[n]['erro']})" if wic[n]["erro"] else "")
    fx = "—"
    if tela is not None:
        y0 = k * (LADO + 8)
        px = np.array([tela[y0 + LADO // 2, i * LADO + LADO // 2] for i in range(len(ALVOS))], dtype=int)
        fx = str(np.abs(px - esperado8).max())
    print(f"{n:48s} {w:>8s} {fx:>12s}")
