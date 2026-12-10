"""Interação com o Windows."""
from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("aeroraw.interface")


def abrir_pasta(pasta: str | os.PathLike[str]) -> bool:
    """Abre uma PASTA no Explorador. Nunca abre (nem executa) um arquivo.

    A barra no fim obriga o Windows a tratar o caminho como pasta: sem ela, ele pode procurar um
    programa de mesmo nome (a pasta ``x`` ao lado de ``x.exe``).
    """
    pasta = Path(pasta)
    if not pasta.is_dir():
        return False
    try:
        os.startfile(str(pasta.resolve()).rstrip("\\/") + os.sep)
    except OSError:
        log.exception("Não foi possível abrir a pasta %s", pasta)
        return False
    return True
