"""Spike 29 — As matrizes de saída da LibRaw são coerentes com os perfis ICC incorporados?

1. Do ICC: colorantes (rXYZ, gXYZ, bXYZ, adaptados a D50) -> matriz RGB->XYZ de cada espaço.
   Esperado sRGB->X = inv(M_X) @ M_sRGB.
2. Da LibRaw: revela o mesmo CR2 em sRGB, Adobe e ProPhoto (linear) e ajusta por mínimos
   quadrados a matriz A com saída_X = A @ saída_sRGB (pixels sem corte em ambos).
3. Compara A (medida) com a esperada pelo ICC.
"""
import struct, numpy as np, rawpy

def colorantes(caminho):
    d = open(caminho, "rb").read(); n = struct.unpack(">I", d[128:132])[0]; tags = {}
    for i in range(n):
        sig, off, sz = struct.unpack(">4sII", d[132 + 12 * i:144 + 12 * i]); tags[sig] = d[off:off + sz]
    col = lambda t: [struct.unpack(">i", tags[t][8 + 4 * k:12 + 4 * k])[0] / 65536 for k in range(3)]
    return np.array([col(b"rXYZ"), col(b"gXYZ"), col(b"bXYZ")]).T  # colunas = primárias

icc = "src/aeroraw/resources/icc/"
M = {n: colorantes(icc + f) for n, f in [("sRGB", "sRGB-v4.icc"), ("Adobe", "AdobeCompat-v4.icc"), ("ProPhoto", "ProPhoto-v4.icc")]}
print("Branco (soma das colunas) — deve ser D50 ≈ [0.9642 1.0 0.8249]:")
for n, m in M.items():
    print(f"   {n:8s}", m.sum(1).round(5))

saidas = {}
for esp in ("sRGB", "Adobe", "ProPhoto"):
    with rawpy.imread("tests/corpus/EOS_5D_Mark_III__5G4A9394.CR2") as r:
        saidas[esp] = r.postprocess(output_bps=16, no_auto_bright=True, use_camera_wb=True, gamma=(1, 1), user_flip=0,
                                    output_color=getattr(rawpy.ColorSpace, esp), adjust_maximum_thr=0.0,
                                    half_size=True).reshape(-1, 3).astype(np.float64)
s = saidas["sRGB"]
for esp in ("Adobe", "ProPhoto"):
    x = saidas[esp]
    ok = (s.min(1) > 300) & (s.max(1) < 60000) & (x.min(1) > 300) & (x.max(1) < 60000)
    A, *_ = np.linalg.lstsq(s[ok], x[ok], rcond=None); A = A.T
    esperado = np.linalg.inv(M[esp]) @ M["sRGB"]
    resid = x[ok] - s[ok] @ A.T
    print(f"\nsRGB -> {esp} (n={ok.sum()} pixels)")
    print("   medida (LibRaw):\n", A.round(5))
    print("   esperada (ICC):\n", esperado.round(5))
    print(f"   maior diferença de coeficiente: {np.abs(A - esperado).max():.5f} | resíduo RMS do ajuste: {np.sqrt((resid**2).mean()):.2f} níveis")
    # efeito prático: erro máximo em cores reais ao interpretar a saída da LibRaw com o perfil ICC
    err = np.abs(s[ok] @ A.T - s[ok] @ esperado.T).max(1) / 65535
    print(f"   discrepância nas cores da foto: mediana {np.median(err)*100:.3f}%  p99 {np.percentile(err,99)*100:.3f}% do fundo de escala")
