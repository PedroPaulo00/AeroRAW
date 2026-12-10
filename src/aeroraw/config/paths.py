"""Localização de recursos e pastas do aplicativo (desenvolvimento e executável)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def raiz_recursos() -> Path:
    """Raiz onde está a pasta ``vendor``: a do executável empacotado ou a do repositório."""
    empacotado = getattr(sys, "_MEIPASS", None)  # definido pelo PyInstaller
    if empacotado:
        return Path(empacotado)
    return Path(__file__).resolve().parents[3]


def caminho_exiftool() -> Path:
    return raiz_recursos() / "vendor" / "exiftool" / "exiftool.exe"


def pasta_dados() -> Path:
    """Configurações, logs e histórico. Local ao usuário; nada é enviado pela rede.

    A variável AERORAW_DADOS permite redirecionar (testes e versão portátil).
    """
    forcada = os.environ.get("AERORAW_DADOS")
    if forcada:
        return Path(forcada)
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "AeroRAW" if base else Path.home() / ".aeroraw"
