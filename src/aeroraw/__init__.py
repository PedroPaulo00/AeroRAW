"""AeroRAW Converter — conversão offline de Canon CR2 para PNG RGB de 16 bits."""
import os as _os

# A OpenBLAS do NumPy reserva ~30 MB de memória por núcleo assim que o NumPy é importado (medido
# na Etapa 8: 363 MB de memória privada num processador de 12 linhas, em CADA processo — janela,
# lista e conversões). O AeroRAW não usa álgebra linear (multiplicação de matrizes, inversões):
# o paralelismo vem das faixas (core/paralelo.py). Precisa vir antes de qualquer "import numpy".
_os.environ["OPENBLAS_NUM_THREADS"] = "1"

__version__ = "1.1.0"
