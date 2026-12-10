"""Relatório técnico (core/relatorio.py): falhas, texto, gravação no histórico local e ambiente.

O relatório de uma conversão aprovada é testado sobre um CR2 real em
tests/integration/test_conversao_corpus.py.
"""
import hashlib
import json
from dataclasses import replace

import pytest

from aeroraw.config.modes import Balanco, OpcoesGravacao, OpcoesRevelacao
from aeroraw.core.color import EspacoCor
from aeroraw.core.errors import (
    ConversaoCancelada,
    DestinoExistente,
    FalhaDecodificacao,
)
from aeroraw.core.relatorio import (
    VERSAO_FORMATO,
    _modo,
    _valor,
    pasta_relatorios,
    relatorio_de_falha,
    salvar_relatorio,
    texto_relatorio,
    versoes_ambiente,
)


def test_versoes_do_ambiente():
    v = versoes_ambiente()
    assert set(v) == {"AeroRAW Converter", "Python", "rawpy", "LibRaw", "NumPy", "zlib",
                      "Decodificador de verificação", "ExifTool", "Sistema"}
    assert v["ExifTool"] == "13.66" and "libpng" in v["Decodificador de verificação"]
    assert all(isinstance(x, str) and x for x in v.values())


def test_modo_inferido_das_opcoes():
    assert _modo(OpcoesRevelacao()) == "fidelidade_maxima"
    assert _modo(OpcoesRevelacao(espaco=EspacoCor.SRGB)) == "compatibilidade"
    assert _modo(OpcoesRevelacao(balanco=Balanco.LUZ_DO_DIA)) == "personalizado"


def test_valores_convertidos_para_json():
    assert _valor((Balanco.CAMERA, EspacoCor.SRGB, [1, (2, 3)], {"a": None})) == [
        "camera", "SRGB", [1, [2, 3]], {"a": None}]


def test_relatorio_de_falha(tmp_path):
    cr2 = tmp_path / "foto.CR2"
    cr2.write_bytes(b"conteudo qualquer")
    erro = FalhaDecodificacao("Não foi possível decodificar.", "LibRawDataError: dados corrompidos")
    rel = relatorio_de_falha(str(cr2), erro, OpcoesRevelacao(espaco=EspacoCor.SRGB), OpcoesGravacao(compressao=1))
    assert rel["versao_formato"] == VERSAO_FORMATO and rel["resultado"] == "falha"
    assert rel["original"] == {"caminho": str(cr2), "tamanho_bytes": 17,
                               "sha256": hashlib.sha256(b"conteudo qualquer").hexdigest()}
    assert rel["erro"] == {"codigo": "falha_decodificacao", "mensagem": "Não foi possível decodificar.",
                           "detalhe": "LibRawDataError: dados corrompidos"}
    assert rel["opcoes"]["revelacao"]["modo"] == "compatibilidade" and rel["opcoes"]["gravacao"]["compressao"] == 1
    json.dumps(rel, allow_nan=False)  # serializável sem valores especiais
    texto = texto_relatorio(rel)
    assert "FALHOU" in texto and "Não foi possível decodificar." in texto and "Nenhum PNG foi publicado" in texto
    assert "AMBIENTE" in texto and "LibRaw" in texto


def test_falha_com_arquivo_ausente_nao_quebra_o_relatorio(tmp_path):
    rel = relatorio_de_falha(str(tmp_path / "sumiu.CR2"), FalhaDecodificacao())
    assert rel["original"] == {"caminho": str(tmp_path / "sumiu.CR2")}
    assert "Tamanho" not in texto_relatorio(rel)


@pytest.mark.parametrize("erro,resultado,texto", [
    (DestinoExistente(), "pulado", "PULADA"), (ConversaoCancelada(), "cancelado", "CANCELADA")])
def test_pulado_e_cancelado(tmp_path, erro, resultado, texto):
    rel = relatorio_de_falha(str(tmp_path / "x.CR2"), erro)
    assert rel["resultado"] == resultado and texto in texto_relatorio(rel)


def test_salvar_relatorio_no_historico_local_sem_sobrescrever(tmp_path, monkeypatch):
    monkeypatch.setenv("AERORAW_DADOS", str(tmp_path / "dados"))
    rel = relatorio_de_falha(str(tmp_path / "Pôr do sol 日本.CR2"), FalhaDecodificacao(),
                             data_hora="2026-12-07T10:20:30-03:00")
    primeiro = salvar_relatorio(rel)
    segundo = salvar_relatorio(replace_dict(rel, erro={"codigo": "x", "mensagem": "outro", "detalhe": ""}))
    assert primeiro.parent == pasta_relatorios() == tmp_path / "dados" / "relatorios"
    assert primeiro.name == "20261207-102030_Pôr do sol 日本.json"
    assert segundo.name == "20261207-102030_Pôr do sol 日本 (1).json"   # nunca sobrescreve
    assert json.loads(primeiro.read_text(encoding="utf-8")) == rel
    assert json.loads(segundo.read_text(encoding="utf-8"))["erro"]["mensagem"] == "outro"
    assert sorted(p.name for p in primeiro.parent.iterdir()) == sorted([primeiro.name, segundo.name])  # sem .partial


def test_salvar_relatorio_em_pasta_escolhida(tmp_path):
    rel = relatorio_de_falha(str(tmp_path / "a.CR2"), FalhaDecodificacao())
    assert salvar_relatorio(rel, tmp_path / "outra").parent == tmp_path / "outra"


def test_relatorio_com_valor_invalido_nao_e_gravado(tmp_path):
    rel = relatorio_de_falha(str(tmp_path / "a.CR2"), FalhaDecodificacao())
    rel["desempenho"] = {"x": float("nan")}
    with pytest.raises(ValueError):
        salvar_relatorio(rel, tmp_path / "r")
    assert not any((tmp_path / "r").iterdir())


@pytest.mark.parametrize("niveis,aprovado", [((51204, 51201, 51060), True), ((257, 300, 257), True),
                                             ((256, 4000, 4000), None), ((2, 2, 2), None)])
def test_item_de_profundidade_efetiva(niveis, aprovado):
    """> 256 níveis em CADA canal prova a ausência de etapa de 8 bits; menos que isso não é conclusivo
    (imagem com poucos tons) e nunca aparece como aprovado."""
    from types import SimpleNamespace

    from aeroraw.jobs.tasks import _item_profundidade

    item = _item_profundidade(SimpleNamespace(estatisticas=SimpleNamespace(niveis_distintos_por_canal=niveis)))
    assert item.aprovado is aprovado and str(niveis[0]) in item.evidencia


def replace_dict(d, **novos):
    return {**d, **novos}


def test_opcoes_imutaveis_no_relatorio():
    """As opções do relatório refletem exatamente o que foi pedido (dataclasses congeladas)."""
    o = replace(OpcoesRevelacao(), algoritmo="AAHD")
    rel = relatorio_de_falha("x.CR2", FalhaDecodificacao(), o)
    assert rel["opcoes"]["revelacao"]["algoritmo"] == "AAHD" and rel["opcoes"]["revelacao"]["modo"] == "personalizado"
