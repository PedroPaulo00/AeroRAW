"""Compara dois PNG RGB 16 bits (decodificados pela libpng): igualdade, PSNR e SSIM.

Uso típico — auditoria de regressão entre versões, algoritmos ou computadores:
    python -X utf8 tools/comparar.py ANTIGO.png NOVO.png
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aeroraw.core.errors import ErroAeroRAW  # noqa: E402
from aeroraw.core.hashing import sha256_pixels  # noqa: E402
from aeroraw.core.metricas import comparar  # noqa: E402
from aeroraw.core.validator import decodificar_libpng  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    try:
        a, b = (decodificar_libpng(p) for p in argv)
    except ErroAeroRAW as e:
        print(f"ERRO [{e.codigo}] {e.mensagem}\n  detalhe: {e.detalhe}")
        return 1
    print(f"A: {argv[0]}  {a.shape[1]}x{a.shape[0]}  SHA-256 dos pixels {sha256_pixels(a)[:16]}…")
    print(f"B: {argv[1]}  {b.shape[1]}x{b.shape[0]}  SHA-256 dos pixels {sha256_pixels(b)[:16]}…")
    if a.shape != b.shape:
        print("Dimensões diferentes: comparação pixel a pixel impossível.")
        return 1
    c = comparar(a, b)
    if c.identicas:
        print("IDÊNTICAS bit a bit (PSNR = ∞, SSIM = 1).")
        return 0
    print(f"Pixels diferentes: {c.pixels_diferentes} ({c.fracao_diferente:.4%}) | diferença máxima: "
          f"{c.diferenca_maxima} níveis de 65535 | PSNR: {c.psnr_db:.2f} dB | SSIM: {c.ssim:.6f}")
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
