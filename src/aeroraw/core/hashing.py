"""SHA-256 de arquivos (lidos em blocos) e de imagens (lidas em faixas de linhas).

- ``sha256_arquivo`` comprova que o CR2 original não foi alterado.
- ``sha256_pixels`` identifica o conteúdo de uma imagem independentemente de como ela está
  na memória (visão recortada/girada ou array decodificado do PNG): é a base da comparação
  "pixels antes da gravação == pixels decodificados do PNG" do verificador.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

from .errors import traduzir_oserror

TAMANHO_BLOCO = 1 << 20  # 1 MiB


def sha256_arquivo(caminho: str | os.PathLike[str]) -> str:
    h = hashlib.sha256()
    try:
        with open(caminho, "rb") as f:  # somente leitura
            while bloco := f.read(TAMANHO_BLOCO):
                h.update(bloco)
    except OSError as e:
        raise traduzir_oserror(e, caminho) from e
    return h.hexdigest()


def sha256_pixels(imagem: np.ndarray, linhas_por_faixa: int = 256) -> str:
    """SHA-256 dos pixels em ordem de linhas, canais intercalados, uint16 little-endian.

    Aceita visões não contíguas; copia no máximo uma faixa por vez.
    """
    if imagem.dtype != np.uint16:
        raise ValueError(f"sha256_pixels espera uint16, recebeu {imagem.dtype}")
    h = hashlib.sha256()
    for y in range(0, imagem.shape[0], linhas_por_faixa):
        h.update(np.ascontiguousarray(imagem[y : y + linhas_por_faixa], dtype="<u2").tobytes())
    return h.hexdigest()
