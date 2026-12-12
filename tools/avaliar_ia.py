"""Avaliação de fotos pela IA local, pela linha de comando (Etapa 14, D-46).

    python -X utf8 tools/avaliar_ia.py --listar
    python -X utf8 tools/avaliar_ia.py --modelo NOME [--finalidade "portfólio"] [--salvar] FOTO.CR2 ...

Rodar esta ferramenta é o pedido explícito de usar a IA: não depende da opção do programa. Só fala com
um servidor neste computador (--endereco, padrão http://127.0.0.1:11434). Sem --salvar, nada é gravado.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aeroraw.core.errors import ErroAeroRAW  # noqa: E402
from aeroraw.ia import endereco, resultado  # noqa: E402
from aeroraw.jobs.avaliacao import OpcoesIA, avaliar_foto, comparar_avaliacoes, listar_modelos  # noqa: E402


def mostrar(nome: str, a: resultado.Avaliacao, segundos: float) -> None:
    print(f"\n### {nome} — {a.genero}: {a.assunto}  ({segundos:.0f} s)")
    print(f"Intenção presumida: {a.intencao}")
    for c in a.criterios:
        nota = "não se aplica" if c.nota is None else f"{c.nota:g}/10".replace(".", ",")
        print(f"  {c.nome:34} {c.peso:3}%  {nota:13} {c.justificativa}")
    print(f"Nota geral ponderada: {a.nota_geral:.1f}/10".replace(".", ","))
    if a.redistribuidos:
        print(f"Peso redistribuído, sem nota: {', '.join(a.redistribuidos)}")
    print(f"O ponto mais forte: {a.ponto_forte}")
    print(f"O que mais limita: {a.limitacao}")
    print(f"Uma melhoria prática: {a.melhoria}")
    print(f"Confiança: {a.confianca}. {a.confianca_explicacao}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--endereco", default=endereco.PADRAO)
    p.add_argument("--modelo", default="")
    p.add_argument("--finalidade", default="")
    p.add_argument("--listar", action="store_true", help="mostra os modelos do servidor e sai")
    p.add_argument("--salvar", action="store_true", help="guarda as avaliações na pasta de dados do programa")
    p.add_argument("fotos", nargs="*", type=Path)
    a = p.parse_args()
    opcoes = OpcoesIA(True, a.endereco, a.modelo, a.finalidade)
    try:
        if a.listar or not a.fotos:
            resposta = listar_modelos(opcoes)
            print(f"Servidor: {resposta['servidor']}")
            for m in resposta["modelos"]:
                print(f"  {m.nome:40} {'pode ser usado' if m.utilizavel else m.motivo}")
            return 0
        avaliadas = []
        for foto in a.fotos:
            inicio = time.monotonic()
            try:
                avaliacao = avaliar_foto(str(foto), opcoes, salvar=a.salvar)
            except ErroAeroRAW as e:
                print(f"\n### {foto.name}: {e.mensagem}\n    {e.detalhe}")
                continue
            avaliadas.append((foto.name, avaliacao))
            mostrar(foto.name, avaliacao, time.monotonic() - inicio)
        if len(avaliadas) > 1:
            print("\n### Ranking")
            for posicao, (nome, av) in enumerate(resultado.ordenar(avaliadas), 1):
                print(f"{posicao}. {nome}: {f'{av.nota_geral:.1f}'.replace('.', ',')}/10")
            print("\n" + comparar_avaliacoes(avaliadas, opcoes))
        return 0 if len(avaliadas) == len(a.fotos) else 1
    except ErroAeroRAW as e:
        print(f"{e.mensagem}\n  {e.detalhe}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
