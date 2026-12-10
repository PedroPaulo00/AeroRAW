"""Ponto de entrada do executável (PyInstaller). Mesmo comportamento de ``python -m aeroraw``.

O processo de trabalho é o próprio executável reiniciado pelo ``multiprocessing``; o
``freeze_support()`` dentro de ``main()`` desvia essa execução antes de qualquer interface.
"""
import sys

import aeroraw  # define OPENBLAS_NUM_THREADS=1 antes do NumPy (aeroraw/__init__.py)
from aeroraw.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
