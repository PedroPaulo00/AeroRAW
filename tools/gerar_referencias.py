"""Gera as referências de regressão: SHA-256 dos pixels de cada CR2 do acervo no Modo Fidelidade Máxima.

Uso:
    python -X utf8 tools/gerar_referencias.py              # cria tests/regressao/referencias.json
    python -X utf8 tools/gerar_referencias.py --substituir # substitui (mudança INTENCIONAL de pixels)

Substituir as referências é uma decisão: antes, compare a saída antiga e a nova com
tools/comparar.py e registre o motivo em DECISIONS.md e CHANGELOG.md.
Os valores dependem do ambiente (LibRaw, NumPy): ele é gravado junto.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from aeroraw.core.relatorio import versoes_ambiente  # noqa: E402
from aeroraw.jobs.tasks import revelar_resumo  # noqa: E402

DESTINO = RAIZ / "tests" / "regressao" / "referencias.json"
CORPUS = RAIZ / "tests" / "corpus"
_AMBIENTE = ("AeroRAW Converter", "rawpy", "LibRaw", "NumPy", "Python")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--substituir", action="store_true")
    args = ap.parse_args(argv)
    if DESTINO.exists() and not args.substituir:
        print(f"{DESTINO} já existe; nada foi alterado (use --substituir, com justificativa).")
        return 1
    arquivos = sorted(CORPUS.glob("*.CR2"))
    if not arquivos:
        print("Acervo vazio: rode tools/baixar_corpus.py")
        return 1
    referencias = {}
    for cr2 in arquivos:
        r = revelar_resumo(str(cr2))
        referencias[cr2.name] = {
            "sha256_cr2": r.sha256_original,
            "sha256_pixels": r.sha256_pixels,
            "largura": r.info.largura,
            "altura": r.info.altura,
        }
        print(f"{cr2.name}: {r.info.largura}x{r.info.altura} {r.sha256_pixels}")
    ambiente = versoes_ambiente()
    dados = {
        "versao_formato": 1,
        "gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        "opcoes": "Modo Fidelidade Máxima (OpcoesRevelacao padrão)",
        "ambiente": {k: ambiente[k] for k in _AMBIENTE},
        "arquivos": referencias,
    }
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Gravado: {DESTINO} ({len(referencias)} arquivos)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
