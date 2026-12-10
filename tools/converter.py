"""Converte CR2 em PNG RGB 16 bits no processo de trabalho (ferramenta de desenvolvimento).

Uso:
    python -X utf8 tools/converter.py --destino PASTA [opções] ARQUIVO.CR2 [OUTRO.CR2 ...]

Opções de revelação: --espaco SRGB|ADOBE_RGB|PROPHOTO  --algoritmo AHD|...  (ver tools/revelar.py)
Opções de gravação:  --compressao 0-9  --filtro up|paeth|adaptativo|nenhum  --sem-metadados
                     --duplicados renomear|pular|substituir
Relatório:           --relatorio (mostra o relatório técnico completo)
                     O JSON de cada conversão (inclusive falhas) vai para a pasta de relatórios local.
Nunca sobrescreve um PNG existente, a menos que --duplicados substituir seja informado.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aeroraw.config.modes import AltasLuzes, Area, Balanco, OpcoesGravacao, OpcoesRevelacao  # noqa: E402
from aeroraw.core.color import EspacoCor  # noqa: E402
from aeroraw.core.demosaic import ALGORITMOS, PADRAO  # noqa: E402
from aeroraw.core.errors import ErroAeroRAW  # noqa: E402
from aeroraw.core.gravacao import PoliticaDuplicados  # noqa: E402
from aeroraw.core.png_writer import Filtro  # noqa: E402
from aeroraw.core.relatorio import montar_relatorio, relatorio_de_falha, salvar_relatorio, texto_relatorio  # noqa: E402
from aeroraw.jobs.tasks import converter_arquivo  # noqa: E402
from aeroraw.jobs.worker import ProcessoTrabalho  # noqa: E402
from aeroraw.logging_setup import configurar_logs  # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arquivos", nargs="+")
    ap.add_argument("--destino", default=None, help="pasta de destino (padrão: a do CR2)")
    ap.add_argument("--algoritmo", default=PADRAO, choices=list(ALGORITMOS))
    ap.add_argument("--espaco", default="PROPHOTO", choices=[e.name for e in EspacoCor])
    ap.add_argument("--balanco", default=Balanco.CAMERA.value, choices=[b.value for b in Balanco])
    ap.add_argument("--altas-luzes", default=AltasLuzes.RECORTAR.value, choices=[a.value for a in AltasLuzes])
    ap.add_argument("--area", default=Area.CAMERA.value, choices=[a.value for a in Area])
    ap.add_argument("--compressao", type=int, default=6)
    ap.add_argument("--filtro", default=Filtro.UP.value, choices=[f.value for f in Filtro])
    ap.add_argument("--sem-metadados", action="store_true")
    ap.add_argument("--duplicados", default=PoliticaDuplicados.RENOMEAR.value, choices=[p.value for p in PoliticaDuplicados])
    ap.add_argument("--relatorio", action="store_true", help="mostra o relatório técnico completo")
    args = ap.parse_args(argv)
    revelacao = OpcoesRevelacao(algoritmo=args.algoritmo, balanco=Balanco(args.balanco), espaco=EspacoCor[args.espaco],
                                altas_luzes=AltasLuzes(args.altas_luzes), area=Area(args.area))
    gravacao = OpcoesGravacao(pasta_destino=args.destino, compressao=args.compressao, filtro=Filtro(args.filtro),
                              metadados=not args.sem_metadados, duplicados=PoliticaDuplicados(args.duplicados))
    configurar_logs()
    falhas = 0
    with ProcessoTrabalho() as trabalho:
        for caminho in args.arquivos:
            print(f"\n== {caminho}")
            try:
                r = trabalho.executar(converter_arquivo, caminho, revelacao, gravacao, tempo_limite=900)
            except ErroAeroRAW as e:
                falhas += 1
                print(f"  ERRO [{e.codigo}] {e.mensagem}\n  detalhe: {e.detalhe}")
                print(f"  Relatório: {salvar_relatorio(relatorio_de_falha(caminho, e, revelacao, gravacao))}")
                continue
            rel = montar_relatorio(r)
            print(f"  Relatório: {salvar_relatorio(rel)}")
            if args.relatorio:
                print(texto_relatorio(rel))
                continue
            i, v = r.info, r.verificacao
            print(f"  PNG: {r.caminho_png}{'  (nome alterado: já existia um arquivo)' if r.nome_alterado else ''}")
            print(f"  {i.largura}x{i.altura} RGB 16 bits | {r.tamanho_png / 2**20:.1f} MB | {i.espaco.nome} | "
                  f"EXIF: {f'{r.tamanho_exif} bytes' if r.tamanho_exif else 'não gravado'}")
            print(f"  Chunks: {', '.join(v.chunks)} ({v.quantidade_idat} IDAT)")
            print(f"  Verificação: libpng decodificou pixels idênticos (SHA-256 {r.sha256_pixels[:16]}…), "
                  f"ICC idêntico, EXIF {'idêntico' if v.exif_identico else 'ausente por opção'}; CR2 inalterado")
            t = r.tempos
            print(f"  Tempos: revelação {t['revelacao']:.2f} s | metadados {t['metadados']:.2f} s | gravação "
                  f"{t['gravacao']:.2f} s | verificação {t['verificacao']:.2f} s | total {t['total']:.2f} s | "
                  f"pico {r.memoria_pico / 2**20:.0f} MB" if r.memoria_pico else "")
            for aviso in i.avisos:
                print(f"  AVISO: {aviso}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
