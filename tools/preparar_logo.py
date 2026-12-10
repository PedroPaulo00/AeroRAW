"""Prepara o logo usado pelo programa a partir da arte original (``AeroRAW_logo.png``, na raiz).

Três ajustes, nenhum no desenho:
- pontos soltos quase invisíveis, sobra da remoção do fundo (opacidade abaixo de 16 em 255), somem;
- o corpo, que veio com 99% de opacidade, passa a opaco;
- o desenho é centralizado num quadrado, com uma folga pequena, e reduzido para 256 pixels (o maior
  tamanho que o ícone do Windows usa).

Uso: python -X utf8 tools/preparar_logo.py
Depois: python -X utf8 packaging/gerar_icone.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
ORIGEM = RAIZ / "AeroRAW_logo.png"
DESTINO = RAIZ / "src" / "aeroraw" / "resources" / "logo" / "logo.png"
LADO = 256
_INVISIVEL, _OPACO = 16, 250   # limites de opacidade (0 a 255)
_FOLGA = 0.02                  # de cada lado, em relação à maior dimensão do desenho


def preparar(bgra: np.ndarray) -> np.ndarray:
    imagem = bgra.copy()
    alfa = imagem[:, :, 3]
    alfa[alfa < _INVISIVEL] = 0
    alfa[alfa >= _OPACO] = 255
    imagem[alfa == 0] = 0

    linhas, colunas = np.nonzero(alfa)
    recorte = imagem[linhas.min():linhas.max() + 1, colunas.min():colunas.max() + 1]
    altura, largura = recorte.shape[:2]
    lado = round(max(altura, largura) * (1 + 2 * _FOLGA))
    quadrado = np.zeros((lado, lado, 4), np.uint8)
    y, x = (lado - altura) // 2, (lado - largura) // 2
    quadrado[y:y + altura, x:x + largura] = recorte

    # Reduzir com a cor multiplicada pela opacidade: senão o preto "escondido" nos pixels
    # transparentes escurece a borda do desenho.
    flutuante = quadrado.astype(np.float32)
    peso = flutuante[:, :, 3:] / 255.0
    flutuante[:, :, :3] *= peso
    menor = cv2.resize(flutuante, (LADO, LADO), interpolation=cv2.INTER_AREA)
    peso = menor[:, :, 3:] / 255.0
    menor[:, :, :3] = np.divide(menor[:, :, :3], peso, out=np.zeros_like(menor[:, :, :3]), where=peso > 0)
    return np.clip(menor + 0.5, 0, 255).astype(np.uint8)


def main() -> int:
    bgra = cv2.imdecode(np.fromfile(ORIGEM, np.uint8), cv2.IMREAD_UNCHANGED)
    if bgra is None or bgra.ndim != 3 or bgra.shape[2] != 4:
        print(f"{ORIGEM}: esperado um PNG com transparência")
        return 1
    ok, dados = cv2.imencode(".png", preparar(bgra), [cv2.IMWRITE_PNG_COMPRESSION, 9])
    if not ok:
        print("falha ao codificar o PNG")
        return 1
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_bytes(dados.tobytes())
    print(f"{DESTINO} ({DESTINO.stat().st_size} bytes, {LADO} x {LADO})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
