"""Log local com rotação. Sem telemetria: nada sai do computador.

Somente o processo principal escreve no arquivo (a rotação com vários processos
não é segura no Windows); o processo de trabalho devolve os erros pela conexão.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config.paths import pasta_dados

_NOME_HANDLER = "aeroraw_arquivo"


def configurar_logs(pasta: Path | None = None, nivel: int = logging.INFO) -> Path:
    """Configura o logger 'aeroraw' (idempotente) e devolve o caminho do arquivo."""
    pasta = pasta or pasta_dados() / "logs"
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "aeroraw.log"
    logger = logging.getLogger("aeroraw")
    logger.setLevel(nivel)
    for h in list(logger.handlers):
        if h.get_name() == _NOME_HANDLER:
            logger.removeHandler(h)
            h.close()
    handler = RotatingFileHandler(arquivo, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.set_name(_NOME_HANDLER)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    return arquivo
