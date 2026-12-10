"""Inspeciona um ou mais CR2 e mostra os dados (ferramenta de desenvolvimento).

Uso:  python -X utf8 tools/inspecionar.py ARQUIVO.CR2 [OUTRO.CR2 ...]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aeroraw.core.errors import ErroAeroRAW  # noqa: E402
from aeroraw.jobs.tasks import inspecionar_arquivo  # noqa: E402
from aeroraw.jobs.worker import ProcessoTrabalho  # noqa: E402
from aeroraw.logging_setup import configurar_logs  # noqa: E402


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    configurar_logs()
    falhas = 0
    with ProcessoTrabalho() as trabalho:
        for caminho in argv:
            print(f"\n== {caminho}")
            try:
                r = trabalho.executar(inspecionar_arquivo, caminho, tempo_limite=120)
            except ErroAeroRAW as e:
                falhas += 1
                print(f"  ERRO [{e.codigo}] {e.mensagem}\n  detalhe: {e.detalhe}")
                continue
            s, d, m = r.sensor, r.dimensoes, r.metadados
            if m:
                print(f"  Câmera: {m.modelo} | Lente: {m.lente} | Data: {m.data_hora_original}")
            print(f"  Tipo: {s.tipo.value} | Área útil: {d.largura_visivel}x{d.altura_visivel} "
                  f"| Saída: {d.largura_saida}x{d.altura_saida} | Recorte da câmera: {d.recorte_camera}")
            print(f"  Preto: {s.niveis_preto} | Branco LibRaw: {s.nivel_branco} | Branco câmera: {s.nivel_branco_camera}")
            print(f"  ISO {s.iso:.0f} | {s.tempo_exposicao:.5g} s | f/{s.abertura:.1f} | {s.distancia_focal:.0f} mm")
            print(f"  Tamanho: {r.tamanho_bytes / 1e6:.1f} MB | SHA-256: {r.sha256[:16]}… (inalterado)")
            for aviso in r.avisos:
                print(f"  Aviso: {aviso}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
