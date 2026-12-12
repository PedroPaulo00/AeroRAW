"""Triagem na tela (Etapa 13): decisões, fila de análise, filtros, aprovação e conversão das aprovadas.

Nenhuma foto é aberta: o canal de análise é trocado por um dublê que devolve medidas prontas.
"""
import time

import pytest
from conftest import esperar
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyleOptionViewItem

from aeroraw.config import settings
from aeroraw.core.errors import ArquivoCorrompido, FalhaInesperada, ModeloIndisponivel, TriagemIndisponivel
from aeroraw.triagem.resultado import METODO, Classificacao, MedidasTriagem, Nitidez, Olhos, RostoMedido
from aeroraw.ui import triagem_na_tela as tela
from aeroraw.ui.janela import LARGURA_MINIMA, JanelaPrincipal
from aeroraw.ui.partes import PAPEL_APROVADA, PAPEL_ETIQUETAS, DesenhoDaFoto


def _medidas(crete=0.45, piscar=0.1, rosto=True, laplaciano=200.0):
    rostos = (RostoMedido((0.3, 0.3, 0.2, 0.3), 120.0, 0.99, piscar, crete, crete),) if rosto else ()
    return MedidasTriagem(METODO, 1920, 1280, rostos, laplaciano)


# Uma de cada situação, na sensibilidade média
NITIDA, BORRADA, DUVIDOSA = _medidas(), _medidas(crete=0.25), _medidas(crete=0.34)
FECHADOS, OLHOS_DUVIDOSOS, SEM_ROSTO = _medidas(piscar=0.5), _medidas(piscar=0.25), _medidas(rosto=False)
TODOS_OS_CASOS = [NITIDA, BORRADA, DUVIDOSA, FECHADOS, OLHOS_DUVIDOSOS, SEM_ROSTO]


class _CanalFalso:
    def __init__(self):
        self.pedidos = []  # (caminhos, ao_terminar)

    def enviar(self, funcao, caminhos, *, tempo_limite, ao_terminar, **_):
        assert funcao.__name__ == "analisar_fotos" and tempo_limite > 0
        self.pedidos.append((list(caminhos), ao_terminar))

    def parar(self, *_):
        pass

    def responder(self, por_nome: dict):
        """Responde o pedido mais antigo. ``por_nome``: nome do arquivo -> medidas ou erro."""
        caminhos, ao_terminar = self.pedidos.pop(0)
        resposta = []
        for c in caminhos:
            valor = por_nome.get(c.replace("\\", "/").rsplit("/", 1)[-1], NITIDA)
            resposta.append((valor, None) if isinstance(valor, MedidasTriagem) else (None, valor.para_dict()))
        ao_terminar(resposta, None)


@pytest.fixture
def janela(app, monkeypatch):
    j = JanelaPrincipal(settings.Configuracoes())
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    j.abrir_pasta = lambda *_: pytest.fail("abertura inesperada")
    monkeypatch.setattr(j.leve, "enviar", lambda *a, **k: None)  # nenhuma leitura: só a tela
    j.triagem.canal = _CanalFalso()
    j.lotes = []  # o que iria para a conversão: (chaves, notas)
    monkeypatch.setattr(j, "_iniciar_lote", lambda chaves, notas=None: j.lotes.append((chaves, notas or [])))
    j.resize(1196, 824)
    j.show()
    j.activateWindow()
    esperar(j.isActiveWindow, 5)
    yield j
    j.encerrar()
    j.deleteLater()


def _fotos(j, quantas):
    j.adicionar([f"C:/fotos/IMG_{i}.CR2" for i in range(quantas)])
    QTest.qWait(10)


def _analisar(j, casos):
    """Acrescenta uma foto por caso e responde a análise inteira."""
    _fotos(j, len(casos))
    j.botao_analisar.click()
    por_nome = {f"IMG_{i}.CR2": c for i, c in enumerate(casos)}
    while j.triagem.canal.pedidos:
        j.triagem.canal.responder(por_nome)


def _nomes(j, linhas=None):
    linhas = range(j.lista.count()) if linhas is None else linhas
    return [j.lista.item(i).text().split("\n")[0].removesuffix(".CR2") for i in linhas]


def _visiveis(j):
    return _nomes(j, [i for i in range(j.lista.count()) if not j.lista.isRowHidden(i)])


def _filtrar(j, filtro):
    j.filtro.setCurrentIndex(j.filtro.findData(filtro))


def _marcas(j):
    return [j.lista.item(i).data(PAPEL_APROVADA) for i in range(j.lista.count())]


def _etiquetas(j, linha):
    return [texto for texto, _ in j.lista.item(linha).data(PAPEL_ETIQUETAS)]


# ------------------------------------------------------------------ decisões
def _classe(nitidez=Nitidez.NITIDA, olhos=Olhos.ABERTOS, fonte="rosto"):
    return Classificacao(nitidez, olhos, 70, fonte)


def test_sugestao_so_reprova_o_que_e_certo():
    assert tela.sugestao(_classe()) and tela.sugestao(_classe(Nitidez.INCERTA, Olhos.INCERTO))
    assert tela.sugestao(_classe(olhos=Olhos.NA))
    assert not tela.sugestao(_classe(Nitidez.BORRADA)) and not tela.sugestao(_classe(olhos=Olhos.FECHADOS))


def test_aprovacao_marca_do_usuario_vale_mais_que_a_sugestao():
    ruim, erro = _classe(Nitidez.BORRADA), TriagemIndisponivel()
    assert not tela.aprovada(ruim, None, None, False) and tela.aprovada(ruim, None, True, False)
    assert not tela.aprovada(_classe(), None, False, False)
    assert not tela.aprovada(None, None, None, False), "sem análise não há aprovação"
    assert tela.aprovada(None, erro, None, False), "sem como julgar: não há nada contra a foto"
    assert not tela.aprovada(_classe(), None, True, True), "arquivo inválido nunca é aprovado"


def test_filtros_incluem_os_duvidosos_para_conferir():
    assert tela.grupos(_classe(Nitidez.INCERTA, Olhos.INCERTO), True) == {"todas", "borradas", "olhos", "aprovadas"}
    assert tela.grupos(_classe(), True) == {"todas", "nitidas", "aprovadas"}
    assert tela.grupos(None, False) == {"todas"}


def test_textos_dizem_so_o_que_importa_na_lista_e_tudo_na_previa():
    assert tela.etiquetas(_classe(), None) == (("Nítida", "ok"),)
    assert tela.etiquetas(_classe(Nitidez.BORRADA, Olhos.FECHADOS), None) == (("Borrada", "erro"),
                                                                             ("olhos fechados", "erro"))
    assert tela.etiquetas(None, TriagemIndisponivel()) == (("Sem análise", "aviso"),)
    assert tela.etiquetas(_classe(Nitidez.INCERTA, Olhos.INCERTO), None) == (("Revisar foco e olhos", "aviso"),)
    assert tela.etiquetas(None, None) == ()
    texto = tela.descricao(_classe(fonte="imagem", olhos=Olhos.NA), None, False, False)
    assert "medida na imagem inteira" in texto and "nenhum rosto" in texto
    assert "Fora das aprovadas (marcada por você)" in texto
    assert tela.descricao(None, None, False, None) == ""


# ------------------------------------------------------------------ análise
def test_antes_de_analisar_so_existe_o_botao(janela):
    _fotos(janela, 2)
    assert janela.botao_analisar.isVisible() and janela.botao_analisar.isEnabled()
    assert not janela.filtro.isVisible() and not janela.painel_fotos.rodape.isVisible()
    assert _marcas(janela) == [None, None]
    QTest.keyClick(janela.lista, Qt.Key.Key_Space)  # sem triagem, o Espaço não cria caixa nenhuma
    assert _marcas(janela) == [None, None]


def test_analise_em_grupos_com_andamento_e_resultado(janela):
    _fotos(janela, 6)
    janela.botao_analisar.click()
    canal = janela.triagem.canal
    assert len(canal.pedidos) == 1 and len(canal.pedidos[0][0]) == 4, "um grupo por vez"
    assert janela.ocupado and janela.botao_cancelar.isVisible() and not janela.botao_converter.isVisible()
    assert not janela.botao_analisar.isEnabled() and janela.rotulo_geral.text() == "Análise: 0 de 6 fotos"
    canal.responder({f"IMG_{i}.CR2": c for i, c in enumerate(TODOS_OS_CASOS)})
    assert janela.rotulo_geral.text() == "Análise: 4 de 6 fotos" and janela.progresso.value() == 667
    assert janela.filtro.isVisible() and len(canal.pedidos) == 1
    canal.responder({f"IMG_{i}.CR2": c for i, c in enumerate(TODOS_OS_CASOS)})
    assert not janela.ocupado and janela.botao_converter.isVisible() and not janela.botao_cancelar.isVisible()
    assert janela.mensagem.text() == ("Análise de 6 fotos: 4 aprovadas, 1 borrada, 1 de olhos fechados, "
                                      "2 para revisar.")
    assert not janela.botao_analisar.isEnabled()
    assert _marcas(janela) == [True, False, True, False, True, True]
    assert _etiquetas(janela, 1) == ["Borrada"] and _etiquetas(janela, 3) == ["Nítida", "olhos fechados"]
    assert _etiquetas(janela, 2) == ["Revisar foco"] and _etiquetas(janela, 4) == ["Nítida", "revisar olhos"]
    assert janela.campos["Triagem"].isVisible() and "100 de 100" in janela.campos["Triagem"].text()
    assert "Olhos: abertos" in janela.lista.item(0).toolTip()
    assert [janela.filtro.itemText(i) for i in range(5)] == [
        "Todas (6)", "Nítidas (4)", "Borradas (2)", "Olhos fechados (2)", "Aprovadas (4)"]
    assert janela.botao_aprovadas.text() == "Converter 4 aprovadas"


def test_cancelar_a_analise_descarta_o_que_chega_depois(janela):
    _fotos(janela, 9)
    janela.botao_analisar.click()
    canal = janela.triagem.canal
    canal.responder({})
    atrasado = canal.pedidos[0]
    janela.botao_cancelar.click()
    assert not janela.ocupado and "4 de 9 fotos analisadas" in janela.mensagem.text()
    canal.responder({})
    assert not canal.pedidos and janela.filtro.itemText(4) == "Aprovadas (4)", "o grupo cancelado não conta"
    assert atrasado and janela.botao_analisar.isEnabled()
    janela.botao_analisar.click()
    assert len(canal.pedidos[0][0]) == 4 and janela.triagem.total == 5, "retoma só o que falta"


def test_grupo_que_falha_e_refeito_foto_a_foto(janela):
    _fotos(janela, 3)
    janela.botao_analisar.click()
    canal = janela.triagem.canal
    _, ao_terminar = canal.pedidos.pop()
    ao_terminar(None, FalhaInesperada(detalhe="o processo caiu"))
    assert len(canal.pedidos) == 1 and len(canal.pedidos[0][0]) == 1
    canal.responder({})
    _, ao_terminar = canal.pedidos.pop()
    ao_terminar(None, FalhaInesperada(detalhe="o processo caiu de novo"))  # a culpada
    canal.responder({})
    assert not janela.ocupado and not canal.pedidos
    assert _etiquetas(janela, 1) == ["Sem análise"] and _marcas(janela) == [True, True, True]
    assert "1 sem análise" in janela.mensagem.text()
    assert "Não foi possível analisar" in janela.lista.item(1).toolTip()


def test_sem_os_modelos_a_analise_para_e_explica(janela):
    _fotos(janela, 9)
    janela.botao_analisar.click()
    _, ao_terminar = janela.triagem.canal.pedidos.pop()
    ao_terminar(None, ModeloIndisponivel())
    assert not janela.triagem.canal.pedidos and not janela.ocupado
    assert "A análise não pôde ser feita" in janela.mensagem.text()
    assert not janela.filtro.isVisible() and _marcas(janela) == [None] * 9


def test_foto_sem_previa_nao_e_refeita_e_a_corrompida_e(janela):
    _analisar(janela, [TriagemIndisponivel(), ArquivoCorrompido(), NITIDA])
    assert janela.botao_analisar.isEnabled() is False  # todas já têm resultado ou motivo
    janela.analisar()
    pedidos = janela.triagem.canal.pedidos
    assert len(pedidos) == 1 and [c[-9:] for c in pedidos[0][0]] == ["IMG_1.CR2"]


def test_foto_removida_durante_a_analise(janela):
    _fotos(janela, 3)
    janela.botao_analisar.click()
    janela.lista.setCurrentRow(1)
    janela.remover_selecionada()
    janela.triagem.canal.responder({"IMG_2.CR2": BORRADA})
    assert _nomes(janela) == ["IMG_0", "IMG_2"] and _marcas(janela) == [True, False]
    assert not janela.ocupado


# ------------------------------------------------------------------ filtros e seleção
def test_filtros_escondem_e_desfazem_a_selecao_do_que_sumiu(janela):
    _analisar(janela, TODOS_OS_CASOS)
    janela.lista.selectAll()
    _filtrar(janela, "borradas")
    assert _visiveis(janela) == ["IMG_1", "IMG_2"]
    assert janela._marcadas() == [janela.lista.item(i).data(Qt.ItemDataRole.UserRole) for i in (1, 2)]
    assert janela.botao_converter.text() == "Converter 2 selecionadas"
    assert janela.lista.currentRow() in (1, 2) and janela.painel_previa.campos["Arquivo"].text() != "IMG_0.CR2"
    _filtrar(janela, "olhos")
    assert _visiveis(janela) == ["IMG_3", "IMG_4"]
    _filtrar(janela, "nitidas")
    assert _visiveis(janela) == ["IMG_0", "IMG_3", "IMG_4", "IMG_5"]
    _filtrar(janela, "aprovadas")
    assert _visiveis(janela) == ["IMG_0", "IMG_2", "IMG_4", "IMG_5"]
    _filtrar(janela, "todas")
    assert len(_visiveis(janela)) == 6


def test_ctrl_a_e_remover_nunca_alcancam_o_que_esta_escondido(janela):
    _analisar(janela, TODOS_OS_CASOS)
    _filtrar(janela, "borradas")
    janela.lista.setFocus()
    QTest.keyClick(janela.lista, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert len(janela._marcadas()) == 2
    janela.remover_selecionada()
    assert _nomes(janela) == ["IMG_0", "IMG_3", "IMG_4", "IMG_5"]
    assert janela.filtro.itemText(2) == "Borradas (0)" and _visiveis(janela) == []
    assert janela.visor.text() == "Nenhuma foto neste filtro"
    assert not janela.botao_converter.isEnabled()
    _filtrar(janela, "todas")
    janela.lista.selectAll()
    janela.remover_selecionada()
    assert janela.centro.currentWidget() is janela.vazia and not janela._com_triagem
    assert all(not conjunto for conjunto in janela._grupos.values())


def test_fotos_novas_voltam_para_o_filtro_todas(janela):
    _analisar(janela, [BORRADA])
    _filtrar(janela, "borradas")
    janela.adicionar(["C:/fotos/nova.CR2"])
    assert janela.filtro.currentData() == "todas" and len(_visiveis(janela)) == 2
    assert janela.filtro.itemText(0) == "Todas (2)" and janela.botao_analisar.isEnabled()


def test_arquivo_invalido_perde_a_aprovacao(janela):
    _analisar(janela, [NITIDA, NITIDA])
    chave = janela.lista.item(0).data(Qt.ItemDataRole.UserRole)
    janela._leu(chave, None, ArquivoCorrompido())
    assert _marcas(janela) == [None, True] and janela.botao_aprovadas.text() == "Converter 1 aprovada"


# ------------------------------------------------------------------ aprovação
def test_espaco_alterna_e_a_marca_resiste_a_sensibilidade(janela):
    _analisar(janela, [NITIDA, BORRADA, FECHADOS])
    janela.lista.setFocus()
    janela.lista.setCurrentRow(1)
    QTest.keyClick(janela.lista, Qt.Key.Key_Space)
    assert _marcas(janela) == [True, True, False] and "marcada por você" in janela.campos["Triagem"].text()
    assert janela.lista.item(1).isSelected(), "o Espaço não mexe na seleção"
    QTest.keyClick(janela.lista, Qt.Key.Key_Space)
    assert _marcas(janela) == [True, False, False]
    janela.lista.selectAll()
    QTest.keyClick(janela.lista, Qt.Key.Key_Space)  # alguma fora: aprova todas
    assert _marcas(janela) == [True, True, True]
    janela.sensibilidade.setCurrentIndex(janela.sensibilidade.findData("alta"))
    assert _marcas(janela) == [True, True, True]
    janela._aprovar([0, 1, 2], sugerida=True)
    assert _marcas(janela) == [True, False, False]


def test_clique_na_caixa_aprova(janela):
    _analisar(janela, [BORRADA, NITIDA])
    janela.lista.setCurrentRow(1)
    retangulo = janela.lista.visualItemRect(janela.lista.item(0))
    ponto = DesenhoDaFoto.area_da_caixa(retangulo).center()
    QTest.mouseClick(janela.lista.viewport(), Qt.MouseButton.LeftButton, pos=ponto)
    assert _marcas(janela) == [True, True]
    QTest.mouseClick(janela.lista.viewport(), Qt.MouseButton.LeftButton, pos=ponto)
    assert _marcas(janela) == [False, True]
    QTest.mouseClick(janela.lista.viewport(), Qt.MouseButton.LeftButton,
                     pos=QPoint(retangulo.center().x(), retangulo.center().y()))  # fora da caixa: só seleciona
    assert _marcas(janela) == [False, True]


def test_menu_da_lista_tem_as_tres_acoes(janela, app):
    _analisar(janela, [BORRADA])
    janela._menu_da_lista(QPoint(5, 5))
    menu = app.activePopupWidget()
    assert [a.text() for a in menu.actions()] == ["Aprovar", "Tirar das aprovadas", "Usar a sugestão do programa"]
    menu.actions()[0].trigger()
    menu.close()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    assert _marcas(janela) == [True]


def test_sensibilidade_reclassifica_sem_analisar_de_novo_e_e_lembrada(janela, tmp_path):
    _analisar(janela, [DUVIDOSA, OLHOS_DUVIDOSOS])
    assert _etiquetas(janela, 0) == ["Revisar foco"] and _marcas(janela) == [True, True]
    janela.sensibilidade.setCurrentIndex(janela.sensibilidade.findData("alta"))
    assert _etiquetas(janela, 0) == ["Borrada"] and _etiquetas(janela, 1) == ["Nítida", "olhos fechados"]
    assert _marcas(janela) == [False, False] and not janela.triagem.canal.pedidos
    assert not janela.botao_aprovadas.isEnabled()
    janela.sensibilidade.setCurrentIndex(janela.sensibilidade.findData("baixa"))
    assert _etiquetas(janela, 0) == ["Nítida"] and _etiquetas(janela, 1) == ["Nítida"]
    settings.salvar(janela.config, tmp_path / "config.json")
    assert settings.carregar(tmp_path / "config.json").sensibilidade == "baixa"
    (tmp_path / "config.json").write_text('{"sensibilidade": "maxima"}', encoding="utf-8")
    assert settings.carregar(tmp_path / "config.json").sensibilidade == "media"


# ------------------------------------------------------------------ converter só as aprovadas
def test_converter_aprovadas_envia_so_elas_e_diz_o_que_ficou_de_fora(janela):
    _analisar(janela, TODOS_OS_CASOS)
    janela.adicionar(["C:/fotos/nova.CR2"])
    _filtrar(janela, "borradas")  # o filtro não muda o que é convertido
    janela.botao_aprovadas.click()
    (chaves, notas), = janela.lotes
    assert [janela.fotos[c].caminho[-9:-4] for c in chaves] == ["IMG_0", "IMG_2", "IMG_4", "IMG_5"]
    assert notas == ["2 não aprovadas ficaram de fora.", "1 foto sem análise ficou de fora."]


def test_converter_todas_continua_convertendo_a_lista_inteira(janela):
    _analisar(janela, TODOS_OS_CASOS)
    _filtrar(janela, "nitidas")
    janela.botao_todas.click()
    assert len(janela.lotes[0][0]) == 6


def test_conversao_e_analise_nao_rodam_juntas(janela):
    _fotos(janela, 2)
    janela.botao_analisar.click()
    janela.converter_todas()
    janela.converter_aprovadas()
    janela.converter()
    assert janela.triagem.ativa and not janela.botao_todas.isVisible()
    assert janela.lotes in ([], [([janela.lista.item(0).data(Qt.ItemDataRole.UserRole)], [])])


def test_fechar_durante_a_analise_nao_pergunta(janela):
    _fotos(janela, 2)
    janela.botao_analisar.click()
    janela.close()  # nada é gravado pela análise: fecha sem perguntar (a pergunta reprovaria o teste)
    assert not janela.triagem.ativa


# ------------------------------------------------------------------ tela e desempenho
def test_item_com_triagem_e_desenhado_nos_tres_temas(janela):
    _analisar(janela, [FECHADOS, BORRADA])
    for tema in settings.TEMAS:
        janela._aplicar_tema(tema)
        assert not janela.grab().isNull()
    opcao = QStyleOptionViewItem()
    assert janela.lista.itemDelegate().sizeHint(opcao, janela.lista.model().index(0, 0)).height() == 66


def test_na_janela_minima_os_controles_cabem(janela):
    _analisar(janela, TODOS_OS_CASOS)
    janela.resize(LARGURA_MINIMA, 560)
    QTest.qWait(30)
    assert janela.width() == LARGURA_MINIMA
    painel = janela.painel_fotos
    for controle in (janela.botao_analisar, janela.filtro, janela.sensibilidade, janela.botao_aprovadas):
        assert controle.isVisible()
        dentro = controle.mapTo(painel, controle.rect().bottomRight())
        assert dentro.x() <= painel.width() and dentro.y() <= painel.height(), controle
        assert controle.width() >= controle.minimumSizeHint().width()
    assert janela.lista.viewport().height() >= 132, "pelo menos duas fotos à vista"


def test_cinco_mil_fotos_sem_travar(janela):
    _fotos(janela, 5000)
    janela.botao_analisar.click()
    casos = {f"IMG_{i}.CR2": TODOS_OS_CASOS[i % 6] for i in range(5000)}
    janela.triagem.canal.responder(casos)
    inicio = time.perf_counter()
    janela.triagem.canal.responder(casos)  # um grupo de resultados com a lista cheia
    um_grupo = time.perf_counter() - inicio
    janela.cancelar()
    janela._recebeu_triagem([(janela.lista.item(i).data(Qt.ItemDataRole.UserRole), TODOS_OS_CASOS[i % 6], None)
                             for i in range(5000)])
    tempos = {}
    janela.lista.selectAll()
    for nome, acao in (("filtrar", lambda: _filtrar(janela, "borradas")),
                       ("todas", lambda: _filtrar(janela, "todas")),
                       ("sensibilidade", lambda: janela.sensibilidade.setCurrentIndex(2)),
                       ("aprovar", lambda: (janela.lista.selectAll(), janela._aprovar(janela._linhas_marcadas()))),
                       ("remover", lambda: (janela.lista.selectAll(), janela.remover_selecionada()))):
        inicio = time.perf_counter()
        acao()
        QTest.qWait(1)
        tempos[nome] = time.perf_counter() - inicio
    print(f"\n5000 fotos: um grupo {um_grupo:.3f} s; " + ", ".join(f"{n} {t:.3f} s" for n, t in tempos.items()))
    assert um_grupo < 0.5 and max(tempos.values()) < 5.0, tempos
    assert janela.lista.count() == 0
