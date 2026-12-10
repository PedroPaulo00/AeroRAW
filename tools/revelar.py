"""Revela um ou mais CR2 no processo de trabalho e mostra o resumo técnico (ferramenta de desenvolvimento).

Nenhum arquivo é gravado (a gravação do PNG é a Etapa 4).

Uso:
    python -X utf8 tools/revelar.py [opções] ARQUIVO.CR2 [OUTRO.CR2 ...]
    python -X utf8 tools/revelar.py --espaco SRGB tests/corpus/*.CR2

Opções: --algoritmo AHD|DHT|AAHD|DCB|PPG|VNG|LINEAR   --espaco SRGB|ADOBE_RGB|PROPHOTO
        --balanco camera|luz_do_dia|automatico        --altas-luzes recortar|preservar_sinal
        --area recorte_da_camera|area_visivel_total   --ignorar-memoria
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aeroraw.config.modes import AltasLuzes, Area, Balanco, OpcoesRevelacao  # noqa: E402
from aeroraw.core.color import EspacoCor  # noqa: E402
from aeroraw.core.demosaic import ALGORITMOS, PADRAO  # noqa: E402
from aeroraw.core.errors import ErroAeroRAW  # noqa: E402
from aeroraw.jobs.tasks import revelar_resumo  # noqa: E402
from aeroraw.jobs.worker import ProcessoTrabalho  # noqa: E402
from aeroraw.logging_setup import configurar_logs  # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivos", nargs="+")
    ap.add_argument("--algoritmo", default=PADRAO, choices=list(ALGORITMOS))
    ap.add_argument("--espaco", default="PROPHOTO", choices=[e.name for e in EspacoCor])
    ap.add_argument("--balanco", default=Balanco.CAMERA.value, choices=[b.value for b in Balanco])
    ap.add_argument("--altas-luzes", default=AltasLuzes.RECORTAR.value, choices=[a.value for a in AltasLuzes])
    ap.add_argument("--area", default=Area.CAMERA.value, choices=[a.value for a in Area])
    ap.add_argument("--ignorar-memoria", action="store_true")
    args = ap.parse_args(argv)
    opcoes = OpcoesRevelacao(
        algoritmo=args.algoritmo, balanco=Balanco(args.balanco), espaco=EspacoCor[args.espaco],
        altas_luzes=AltasLuzes(args.altas_luzes), area=Area(args.area),
        ignorar_limite_memoria=args.ignorar_memoria,
    )
    configurar_logs()
    falhas = 0
    with ProcessoTrabalho() as trabalho:
        for caminho in args.arquivos:
            print(f"\n== {caminho}")
            try:
                r = trabalho.executar(revelar_resumo, caminho, opcoes, tempo_limite=600)
            except ErroAeroRAW as e:
                falhas += 1
                print(f"  ERRO [{e.codigo}] {e.mensagem}\n  detalhe: {e.detalhe}")
                continue
            i, b, rc, e = r.info, r.info.nivel_branco, r.info.recorte, r.info.estatisticas
            print(f"  Tipo: {i.tipo.value} | Algoritmo: {i.algoritmo} | Espaço: {i.espaco.nome} | Altas luzes: {i.altas_luzes.value}")
            print(f"  Saída: {i.largura}x{i.altura} | Recorte ({rc.origem.value}): x={rc.x} y={rc.y} "
                  f"{rc.largura}x{rc.altura} | Rotação LibRaw: {i.rotacao_libraw}")
            print(f"  Preto: {i.niveis_preto} | Branco: {b.valor} ({b.origem.value}; tabela {b.tabela}; "
                  f"cortes por canal {b.cortes_por_canal})")
            mult = ", ".join(f"{m:.3f}" for m in i.multiplicadores_balanco) if i.multiplicadores_balanco else "calculado"
            print(f"  Balanço: {i.balanco.value} ({mult})")
            print(f"  Pixels com algum canal no máximo: {e.fracao_canal_no_maximo:.4%} | em zero: {e.fracao_canal_em_zero:.4%} "
                  f"| níveis distintos R/G/B: {e.niveis_distintos_por_canal}")
            pico = f"{r.memoria_pico / 2**20:.0f} MB" if r.memoria_pico else "n/d"
            print(f"  Tempo: {i.tempo_s:.2f} s | Memória estimada: {i.memoria_estimada / 2**20:.0f} MB | "
                  f"pico do processo: {pico}")
            print(f"  SHA-256 dos pixels: {r.sha256_pixels[:16]}… | original inalterado: {r.sha256_original[:16]}…")
            for aviso in i.avisos:
                print(f"  AVISO: {aviso}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
