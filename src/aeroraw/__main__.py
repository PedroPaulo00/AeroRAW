"""``python -m aeroraw [fotos.CR2 ...]`` abre a interface gráfica."""
from __future__ import annotations

import multiprocessing
import sys


def main() -> int:
    multiprocessing.freeze_support()  # necessário no executável (Etapa 10)
    # Importado aqui: o processo de trabalho reimporta o módulo principal e não deve carregar o Qt.
    from aeroraw.ui.app import executar

    return executar(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
