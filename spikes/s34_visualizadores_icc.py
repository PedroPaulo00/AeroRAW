"""Spike 34 — Os visualizadores interpretam corretamente o PNG 16 bits com perfil ICC v4? (D-07)

Imagem de teste: 10 cores-alvo conhecidas (cinzas e cores saturadas DENTRO do gamut sRGB),
32x32 px cada, gravadas pelo nosso codificador em três versões:
  A) ProPhoto RGB + perfil ProPhoto-v4 (o padrão do AeroRAW)
  B) sRGB + perfil sRGB-v4 (controle: o mesmo resultado esperado)
  C) os MESMOS pixels de A, SEM perfil (mostra o erro de um visualizador que ignora o ICC)

Valores esperados na tela (sRGB 8 bits) calculados pela matemática do ICC (matriz/TRC, D50,
colorimétrico relativo) — o mesmo que um CMM faz com perfis matriz/TRC.

Motores testados:
  1) WIC + ICM do Windows (WPF ColorConvertedBitmap, via PowerShell): base de cor do Windows;
  2) Firefox (gecko/qcms) em modo sem janela (--screenshot).
Uso: python -X utf8 spikes/s34_visualizadores_icc.py PASTA_TEMPORARIA
"""
import json
import os
import struct
import subprocess
import sys

import numpy as np
from PIL import Image  # só para LER a captura de tela 8 bits do Firefox (spike, fora do pipeline)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from aeroraw.core.color import EspacoCor, curva_do_perfil, perfil_icc  # noqa: E402
from aeroraw.core.png_writer import chunk_iccp, codificar_png16  # noqa: E402

pasta = os.path.abspath(sys.argv[1])
os.makedirs(pasta, exist_ok=True)

ALVOS = [  # sRGB LINEAR
    (0.02, 0.02, 0.02), (0.18, 0.18, 0.18), (0.5, 0.5, 0.5), (0.9, 0.9, 0.9),
    (0.8, 0.05, 0.05), (0.05, 0.6, 0.05), (0.05, 0.05, 0.8), (0.6, 0.35, 0.25),
    (0.05, 0.5, 0.6), (0.8, 0.7, 0.05),
]
LADO = 32


def matriz(espaco):
    icc = perfil_icc(espaco)
    n = struct.unpack(">I", icc[128:132])[0]
    tags = {}
    for k in range(n):
        sig, pos, tam = struct.unpack(">4sII", icc[132 + 12 * k:144 + 12 * k])
        tags[sig] = icc[pos:pos + tam]
    col = lambda t: [struct.unpack(">i", tags[t][8 + 4 * j:12 + 4 * j])[0] / 65536 for j in range(3)]  # noqa: E731
    return np.array([col(b"rXYZ"), col(b"gXYZ"), col(b"bXYZ")]).T


def codificar16(linear, espaco):
    c = curva_do_perfil(perfil_icc(espaco))
    return np.clip(np.rint(c.para_codificado(np.clip(linear, 0, 1)) * 65535), 0, 65535).astype(np.uint16)


alvos = np.array(ALVOS)
prophoto_lin = (np.linalg.inv(matriz(EspacoCor.PROPHOTO)) @ matriz(EspacoCor.SRGB) @ alvos.T).T
assert prophoto_lin.min() >= 0 and prophoto_lin.max() <= 1
esperado8 = np.rint(curva_do_perfil(perfil_icc(EspacoCor.SRGB)).para_codificado(alvos) * 255).astype(int)


def imagem(valores16):
    img = np.zeros((LADO, LADO * len(ALVOS), 3), dtype=np.uint16)
    for i, v in enumerate(valores16):
        img[:, i * LADO:(i + 1) * LADO] = v
    return img


arquivos = {
    "A_prophoto_v4": (imagem(codificar16(prophoto_lin, EspacoCor.PROPHOTO)), EspacoCor.PROPHOTO),
    "B_srgb_v4": (imagem(codificar16(alvos, EspacoCor.SRGB)), EspacoCor.SRGB),
    "C_prophoto_sem_icc": (imagem(codificar16(prophoto_lin, EspacoCor.PROPHOTO)), None),
}
for nome, (img, espaco) in arquivos.items():
    aux = [chunk_iccp(espaco.value.arquivo_icc[:-4], perfil_icc(espaco))] if espaco else []
    with open(os.path.join(pasta, nome + ".png"), "wb") as f:
        codificar_png16(f, img, chunks_auxiliares=aux)


def centros(px):  # px: H x W x 3 (8 bits), imagem de teste começando em (0, 0)
    return np.array([px[LADO // 2, i * LADO + LADO // 2, :3] for i in range(len(ALVOS))], dtype=int)


def relatar(motor, nome, obtido):
    dif = np.abs(obtido - esperado8)
    print(f"  {motor:8s} {nome:20s} diferença máx. {dif.max():3d}/255 | média {dif.mean():5.2f}")
    return int(dif.max())


print("Esperado (sRGB 8 bits):", esperado8.tolist())
resultados = {}

# ---------------------------------------------------------------- 1) WIC/ICM do Windows
ps = r"""
Add-Type -AssemblyName PresentationCore
$saida = @{}
foreach ($p in $args) {
  $fs = [System.IO.File]::OpenRead($p)
  $dec = [System.Windows.Media.Imaging.BitmapDecoder]::Create($fs, [System.Windows.Media.Imaging.BitmapCreateOptions]::PreservePixelFormat, [System.Windows.Media.Imaging.BitmapCacheOption]::OnLoad)
  $fs.Close()
  $quadro = $dec.Frames[0]
  $ctx = $quadro.ColorContexts
  $fonte = $quadro
  $n = 0
  if ($ctx -ne $null -and $ctx.Count -gt 0) {
    $n = $ctx.Count
    $srgb = New-Object System.Windows.Media.ColorContext([System.Windows.Media.PixelFormats]::Bgra32)
    # ColorConvertedBitmap recusa Rgb48 ("formato de pixel sem suporte", s35): Rgba64 mantém 16 bits
    $q64 = New-Object System.Windows.Media.Imaging.FormatConvertedBitmap($quadro, [System.Windows.Media.PixelFormats]::Rgba64, $null, 0)
    $fonte = New-Object System.Windows.Media.Imaging.ColorConvertedBitmap($q64, $ctx[0], $srgb, [System.Windows.Media.PixelFormats]::Bgra32)
  }
  $conv = New-Object System.Windows.Media.Imaging.FormatConvertedBitmap($fonte, [System.Windows.Media.PixelFormats]::Bgra32, $null, 0)
  $w = $conv.PixelWidth; $h = $conv.PixelHeight
  $buf = New-Object byte[] ($w * $h * 4)
  $conv.CopyPixels($buf, $w * 4, 0)
  $amostras = @()
  for ($i = 0; $i -lt 10; $i++) { $o = (16 * $w + $i * 32 + 16) * 4; $amostras += ,@($buf[$o+2], $buf[$o+1], $buf[$o]) }
  $saida[[System.IO.Path]::GetFileNameWithoutExtension($p)] = @{ contextos = $n; formato = $quadro.Format.ToString(); amostras = $amostras }
}
$saida | ConvertTo-Json -Depth 5 -Compress
"""
# "Stop": uma falha de conversão deve aparecer como erro, nunca passar em silêncio (lição do s35)
ps = '$ErrorActionPreference = "Stop"' + "\n" + ps
script = os.path.join(pasta, "wic.ps1")
open(script, "w", encoding="utf-8-sig").write(ps)
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                    *[os.path.join(pasta, n + ".png") for n in arquivos]], capture_output=True, text=True, encoding="utf-8")
print("\n1) WIC/ICM do Windows (WPF)")
if r.returncode != 0:
    print("  ERRO:", r.stderr.strip()[-800:])
else:
    d = json.loads(r.stdout)
    for nome in arquivos:
        info = d[nome]
        print(f"  {nome}: formato decodificado {info['formato']}, perfis ICC reconhecidos: {info['contextos']}")
        resultados[("WIC", nome)] = relatar("WIC", nome, np.array(info["amostras"], dtype=int))

# ---------------------------------------------------------------- 2) Firefox
firefox = r"C:\Program Files\Mozilla Firefox\firefox.exe"
print("\n2) Firefox (modo sem janela, captura de tela)")
if not os.path.exists(firefox):
    print("  Firefox não instalado")
else:
    html = os.path.join(pasta, "pagina.html")
    with open(html, "w", encoding="utf-8") as f:
        f.write("<!doctype html><html><body style='margin:0;background:#000'>")
        for nome in arquivos:
            f.write(f"<div style='height:{LADO + 8}px'><img src='{nome}.png' style='display:block'></div>")
        f.write("</body></html>")
    perfil = os.path.join(pasta, "perfil_firefox")
    os.makedirs(perfil, exist_ok=True)
    captura = os.path.join(pasta, "captura.png")
    if os.path.exists(captura):
        os.remove(captura)
    r = subprocess.run([firefox, "-no-remote", "-profile", perfil, "--headless", "--window-size", "400,200",
                        "--screenshot", captura, "file:///" + html.replace("\\", "/")],
                       capture_output=True, text=True, timeout=120)
    if not os.path.exists(captura):
        print("  sem captura:", r.stderr[-500:])
    else:
        tela = np.asarray(Image.open(captura).convert("RGB"))
        print(f"  captura {tela.shape[1]}x{tela.shape[0]}")
        for k, nome in enumerate(arquivos):
            y0 = k * (LADO + 8)
            resultados[("Firefox", nome)] = relatar("Firefox", nome, centros(tela[y0:y0 + LADO]))

print("\nResumo (diferença máxima em níveis de 8 bits):", {f"{m} {n}": v for (m, n), v in resultados.items()})
