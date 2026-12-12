"""Avalia a triagem (D-44) contra rótulos dados à mão: acerto por sensibilidade, tempo e memória.

Uso:
    .venv\\Scripts\\python -X utf8 tools\\avaliar_triagem.py --rotulos ROTULOS.json PASTA [PASTA...]

ROTULOS.json: {"NOME_SEM_EXTENSAO": {"nitida": true|false|null, "olhos": "abertos"|"fechados"|null}}
(null ou ausente = sem rótulo seguro; não entra na conta). Guarde os rótulos FORA do projeto: eles
descrevem fotos pessoais. Aceita CR2 (prévia da câmera, como o programa) e JPG (só para calibrar).

Para cada sensibilidade conta: certas, erradas e "incertas" (o programa não decidiu; não é erro, mas
a foto vai para revisão). Mede o tempo da segunda passada (modelos já carregados).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import numpy as np  # noqa: E402
import psutil  # noqa: E402

from aeroraw.jobs.triagem import imagem_da_camera  # noqa: E402
from aeroraw.triagem import modelos as mod  # noqa: E402
from aeroraw.triagem.analise import analisar_imagem, decodificar_jpeg  # noqa: E402
from aeroraw.triagem.resultado import Nitidez, Olhos, Sensibilidade, classificar  # noqa: E402


def imagem(caminho: Path) -> np.ndarray:
    if caminho.suffix.upper() == ".CR2":
        return imagem_da_camera(str(caminho))
    rgb = decodificar_jpeg(caminho.read_bytes(), girar_pelo_exif=True)
    if rgb is None:
        raise SystemExit(f"não decodificou: {caminho}")
    return rgb


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--rotulos", type=Path, required=True)
    p.add_argument("pastas", nargs="+", type=Path)
    a = p.parse_args()
    rotulos = json.loads(a.rotulos.read_text(encoding="utf-8"))
    fotos = [f for pasta in a.pastas for f in sorted(pasta.iterdir()) if f.suffix.upper() in (".CR2", ".JPG", ".JPEG")]
    processo = psutil.Process()
    antes = processo.memory_info().rss
    modelos = mod.carregar()
    medidas, tempos = {}, []
    for passada in range(2):  # a primeira aquece (carga de bibliotecas e caches); vale a segunda
        tempos.clear()
        for f in fotos:
            t0 = time.perf_counter()
            medidas[f] = analisar_imagem(imagem(f), modelos)
            tempos.append(time.perf_counter() - t0)

    contas = {s: {"nitidez": [0, 0, 0], "olhos": [0, 0, 0]} for s in Sensibilidade}  # certas, erradas, incertas
    for f in fotos:
        m, rot = medidas[f], rotulos.get(f.stem, {})
        principal = m.principal()
        valor = (f"Crete {principal.crete:.3f}/{principal.crete_olhos:.3f}" if principal
                 else f"lap {m.laplaciano:7.1f}")
        piscar = [r.piscar for r in m.relevantes()]
        linha = [f"{f.stem[:22]:23}{valor:20} piscar {piscar!s:22}"]
        for s in Sensibilidade:
            c = classificar(m, s)
            linha.append(f"{s.value[0].upper()}:{c.nitidez.value[:3]}/{c.olhos.value[:3]}")
            if rot.get("nitida") is not None:
                if c.nitidez is Nitidez.INCERTA:
                    contas[s]["nitidez"][2] += 1
                else:
                    contas[s]["nitidez"][0 if (c.nitidez is Nitidez.NITIDA) == rot["nitida"] else 1] += 1
            if rot.get("olhos") is not None and c.olhos is not Olhos.NA:
                if c.olhos is Olhos.INCERTO:
                    contas[s]["olhos"][2] += 1
                else:
                    contas[s]["olhos"][0 if c.olhos.value == rot["olhos"] else 1] += 1
        print("  ".join(linha))
    print()
    for s, c in contas.items():
        n, o = c["nitidez"], c["olhos"]
        print(f"{s.value:6} nitidez: {n[0]} certas, {n[1]} erradas, {n[2]} incertas | "
              f"olhos: {o[0]} certos, {o[1]} errados, {o[2]} incertos")
    print(f"\ntempo por foto: mediana {np.median(tempos):.3f} s, máximo {max(tempos):.3f} s "
          f"({fotos[int(np.argmax(tempos))].name}), {len(fotos)} fotos")
    # pico do processo inteiro, registrado pelo Windows: inclui o que é alocado e solto DENTRO de cada foto
    memoria = processo.memory_info()
    pico = getattr(memoria, "peak_wset", memoria.rss)
    print(f"memória: {antes / 2**20:.0f} MB antes dos modelos, pico {pico / 2**20:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
