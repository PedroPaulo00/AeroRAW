"""Conversão em lote sobre CR2 reais: os pixels, o paralelismo, o cancelamento e o fechamento."""
import json
import shutil
import time
from pathlib import Path

import psutil
import pytest
from conftest import arquivo_do_corpus, esperar

from aeroraw.config import settings
from aeroraw.config.modes import Modo, OpcoesGravacao
from aeroraw.core import progresso
from aeroraw.core.errors import ConversaoCancelada
from aeroraw.core.hashing import sha256_arquivo, sha256_pixels
from aeroraw.core.validator import decodificar_libpng
from aeroraw.jobs import historico
from aeroraw.jobs.tasks import converter_arquivo
from aeroraw.ui.janela import JanelaPrincipal

pytestmark = pytest.mark.corpus

REFS = json.loads((Path(__file__).parents[1] / "regressao" / "referencias.json").read_text(encoding="utf-8"))["arquivos"]
PEQUENO = "EOS_350D__IMG_1707.CR2"
SRAW = "EOS_5D_Mark_III__5G4A9396.CR2"
MRAW = "EOS_5D_Mark_III__5G4A9395.CR2"
MEDIO = "EOS_2000D.CR2"
GRANDE = "EOS_6D_Mark_II.CR2"


def _janela(destino: Path, paralelismo: int = 1) -> JanelaPrincipal:
    j = JanelaPrincipal(settings.Configuracoes(paralelismo=paralelismo))
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    j.opcoes.definir_pasta(str(destino))
    return j


def _adicionar(j, *nomes):
    j.adicionar([str(arquivo_do_corpus(n)) for n in nomes])
    esperar(lambda: not j.leve.ocupado, limite=120)


def _acompanhar(j):
    """Espera o lote; devolve a maior pausa do laço de eventos, as barras e o pico de processos."""
    maior, ultimo = 0.0, time.monotonic()
    barras, simultaneas = [], 0

    def terminou():
        nonlocal maior, ultimo, simultaneas
        agora = time.monotonic()
        maior, ultimo = max(maior, agora - ultimo), agora
        if j.lote is not None:
            barras.append(j.progresso.value())
            simultaneas = max(simultaneas, len(j.lote.pids()))
        return not j.ocupado

    esperar(terminou, limite=900)
    return maior, barras, simultaneas


def _conferir_pixels(destino: Path, nomes):
    for nome in nomes:
        png = destino / (Path(nome).stem + ".png")
        assert sha256_pixels(decodificar_libpng(png)) == REFS[nome]["sha256_pixels"], nome


@pytest.mark.parametrize("paralelismo", [1, 2])
def test_lote_gera_os_pixels_de_referencia(app, tmp_path, paralelismo):
    nomes = [PEQUENO, SRAW, MEDIO, MRAW]
    originais = {n: sha256_arquivo(arquivo_do_corpus(n)) for n in nomes}
    j = _janela(tmp_path, paralelismo)
    try:
        _adicionar(j, *nomes)
        j.converter_todas()
        lote = j.lote
        pausa, barras, _ = _acompanhar(j)
        r = j.ultimo_resumo
        assert (r.total, r.convertidas, r.falhas, r.puladas) == (4, 4, 0, 0)
        assert lote.pico_simultaneo == paralelismo
        assert barras == sorted(barras) and len(set(barras)) > 20  # progresso real, sem andar para trás
        assert pausa < 0.5, f"a interface parou por {pausa:.2f} s"
        _conferir_pixels(tmp_path, nomes)
        assert sorted(p.suffix for p in tmp_path.iterdir()) == [".png"] * 4
        assert {n: sha256_arquivo(arquivo_do_corpus(n)) for n in nomes} == originais
        assert sorted(x.resultado for x in historico.listar()) == ["aprovado"] * 4
        assert all("Convertida" in j.lista.item(i).text() for i in range(4))

        # "converter todas" de novo, sem mudar nada, não duplica; mudando o modo, converte
        j.converter_todas()
        assert j.lote is None and "Nada a converter" in j.mensagem.text()
        (tmp_path / (Path(PEQUENO).stem + ".png")).unlink()
        j.converter_todas()
        assert j.lote is not None and j.lote.total == 1
        _acompanhar(j)
        j.opcoes.definir_modo(Modo.COMPATIBILIDADE)
        j.converter_todas()
        assert j.lote.total == 4
        j.cancelar()
        _acompanhar(j)
    finally:
        j.encerrar()


def test_pasta_com_nomes_repetidos_nao_perde_nenhuma(app, tmp_path):
    origem, destino = tmp_path / "cartão", tmp_path / "saída"
    for sub in ("dia1", "dia2"):
        (origem / sub).mkdir(parents=True)
    shutil.copy(arquivo_do_corpus(SRAW), origem / "dia1" / "IMG_0001.CR2")
    shutil.copy(arquivo_do_corpus(PEQUENO), origem / "dia2" / "IMG_0001.CR2")
    destino.mkdir()
    (destino / "IMG_0001.png").write_bytes(b"de antes")
    j = _janela(destino, paralelismo=2)
    try:
        j.opcoes.duplicados.setCurrentIndex(j.opcoes.duplicados.findData("substituir"))
        j.adicionar([str(origem)])
        esperar(lambda: j.lista.count() == 2 and not j.leve.ocupado, limite=120)
        perguntas = []
        j.perguntar = lambda _titulo, texto, _acao, itens: perguntas.append((texto, itens)) or True
        j.converter_todas()
        assert "nome de saída repetido" in j.mensagem.text()
        _acompanhar(j)
        (texto, itens), = perguntas
        assert "1 arquivo já existe" in texto and len(itens) == 1
        assert j.ultimo_resumo.convertidas == 2
        # a primeira substitui o arquivo autorizado; a segunda NÃO apaga a primeira
        assert sorted(p.name for p in destino.iterdir()) == ["IMG_0001 (1).png", "IMG_0001.png"]
        obtidos = {sha256_pixels(decodificar_libpng(p)) for p in destino.iterdir()}
        assert obtidos == {REFS[SRAW]["sha256_pixels"], REFS[PEQUENO]["sha256_pixels"]}
    finally:
        j.encerrar()


ETAPAS = ("Lendo o arquivo", "Revelando o RAW", "Preparando os metadados", "Gravando o PNG",
          "Verificando o PNG", "Conferindo os metadados", "Publicando")


@pytest.mark.parametrize("etapa", ETAPAS[:-1])
def test_cancelar_em_cada_etapa_para_antes_da_seguinte(tmp_path, etapa):
    """Sem processo separado: o pedido surge quando a etapa começa e nada é publicado."""
    vistas: list[str] = []
    with progresso.acompanhar(lambda e, _f: vistas.append(e), lambda: etapa in vistas):
        with pytest.raises(ConversaoCancelada):
            converter_arquivo(str(arquivo_do_corpus(SRAW)), None, OpcoesGravacao(pasta_destino=str(tmp_path)))
    assert list(tmp_path.iterdir()) == []
    assert list(dict.fromkeys(vistas)) == list(ETAPAS[: ETAPAS.index(etapa) + 1])


def test_pedido_depois_do_ultimo_ponto_nao_desfaz_a_conversao(tmp_path):
    vistas: list[str] = []
    with progresso.acompanhar(lambda e, _f: vistas.append(e), lambda: "Publicando" in vistas):
        r = converter_arquivo(str(arquivo_do_corpus(SRAW)), None, OpcoesGravacao(pasta_destino=str(tmp_path)))
    assert list(dict.fromkeys(vistas)) == list(ETAPAS)
    assert sha256_pixels(decodificar_libpng(r.caminho_png)) == REFS[SRAW]["sha256_pixels"]


def test_cancelar_durante_a_gravacao(app, tmp_path):
    j = _janela(tmp_path)
    try:
        _adicionar(j, SRAW, GRANDE, PEQUENO)
        j.converter_todas()
        # espera a segunda foto começar a gravar
        esperar(lambda: (tmp_path / (Path(SRAW).stem + ".png")).exists() and any(tmp_path.glob("*.partial")),
                limite=300)
        pid = j.lote.pids()[0]
        momento = time.monotonic()
        j.cancelar()
        esperar(lambda: not j.ocupado, limite=60)
        espera = time.monotonic() - momento
        assert espera < 5, f"cancelamento levou {espera:.1f} s"
        r = j.ultimo_resumo
        assert (r.convertidas, r.canceladas, r.nao_iniciadas, r.falhas) == (1, 1, 1, 0)
        assert [p.name for p in tmp_path.iterdir()] == [Path(SRAW).stem + ".png"]  # a pronta fica, sem parciais
        _conferir_pixels(tmp_path, [SRAW])
        assert not psutil.pid_exists(pid)
        assert [x.resultado for x in historico.listar()] == ["cancelado", "aprovado"]
        cancelada = next(f for f in j.fotos.values() if f.caminho.endswith(GRANDE))
        assert cancelada.saida.erro["codigo"] == "conversao_cancelada"
    finally:
        j.encerrar()


def test_cancelar_durante_a_revelacao(app, tmp_path):
    j = _janela(tmp_path)
    try:
        _adicionar(j, GRANDE)
        j.converter_todas()
        esperar(lambda: "Revelando" in j.lista.item(0).text(), limite=120)
        momento = time.monotonic()
        j.cancelar()
        esperar(lambda: not j.ocupado, limite=60)
        assert time.monotonic() - momento < 12  # espera a LibRaw ou encerra após o prazo
        assert list(tmp_path.iterdir()) == [] and j.ultimo_resumo.canceladas == 1
    finally:
        j.encerrar()


def test_fechar_com_duas_simultaneas_nao_deixa_nada(app, tmp_path):
    j = _janela(tmp_path, paralelismo=2)
    _adicionar(j, GRANDE, "EOS_80D__IMG_0096.CR2")
    j.converter_todas()
    esperar(lambda: any(tmp_path.glob("*.partial")), limite=300)
    pids = j.lote.pids()
    j.perguntar = lambda *_: True
    momento = time.monotonic()
    assert j.close()
    assert time.monotonic() - momento < 10
    assert not list(tmp_path.glob("*.partial"))
    assert not any(psutil.pid_exists(p) for p in pids)
    for png in tmp_path.glob("*.png"):  # se alguma chegou a ser publicada, está inteira
        assert decodificar_libpng(png) is not None
