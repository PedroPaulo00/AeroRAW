"""Benchmark de revelação + codificação PNG 16 bits + verificação, sobre o acervo de teste.

Executa spikes/s03_ida_e_volta.py em um processo separado por configuração (para medir
o pico de memória de forma isolada) e imprime uma tabela Markdown.

Uso:
    python tools/benchmark.py [--arquivos PADRAO] [--config "proprio 6 up" ...]

Será substituído na Etapa 8 por um benchmark sobre o pipeline definitivo (src/aeroraw).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SPIKE = RAIZ / "spikes" / "s03_ida_e_volta.py"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arquivos", default="*.CR2", help="padrão glob dentro de tests/corpus")
    ap.add_argument("--config", nargs="*", default=["proprio 6 up", "opencv 6 x"],
                    help='"ENCODER NIVEL FILTRO", ex.: "proprio 1 up"')
    args = ap.parse_args()

    arquivos = sorted((RAIZ / "tests" / "corpus").glob(args.arquivos))
    if not arquivos:
        print("Nenhum CR2 encontrado. Rode: python tools/baixar_corpus.py")
        return 1
    print("| arquivo | encoder | nível | filtro | dims | revelação s | codificação s | verificação s | PNG MB | pico MB | pixels idênticos |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    with tempfile.TemporaryDirectory(prefix="aeroraw_bench_") as tmp:
        for arq in arquivos:
            for cfg in args.config:
                r = subprocess.run([sys.executable, "-X", "utf8", str(SPIKE), str(arq), *cfg.split(), tmp],
                                   capture_output=True, text=True, encoding="utf-8")
                if r.returncode != 0:
                    print(f"| {arq.name} | {cfg} | ERRO: {r.stderr.strip().splitlines()[-1] if r.stderr else '?'} |")
                    continue
                d = json.loads(r.stdout.strip().splitlines()[-1])
                print(f"| {d['arquivo']} | {d['encoder']} | {d['nivel']} | {d['filtro']} | {d['dims']} | "
                      f"{d['t_revelacao_s']} | {d['t_codificacao_s']} | {d['t_verificacao_s']} | {d['png_MB']} | "
                      f"{d['pico_total_MB']} | {d['pixels_identicos'] and d['sha_pixels_identico']} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
