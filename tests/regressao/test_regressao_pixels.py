"""Regressão: os pixels de cada CR2 do acervo no Modo Fidelidade Máxima não podem mudar sem decisão.

Referências em ``referencias.json`` (geradas por tools/gerar_referencias.py, nunca à mão).
Se um teste daqui falhar:
1. confira se o ambiente mudou (LibRaw/NumPy: estão gravados no JSON e na mensagem de erro);
2. gere os dois PNG (versão antiga e nova) e compare com tools/comparar.py (PSNR/SSIM);
3. se a mudança for intencional, registre em DECISIONS.md/CHANGELOG.md e só então rode
   tools/gerar_referencias.py --substituir.
"""
import json
from pathlib import Path

import pytest
from conftest import arquivo_do_corpus

from aeroraw.core.pipeline import planejar
from aeroraw.core.relatorio import versoes_ambiente
from aeroraw.jobs.tasks import revelar_resumo
from aeroraw.jobs.worker import ProcessoTrabalho

pytestmark = [pytest.mark.corpus, pytest.mark.regressao]

REFERENCIAS = json.loads((Path(__file__).parent / "referencias.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


def test_referencias_bem_formadas():
    assert REFERENCIAS["versao_formato"] == 1 and len(REFERENCIAS["arquivos"]) == 11
    for ref in REFERENCIAS["arquivos"].values():
        assert len(ref["sha256_cr2"]) == len(ref["sha256_pixels"]) == 64


@pytest.mark.parametrize("nome", sorted(REFERENCIAS["arquivos"]))
def test_pixels_iguais_a_referencia(trabalho, nome):
    ref = REFERENCIAS["arquivos"][nome]
    r = trabalho.executar(revelar_resumo, str(arquivo_do_corpus(nome)), tempo_limite=600)
    assert r.sha256_original == ref["sha256_cr2"], "o arquivo do acervo não é o mesmo da referência"
    assert (r.info.largura, r.info.altura) == (ref["largura"], ref["altura"])
    atual = {k: versoes_ambiente()[k] for k in REFERENCIAS["ambiente"]}
    assert r.sha256_pixels == ref["sha256_pixels"], (
        f"pixels mudaram em {nome}. Ambiente da referência: {REFERENCIAS['ambiente']}; atual: {atual}. "
        "Compare as saídas com tools/comparar.py antes de atualizar a referência.")
    # Etapa 8: o bloco EXIF é gerado ANTES da revelação, com as dimensões do plano
    plano = planejar(str(arquivo_do_corpus(nome)))
    assert (plano.largura, plano.altura) == (ref["largura"], ref["altura"])
