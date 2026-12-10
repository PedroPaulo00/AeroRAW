"""Spike 01 — Inventário das capacidades reais do rawpy/LibRaw instalados.

Objetivo: não confiar em documentação; perguntar à biblioteca compilada
quais algoritmos de demosaicing e espaços de cor estão de fato disponíveis.
"""
import rawpy

print("rawpy:", rawpy.__version__)
print("LibRaw:", rawpy.libraw_version)
print("flags de compilação:", rawpy.flags)

print("\nAlgoritmos de demosaicing:")
for alg in rawpy.DemosaicAlgorithm:
    try:
        ok = alg.isSupported
    except Exception as e:  # noqa: BLE001
        ok = f"erro: {e}"
    print(f"  {alg.name:12s} valor={alg.value:2d} suportado={ok}")

print("\nEspaços de cor de saída:", [c.name for c in rawpy.ColorSpace])
print("Modos de altas luzes:", [h for h in dir(rawpy.HighlightMode) if not h.startswith('_')])
print("FBDD:", [c.name for c in rawpy.FBDDNoiseReductionMode])
import inspect
print("\nParâmetros de postprocess/Params:")
print(inspect.signature(rawpy.Params.__init__))
