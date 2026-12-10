"""Etapa 7 na janela, sem CR2 reais: pastas, seleção múltipla, destino e histórico."""
import pytest
from conftest import esperar
from PySide6.QtCore import QItemSelectionModel

from aeroraw.config import settings
from aeroraw.jobs import historico
from aeroraw.ui import sistema
from aeroraw.ui.dialogos import DialogoHistorico, DialogoRelatorio
from aeroraw.ui.janela import JanelaPrincipal


@pytest.fixture
def janela(app):
    j = JanelaPrincipal(settings.Configuracoes())
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    j.abrir_pasta = lambda *_: pytest.fail("abertura inesperada")
    yield j
    j.encerrar()
    j.deleteLater()


def _lixo(pasta, *nomes):
    for n in nomes:
        (pasta / n).parent.mkdir(parents=True, exist_ok=True)
        (pasta / n).write_bytes(b"isto nao e um CR2" * 50)
    return [str(pasta / n) for n in nomes]


def _lidas(j):
    esperar(lambda: not j.leve.ocupado)


def _selecionar_todas(j):
    j.lista.selectAll()


def test_pasta_inteira_entra_com_subpastas(janela, tmp_path):
    _lixo(tmp_path, "a.CR2", "sub/b.cr2", "sub/nota.txt")
    assert janela.adicionar([str(tmp_path)]) == 0  # a varredura acontece fora da linha da interface
    assert "Procurando" in janela.mensagem.text()
    esperar(lambda: janela.lista.count() == 2)
    assert "2 fotos adicionadas das pastas." in janela.mensagem.text()
    _lidas(janela)
    janela.adicionar([str(tmp_path / "sub")])
    esperar(lambda: "já estava" in janela.mensagem.text())
    assert janela.lista.count() == 2


def test_pasta_sem_cr2(janela, tmp_path):
    janela.adicionar([str(tmp_path)])
    esperar(lambda: "Nenhum arquivo .CR2" in janela.mensagem.text())


def test_invalidas_ficam_fora_do_lote(janela, tmp_path):
    janela.adicionar(_lixo(tmp_path, "a.CR2", "b.CR2"))
    _lidas(janela)
    assert all("Arquivo inválido" in janela.lista.item(i).text() for i in range(2))
    assert not janela.botao_todas.isEnabled() and not janela.botao_converter.isEnabled()
    janela.converter_todas()
    janela.converter()
    assert janela.lote is None


def test_remover_varias_de_uma_vez(janela, tmp_path):
    janela.adicionar(_lixo(tmp_path, "a.CR2", "b.CR2", "c.CR2"))
    _lidas(janela)
    janela.lista.setCurrentRow(1, QItemSelectionModel.SelectionFlag.ClearAndSelect)
    janela.lista.item(2).setSelected(True)
    assert janela.botao_converter.text() == "Converter selecionada"  # nenhuma das duas marcadas é válida
    janela.remover_selecionada()
    assert [janela.lista.item(i).text().split("\n")[0] for i in range(janela.lista.count())] == ["a.CR2"]
    assert len(janela.fotos) == len(janela._itens) == 1
    _selecionar_todas(janela)
    janela.remover_selecionada()
    assert janela.lista.count() == 0 and not janela.botao_remover.isEnabled()


def test_conversao_que_falha_aparece_na_lista_e_no_historico(janela, tmp_path):
    janela.adicionar(_lixo(tmp_path, "a.CR2", "b.CR2"))
    # sem esperar a leitura: o lote precisa aguentar arquivos ainda não identificados
    _selecionar_todas(janela)
    janela.converter()
    assert janela.lote is not None and not janela.painel_progresso.isHidden()
    assert not janela.botao_cancelar.isHidden() and not janela.opcoes.isEnabled()
    esperar(lambda: not janela.ocupado, limite=120)
    assert janela.opcoes.isEnabled() and janela.botao_cancelar.isHidden() and janela.painel_progresso.isHidden()
    r = janela.ultimo_resumo
    assert (r.total, r.falhas, r.convertidas) == (2, 2, 0)
    assert "Lote concluído" in janela.mensagem.text() and "2 com falha" in janela.mensagem.text()
    assert all("Falhou" in janela.lista.item(i).text() for i in range(2))
    assert janela.progresso.value() == 1000
    assert [x.resultado for x in historico.listar()] == ["falha", "falha"]
    assert not list(tmp_path.glob("*.png")) and not list(tmp_path.glob("*.partial"))


def test_cancelar_pela_janela(janela, tmp_path):
    janela.adicionar(_lixo(tmp_path, *[f"{i}.CR2" for i in range(6)]))
    _selecionar_todas(janela)
    janela.converter()
    janela.cancelar()
    assert not janela.botao_cancelar.isEnabled()
    esperar(lambda: not janela.ocupado, limite=120)
    r = janela.ultimo_resumo
    assert r.nao_iniciadas >= 5 and r.total == 6
    assert "Lote cancelado" in janela.mensagem.text() and "não iniciada" in janela.mensagem.text()
    assert "Cancelada antes de começar" in janela.lista.item(5).text()
    assert not any("Na fila" in janela.lista.item(i).text() for i in range(6))


def test_abrir_a_pasta_de_destino(janela, tmp_path):
    abertas = []
    janela.abrir_pasta = lambda pasta: abertas.append(pasta) or True
    assert not janela.botao_destino.isEnabled()  # nada escolhido ainda
    janela.adicionar(_lixo(tmp_path / "origem", "a.CR2"))
    janela.abrir_destino()
    janela.opcoes.definir_pasta(str(tmp_path))
    janela.abrir_destino()
    assert abertas == [tmp_path / "origem", tmp_path] and janela.botao_destino.isEnabled()
    janela.abrir_pasta = lambda _p: False
    janela.abrir_destino()
    assert "não está disponível" in janela.mensagem.text()


def test_abrir_pasta_nunca_abre_arquivo(tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(sistema.os, "startfile", chamadas.append, raising=False)
    programa = tmp_path / "programa.exe"
    programa.write_bytes(b"MZ")
    assert not sistema.abrir_pasta(programa) and not sistema.abrir_pasta(tmp_path / "sumiu") and not chamadas
    assert sistema.abrir_pasta(tmp_path)
    assert chamadas[0].endswith("\\")  # força o Windows a tratar como pasta


def _registro(nome, resultado="falha", relatorio=None):
    return historico.registrar({"resultado": resultado, "data_hora": "2026-12-07T10:00:00",
                                "original": {"caminho": nome}, "erro": {"mensagem": "motivo"}}, relatorio)


def test_dialogo_de_historico(janela, tmp_path):
    import json

    from aeroraw.core.errors import FalhaDecodificacao
    from aeroraw.core.relatorio import relatorio_de_falha

    relatorio = tmp_path / "r.json"
    relatorio.write_text(json.dumps(relatorio_de_falha(str(tmp_path / "b.CR2"), FalhaDecodificacao())),
                         encoding="utf-8")
    _registro(str(tmp_path / "a.CR2"), relatorio=str(tmp_path / "sumiu.json"))
    _registro(str(tmp_path / "b.CR2"), relatorio=str(relatorio))

    janela.mostrar_historico()
    d = janela.dialogo
    assert isinstance(d, DialogoHistorico) and d.tabela.rowCount() == 2
    assert d.tabela.item(0, 1).text() == "b.CR2" and d.tabela.item(0, 2).text() == "Falhou"
    assert d.tabela.item(0, 0).text() == "07/12/2026 10:00:00"
    assert not d.botao_relatorio.isEnabled()

    abertas = []
    d._abrir_pasta = lambda p: abertas.append(p) or True
    d.tabela.selectRow(0)
    d.abrir_pasta_da_linha()
    assert abertas == [tmp_path]
    d.ver_relatorio()
    assert isinstance(d.relatorio_aberto, DialogoRelatorio) and "FALHOU" in d.relatorio_aberto.texto
    d.relatorio_aberto.accept()
    d.tabela.selectRow(1)
    d.ver_relatorio()
    assert "não está mais disponível" in d.aviso.text()

    d._perguntar = lambda *_: False
    d.limpar()
    assert len(historico.listar()) == 2
    d._perguntar = lambda *_: True
    d.limpar()
    assert historico.listar() == [] and d.tabela.rowCount() == 0 and not d.botao_limpar.isEnabled()
    assert relatorio.exists()  # limpar o histórico não apaga relatórios
    d.accept()


def test_historico_ilegivel_e_informado(janela):
    historico.caminho_historico().write_bytes(b"lixo" * 200)
    janela.mostrar_historico()
    assert "Não foi possível ler o histórico" in janela.dialogo.aviso.text()
    janela.dialogo.accept()


def test_paralelismo_escolhido_e_salvo(app):
    j = JanelaPrincipal(settings.Configuracoes())
    assert j.opcoes.paralelismo.currentData() == 1
    j.opcoes.paralelismo.setCurrentIndex(j.opcoes.paralelismo.count() - 1)
    escolhido = j.opcoes.paralelismo.currentData()
    assert j.close()
    assert settings.carregar().paralelismo == escolhido


def test_remover_durante_o_lote_tira_da_fila_e_mantem_a_que_esta_rodando(janela, tmp_path):
    janela.adicionar(_lixo(tmp_path, "a.CR2", "b.CR2", "c.CR2"))
    _lidas(janela)
    for foto in janela.fotos.values():
        foto.erro_leitura = None  # entram no lote e só falham na conversão
    _selecionar_todas(janela)
    janela.converter()
    esperar(lambda: janela._ativas, limite=60)
    _selecionar_todas(janela)
    janela.remover_selecionada()
    assert janela.lista.count() == 1 and "a.CR2" in janela.lista.item(0).text()
    assert "em processamento" in janela.mensagem.text()
    esperar(lambda: not janela.ocupado, limite=120)
    assert janela.ultimo_resumo.total == 1 and len(historico.listar()) == 1
