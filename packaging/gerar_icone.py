"""Gera ``packaging/aeroraw.ico`` a partir do ícone desenhado por código (``ui/icones``).

O arquivo .ico guarda várias resoluções (16 a 256 px), cada uma como PNG embutido — formato aceito
pelo Windows desde o Vista. O ícone é original (nenhuma imagem de terceiros).
Uso: python packaging/gerar_icone.py
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aeroraw.ui import icones  # noqa: E402

TAMANHOS = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _png(tamanho: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not icones.pixmap("app", tamanho).save(buffer, "PNG"):
        raise RuntimeError(f"falha ao gerar o PNG de {tamanho} px")
    return bytes(buffer.data())


def main() -> int:
    _app = QApplication([])
    imagens = [(t, _png(t)) for t in TAMANHOS]
    # Cabeçalho ICONDIR (reservado, tipo 1 = ícone, quantidade) + uma ICONDIRENTRY por imagem.
    cabecalho = struct.pack("<HHH", 0, 1, len(imagens))
    deslocamento = 6 + 16 * len(imagens)
    entradas, dados = b"", b""
    for tamanho, png in imagens:
        lado = 0 if tamanho >= 256 else tamanho  # 0 significa 256 no formato ICO
        entradas += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(png), deslocamento + len(dados))
        dados += png
    destino = RAIZ / "packaging" / "aeroraw.ico"
    destino.write_bytes(cabecalho + entradas + dados)
    print(f"{destino} ({destino.stat().st_size} bytes, {len(imagens)} tamanhos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
