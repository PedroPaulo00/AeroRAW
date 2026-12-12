"""Triagem técnica: fotos borradas e olhos fechados, 100% offline (Etapa 12, DECISIONS.md D-44).

Módulos:
- ``resultado``: medidas e classificação. Leve (sem OpenCV nem NumPy): a interface pode importar.
- ``medidas``: as contas de imagem (Crete, laplaciano, recorte do rosto).
- ``modelos``: carga dos modelos de rosto, conferidos pelo SHA-256.
- ``analise``: de uma imagem RGB às medidas.
O que roda no processo de trabalho fica em ``jobs/triagem.py``.

A triagem só ANALISA a prévia JPEG que a câmera gravou no CR2. Nunca altera a conversão.
Este ``__init__`` não importa nada: importar ``aeroraw.triagem.resultado`` não pode carregar o OpenCV.
"""
