"""Abre a interface gráfica no ambiente de desenvolvimento.

Uso:
    .venv\\Scripts\\python tools\\abrir.py [fotos.CR2 ...]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

if __name__ == "__main__":
    from aeroraw.__main__ import main

    sys.exit(main())
