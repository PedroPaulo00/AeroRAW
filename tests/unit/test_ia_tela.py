"""Etapa 15 — a IA local na tela (D-47). Sem rede e sem abrir fotos: o canal é um dublê."""
import os
import subprocess
import sys

import pytest
from conftest import esperar
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from servidor_ia_falso import resposta_valida

from aeroraw.config import settings
from aeroraw.core.errors import IAIndisponivel, IARespostaInvalida
from aeroraw.ia import resultado
from aeroraw.ia.resultado import ModeloIA
from aeroraw.jobs.avaliacao import FotoAvaliada
from aeroraw.ui import dialogo_ia
from aeroraw.ui import ia_na_tela as tela
from aeroraw.ui.janela import JanelaPrincipal


def _avaliacao(nota=8, **extras):
    return resultado.de_dados(resposta_valida((nota,) * 6), modelo="visao:7b", data="2026-12-12T10:30:00", **extras)


MODELOS = {"servidor": "ollama", "modelos": [ModeloIA("visao:7b", True), ModeloIA("x:cloud", None, "nuvem")]}


class _Canal:
    """Guarda os pedidos; o teste responde quando quiser."""

    def __init__(self):
        self.pedidos, self.parado = [], False

    def enviar(self, funcao, *args, tempo_limite, ao_terminar, **_):
        assert not self.parado and tempo_limite > 0
        self.pedidos.append((funcao.__name__, args, ao_terminar))

    def parar(self, *_):
        self.parado = True

    cancelar = parar

    def responder(self, resposta=None, erro=None, funcao=None):
        nome, _, ao_terminar = self.pedidos.pop(0)
        assert funcao is None or nome == funcao, nome
        ao_terminar(resposta, erro)


@pytest.fixture
def canais(monkeypatch):
    criados = []

    def novo(self):
        criados.append(_Canal())
        return criados[-1]

    monkeypatch.setattr(dialogo_ia.DialogoIA, "_novo_canal", novo)
    return criados


@pytest.fixture
def abrir(app, canais):
    abertos = []

    def _abrir(quantas=2, ligada=True, salvas=None, modelos=MODELOS, aceitar=True):
        perguntas = []

        def perguntar(*dados):
            perguntas.append(dados)
            return d.aceitar

        d = dialogo_ia.DialogoIA([f"C:/fotos/IMG_{i}.CR2" for i in range(quantas)],
                                 settings.Configuracoes(ia_ativada=ligada), perguntar)
        d.aceitar, d.perguntas = aceitar, perguntas
        abertos.append(d)
        d.show()
        canais[-1].responder(salvas or [None] * quantas, funcao="avaliacoes_salvas")
        if ligada and modelos is not None:
            canais[-1].responder(modelos, funcao="listar_modelos")
        return d

    yield _abrir
    for d in abertos:
        d.parar()
        d.deleteLater()


def _nomes(d):
    return [d.tabela.item(n, 0).text() for n in range(d.tabela.rowCount())]


def test_desligada_por_padrao_so_le_o_que_ja_estava_guardado(abrir, canais):
    assert settings.Configuracoes().ia_ativada is False
    d = abrir(ligada=False, salvas=[_avaliacao(7), None])
    assert not canais[-1].pedidos  # nada de procurar servidor
    assert not d.opcoes.isVisible() and d.instrucoes.text() == tela.APRESENTACAO
    assert not d.botao_avaliar.isEnabled() and not d.botao_comparar.isEnabled()
    assert d.tabela.item(0, 1).text() == "7,0" and "Nota geral 7,0" in d.titulo_foto.text()


def test_ligar_procura_o_servidor_e_so_oferece_modelo_utilizavel(abrir, canais):
    d = abrir(ligada=False)
    d.ligada.setChecked(True)
    assert d.config.ia_ativada
    nome, (opcoes,), _ = canais[-1].pedidos[0]
    assert nome == "listar_modelos" and opcoes.ativada
    canais[-1].responder(MODELOS)
    assert [d.modelo.itemText(i) for i in range(d.modelo.count())] == ["visao:7b"]
    assert d.botao_avaliar.isEnabled() and d.botao_avaliar.text() == "Avaliar 2 fotos"
    assert "de 4 a 6 min" in d.estado.text()


@pytest.mark.parametrize("resposta, erro, trecho", [
    (None, IAIndisponivel(), "ollama.com"),
    ({"servidor": "ollama", "modelos": [ModeloIA("x:cloud", None, "nuvem")]}, None, "não há um modelo"),
])
def test_sem_servidor_ou_sem_modelo_explica_o_que_instalar(abrir, canais, resposta, erro, trecho):
    d = abrir(modelos=None)
    canais[-1].responder(resposta, erro, funcao="listar_modelos")
    assert d.instrucoes.isVisible() and trecho in d.instrucoes.text() and "qwen3.5:4b" in d.instrucoes.text()
    assert not d.botao_avaliar.isEnabled()


def test_avalia_uma_de_cada_vez_e_mostra_tudo_como_texto_puro(abrir, canais):
    d = abrir()
    d.botao_avaliar.click()
    assert not d.perguntas and len(canais[-1].pedidos) == 1
    assert d.botao_cancelar.isVisible() and not d.ligada.isEnabled() and "Foto 1 de 2" in d.estado.text()
    canais[-1].responder(FotoAvaliada(_avaliacao(9)), funcao="avaliar_e_guardar")
    assert d.tabela.item(0, 1).text() == "9,0" and len(canais[-1].pedidos) == 1
    canais[-1].responder(FotoAvaliada(_avaliacao(6)), funcao="avaliar_e_guardar")
    assert "2 de 2 fotos avaliadas" in d.estado.text() and not d.botao_cancelar.isVisible()
    assert not d.botao_avaliar.isEnabled() and d.botao_repetir.isEnabled() and d.botao_comparar.isEnabled()
    nome, nota, obs = d.celulas[0]
    assert (nome.text(), nota.text()) == ("Composição e enquadramento (25%)", "9,0") and obs.text()
    for peca in (d.resumo, d.intencao, obs, *d.partes.values(), d.instrucoes, d.titulo_foto):
        assert peca.textFormat() == Qt.TextFormat.PlainText
    assert d.partes["confianca"].text().startswith("Média.") and "visao:7b" in d.origem.text()


@pytest.mark.parametrize("aceitar", [False, True])
def test_muitas_fotos_pedem_confirmacao_com_a_previsao(abrir, canais, aceitar):
    d = abrir(quantas=5, aceitar=aceitar)
    d.botao_avaliar.click()
    assert len(d.perguntas) == 1 and "de 10 a 15 min" in d.perguntas[0][1]
    assert bool(canais[-1].pedidos) == aceitar


def test_erro_de_uma_foto_segue_e_erro_do_servidor_para(abrir, canais):
    d = abrir(quantas=3)
    d.botao_avaliar.click()
    canais[-1].responder(erro=IARespostaInvalida(), funcao="avaliar_e_guardar")
    assert d.tabela.item(0, 1).text() == "falhou" and len(canais[-1].pedidos) == 1
    canais[-1].responder(erro=IAIndisponivel(), funcao="avaliar_e_guardar")
    assert not canais[-1].pedidos and not d.botao_cancelar.isVisible()
    assert d.estado.text() == IAIndisponivel().mensagem


def test_avaliacao_que_o_disco_recusou_aparece_e_avisa(abrir, canais, caplog):
    """D-48: só a janela escreve no registro; o motivo volta com a avaliação e o usuário é avisado."""
    d = abrir(quantas=1)
    d.botao_avaliar.click()
    with caplog.at_level("WARNING", logger="aeroraw"):
        canais[-1].responder(FotoAvaliada(_avaliacao(7), "OSError: [Errno 28] disco cheio"), funcao="avaliar_e_guardar")
    assert d.avaliacoes[0] is not None and d.tabela.item(0, 1).text() == "7,0"
    assert "1 de 1 foto avaliada" in d.estado.text() and "não pôde ser guardada" in d.estado.text()
    assert any("IMG_0.CR2 não guardada" in r.getMessage() and "Errno 28" in r.getMessage() for r in caplog.records)


def test_cancelar_descarta_o_canal_e_o_que_chegar_depois(abrir, canais):
    d = abrir()
    d.botao_avaliar.click()
    antigo = canais[-1]
    _, _, ao_terminar = antigo.pedidos[0]
    d.botao_cancelar.click()
    assert antigo.parado and canais[-1] is not antigo and "Cancelado" in d.estado.text()
    ao_terminar(FotoAvaliada(_avaliacao()), None)
    assert d.avaliacoes == [None, None] and not canais[-1].pedidos and d.botao_avaliar.isEnabled()


def test_fechar_durante_a_avaliacao_pergunta_antes(abrir, canais):
    d = abrir(aceitar=False)
    d.botao_avaliar.click()
    QTest.keyClick(d, Qt.Key.Key_Escape)
    assert d.isVisible() and d.perguntas and not canais[-1].parado
    d.aceitar = True
    d.botao_fechar.click()
    assert not d.isVisible() and canais[-1].parado


def test_avaliar_de_novo_so_as_marcadas(abrir, canais):
    d = abrir(quantas=3, salvas=[_avaliacao(8), _avaliacao(5), None])
    assert d.botao_avaliar.text() == "Avaliar 1 foto"
    d.tabela.selectRow(1)
    d.botao_repetir.click()
    _, (caminho, _opcoes), _ = canais[-1].pedidos[0]
    assert caminho.endswith("IMG_1.CR2") and d._total == 1


def test_ordena_e_filtra_pela_nota(abrir):
    d = abrir(quantas=4, salvas=[_avaliacao(5), None, _avaliacao(9), _avaliacao(7)])
    d.ordem.setCurrentIndex(1)
    assert _nomes(d) == ["IMG_2.CR2", "IMG_3.CR2", "IMG_0.CR2", "IMG_1.CR2"]
    d.minimo.setCurrentIndex(d.minimo.findData(7))
    assert _nomes(d) == ["IMG_2.CR2", "IMG_3.CR2"]
    d.tabela.selectRow(1)
    assert d.titulo_foto.text().startswith("IMG_3.CR2")
    d.minimo.setCurrentIndex(d.minimo.findData(8))
    d.ordem.setCurrentIndex(0)
    assert _nomes(d) == ["IMG_2.CR2"]
    assert tela.linhas_visiveis([None, 4.0], "nota", 5) == []


def test_endereco_de_fora_e_recusado_sem_conexao(abrir, canais):
    d = abrir()
    d.servidor.setText("http://exemplo.com:11434")
    d.servidor.editingFinished.emit()
    assert d.servidor.text() == d.config.ia_endereco == "http://127.0.0.1:11434" and not canais[-1].pedidos
    d.servidor.setText("http://localhost:1234")
    d.servidor.editingFinished.emit()
    assert d.config.ia_endereco == "http://localhost:1234" and canais[-1].pedidos[0][0] == "listar_modelos"


def test_comparar_mostra_o_texto_do_modelo_sem_interpretar(abrir, canais):
    d = abrir(salvas=[_avaliacao(8), _avaliacao(5)])
    d.botao_comparar.click()
    canais[-1].responder("A <b>primeira</b> é melhor.", funcao="comparar_avaliacoes")
    assert d.comparacao.texto.text() == "A <b>primeira</b> é melhor."
    assert d.comparacao.texto.textFormat() == Qt.TextFormat.PlainText
    assert d.comparacao.legenda.text() == "1. IMG_0.CR2: 8,0\n2. IMG_1.CR2: 5,0"  # os números do texto
    d.comparacao.accept()


def test_botao_da_janela_leva_so_as_selecionadas_validas(app, canais, monkeypatch):
    j = JanelaPrincipal(settings.Configuracoes())
    monkeypatch.setattr(j.leve, "enviar", lambda *a, **k: None)
    j.show()
    try:
        assert not j.botao_avaliar.isEnabled()
        j.adicionar([f"C:/fotos/IMG_{i}.CR2" for i in range(3)])
        QTest.qWait(10)
        assert j.botao_avaliar.isEnabled()
        j.lista.selectAll()
        j.fotos[next(iter(j.fotos))].erro_leitura = IAIndisponivel()
        j.botao_avaliar.click()
        d = j.dialogo
        assert isinstance(d, dialogo_ia.DialogoIA) and [c[-9:] for c in d.caminhos] == ["IMG_1.CR2", "IMG_2.CR2"]
        assert [p[0] for p in canais[-1].pedidos] == ["avaliacoes_salvas"]  # vem desligada
        j.avaliar_com_ia()
        assert j.dialogo is d  # uma janela só
        d.reject()
        esperar(lambda: j.dialogo is None, 5)
        assert canais[-1].parado
    finally:
        j.encerrar()
        j.deleteLater()


def test_a_janela_nao_carrega_a_rede_nem_o_opencv():
    codigo = ("import sys, pickle; import aeroraw.ui.janela; from aeroraw.ia.resultado import ModeloIA; "
              "pickle.loads(pickle.dumps(ModeloIA('a', True))); "
              "print([m for m in ('cv2', 'http.client', 'aeroraw.ia.cliente') if m in sys.modules])")
    saida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, timeout=120, check=True,
                           env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    assert saida.stdout.strip() == "[]"


def test_textos_de_tempo_e_de_procedencia():
    assert tela.previsao(1, []) == "1 foto: de 2 a 3 min num computador sem placa de vídeo dedicada."
    assert tela.previsao(3, [100.0, 140.0]) == "3 fotos: cerca de 6 min, pelo ritmo medido agora."
    assert tela.duracao(59.4) == "59 s" and tela.duracao(125) == "2 min 05 s"
    assert tela.procedencia(_avaliacao(finalidade="portfólio")) == \
        "Modelo visao:7b · finalidade: portfólio · 12/12/2026 10:30"
