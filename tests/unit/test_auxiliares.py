"""Janelas auxiliares (Etapa U4): moldura, mensagens, menu, tema, relatório, comparação, histórico e "Sobre"."""
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from conftest import esperar
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QPushButton, QWidget

from aeroraw.config import settings
from aeroraw.config.paths import pasta_dados
from aeroraw.core.errors import FalhaDecodificacao
from aeroraw.core.metricas import Comparacao
from aeroraw.core.relatorio import relatorio_de_falha
from aeroraw.jobs import historico
from aeroraw.jobs.previa import GRADE, ComparacaoVisual, ImagemTela, LadoComparacao
from aeroraw.ui import app as modulo_app
from aeroraw.ui import auxiliares, dialogos, temas
from aeroraw.ui.aero import moldura, tokens, vidro
from aeroraw.ui.aero.moldura import FECHAR, LADO, MAXIMIZAR, TOPO
from aeroraw.ui.auxiliares import JanelaAuxiliar, Mensagem, avisar, perguntar
from aeroraw.ui.dialogos import DialogoComparacao, DialogoHistorico, DialogoRelatorio, DialogoSobre
from aeroraw.ui.janela import JanelaPrincipal


@pytest.fixture
def janela(app, monkeypatch):
    j = JanelaPrincipal(settings.Configuracoes())
    j.abrir_pasta = lambda *_: pytest.fail("abertura inesperada")
    monkeypatch.setattr(j.leve, "enviar", lambda *a, **k: None)
    j.resize(1196, 824)
    j.show()
    j.activateWindow()
    esperar(j.isActiveWindow, 5)
    yield j
    if j.dialogo is not None:
        j.dialogo.close()
    j.lote = None
    j.encerrar()
    j.deleteLater()


@pytest.fixture
def tema_claro(app):
    temas.aplicar_tema(app, "aero_claro")
    yield
    temas.aplicar_tema(app, "aero_claro")


def _responder(acao) -> None:
    """Age sobre a mensagem assim que ela abrir (``exec`` segura esta linha até ela fechar)."""
    def agir():
        mensagem = QApplication.activeModalWidget()
        if not isinstance(mensagem, Mensagem):
            QTimer.singleShot(10, agir)
            return
        try:
            acao(mensagem)
        finally:
            mensagem.close()  # se a ação falhar, o teste não fica preso

    QTimer.singleShot(0, agir)


# ------------------------------------------------------------------ moldura dos diálogos
def test_dialogo_herda_o_vidro_e_so_tem_os_botoes_que_usa(janela):
    janela.definir_vidro(vidro.TRANSLUCIDO, False)
    d = JanelaAuxiliar("Teste", janela, maximizavel=True)
    assert [b.tipo for b in d.controles] == [MAXIMIZAR, FECHAR] and d.vidro_escolhido == vidro.TRANSLUCIDO
    assert d.controles[0].primeiro and not d.controles[1].primeiro
    d.resize(500, 400)
    d.show()
    QApplication.processEvents()
    margens = d.contentsMargins()
    assert (margens.left(), margens.top(), margens.right(), margens.bottom()) == (LADO, TOPO, LADO, LADO)
    maximizar = d.controles[0].geometry().center()
    assert d.zona(maximizar.x(), maximizar.y()) == moldura.HTMAXBUTTON and d.zona(1, 200) == moldura.HTLEFT
    d.close()
    fixo = JanelaAuxiliar("Teste", janela, redimensionavel=False)
    assert [b.tipo for b in fixo.controles] == [FECHAR] and fixo.controles[0].primeiro
    fixo.resize(500, 400)
    assert fixo.zona(1, 200) == moldura.HTCLIENT and fixo.zona(200, 15) == moldura.HTCAPTION
    assert fixo._mouse_no_maximizar(None) is None  # sem o botão, nada a tratar
    sem_dono = JanelaAuxiliar("Teste")
    assert sem_dono.vidro_atual == vidro.OPACO


def test_duplo_clique_no_titulo_so_maximiza_quem_pode(janela):
    mensagem = moldura.wintypes.MSG(None, 0xA3, moldura.HTCAPTION, 0, 0, moldura.wintypes.POINT(0, 0))
    assert JanelaAuxiliar("a", janela)._responder(mensagem) == 0
    assert JanelaAuxiliar("b", janela, maximizavel=True)._responder(mensagem) is None
    assert janela._responder(mensagem) is None


def test_fechar_e_esc_encerram_o_dialogo(janela):
    for agir in (lambda d: QTest.mouseClick(d.controles[-1], Qt.MouseButton.LeftButton),
                 lambda d: QTest.keyClick(d, Qt.Key.Key_Escape),
                 lambda d: QTest.keyClick(d, Qt.Key.Key_Return)):
        janela.mostrar_historico()
        d = janela.dialogo
        assert d.isVisible() and d.isModal()
        agir(d)
        assert janela.dialogo is None and not d.isVisible()
        esperar(lambda: not janela.findChildren(DialogoHistorico), 5)


# ------------------------------------------------------------------ mensagens
@pytest.mark.parametrize("resposta,esperado", [
    (lambda m: m.botao_acao.click(), True),
    (lambda m: m.botao_seguro.click(), False),
    (lambda m: QTest.keyClick(m, Qt.Key.Key_Escape), False),
    (lambda m: QTest.keyClick(m.focusWidget() or m, Qt.Key.Key_Return), False),
    (lambda m: QTest.keyClick(m.focusWidget() or m, Qt.Key.Key_Space), False),
    (lambda m: m.controles[-1].click(), False),
])
def test_so_o_botao_da_acao_confirma(janela, resposta, esperado):
    _responder(resposta)
    assert perguntar(janela, "Substituir?", "Texto", "Substituir", ("a.png",)) is esperado
    esperar(lambda: not janela.findChildren(Mensagem), 5)


def test_mensagem_mostra_tudo_sem_interpretar_html(janela):
    vistos = {}

    def olhar(m):
        vistos.update(titulo=m.titulo.text(), texto=m.subtitulo.text(), formato=m.subtitulo.textFormat(),
                      itens=m.lista.toPlainText().split("\n"), botoes=[b.text() for b in m.findChildren(QPushButton)],
                      cabe=m.height() >= m.layout().totalHeightForWidth(m.width()),
                      modal=m.isModal(), fixa=m.minimumSize() == m.maximumSize())
    _responder(olhar)
    perguntar(janela, "<b>T</b>", "<i>x</i> " * 40, "Apagar", tuple(f"<u>{i}</u>.png" for i in range(300)))
    assert vistos["titulo"] == "<b>T</b>" and vistos["formato"] == Qt.TextFormat.PlainText
    assert len(vistos["itens"]) == 300 and vistos["itens"][-1] == "<u>299</u>.png"  # nenhum arquivo escondido
    assert vistos["botoes"] == ["Apagar", "Cancelar"]
    assert vistos["cabe"] and vistos["modal"] and vistos["fixa"]
    _responder(lambda m: vistos.update(rolagem=m.lista.verticalScrollBar().maximum()))
    perguntar(janela, "T", "x", "Apagar", ("a.png", "b.png"))
    assert vistos["rolagem"] == 0  # dois nomes cabem: sem barra de rolagem
    _responder(lambda m: vistos.update(aviso=[b.text() for b in m.findChildren(QPushButton)]))
    avisar(janela, "Erro", "texto")
    assert vistos["aviso"] == ["Fechar"]


def test_perguntas_da_janela_dizem_a_acao(janela, tmp_path):
    vistas = []
    _responder(lambda m: vistas.append((m.titulo.text(), m.botao_acao.text(), m.parentWidget())))
    janela.lote = type("L", (), {"total": 1, "cancelado": False, "parar": lambda s: None})()
    assert not janela.close() and janela.isVisible()  # Esc/fechar na pergunta mantêm o programa aberto
    janela.lote = None
    assert vistas == [("Sair durante a conversão?", "Sair", janela)]
    historico.registrar(relatorio_de_falha(str(tmp_path / "a.CR2"), FalhaDecodificacao()), None)
    janela.mostrar_historico()
    d = janela.dialogo
    _responder(lambda m: vistas.append((m.botao_acao.text(), m.parentWidget())) or m.botao_acao.click())
    d.botao_limpar.click()
    assert vistas[1] == ("Limpar", d) and historico.listar() == []  # abre sobre o histórico, não atrás dele


# ------------------------------------------------------------------ erro inesperado
def test_erro_inesperado_e_mostrado_uma_vez(janela, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # devolvido ao fim do teste
    modulo_app._registrar_falhas()
    tratar, mostrados = sys.excepthook, []

    def mostrar(_pai, titulo, texto):
        mostrados.append((titulo, texto))
        tratar(ValueError, ValueError("outro"), None)  # um segundo erro com a mensagem aberta

    monkeypatch.setattr(modulo_app, "avisar", mostrar)
    tratar(ValueError, ValueError("primeiro"), None)
    assert len(mostrados) == 1 and "primeiro" in mostrados[0][1] and "registro" in mostrados[0][1]
    tratar(ValueError, ValueError("depois"), None)
    assert len(mostrados) == 2
    reserva = []
    monkeypatch.setattr(modulo_app, "avisar", lambda *_: 1 / 0)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: reserva.append(a[2]))
    tratar(ValueError, ValueError("na nossa janela"), None)
    assert "na nossa janela" in reserva[0]


# ------------------------------------------------------------------ menu do logo e tema
def test_logo_abre_o_menu_embaixo_dele_e_esc_devolve_o_foco(janela):
    assert janela.zona(*janela.botao_menu.geometry().center().toTuple()) == moldura.HTCLIENT
    assert janela.zona(janela.botao_menu.geometry().right() + 60, 15) == moldura.HTCAPTION  # o título ainda arrasta
    janela.vazia.pasta.setFocus()
    QTest.mouseClick(janela.botao_menu, Qt.MouseButton.LeftButton)
    m = janela.menu
    assert m.isVisible() and m.y() + 12 >= janela.botao_menu.mapToGlobal(QPoint(0, janela.botao_menu.height())).y()
    assert m.focusWidget() is janela.tema.amostras["aero_claro"]
    QTest.keyClick(m, Qt.Key.Key_Escape)
    assert not m.isVisible() and janela.focusWidget() is janela.vazia.pasta
    QTest.keySequence(janela, "F10")
    assert m.isVisible()
    QTest.keyClick(m, Qt.Key.Key_F10)
    assert not m.isVisible()


def test_menu_nao_reabre_com_o_clique_que_o_fecha_e_cabe_na_tela(janela, monkeypatch):
    janela.abrir_menu()
    m, sem_repetir = janela.menu, []
    definir = m.setAttribute

    def registrar(atributo, ligado=True):  # o Qt consome o atributo ao fechar: só dá para ver o pedido
        if atributo == Qt.WidgetAttribute.WA_NoMouseReplay:
            sem_repetir.append(ligado)
        definir(atributo, ligado)

    monkeypatch.setattr(m, "setAttribute", registrar)
    no_logo = m.mapFromGlobal(janela.botao_menu.mapToGlobal(janela.botao_menu.rect().center()))
    QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=no_logo)
    assert not m.isVisible() and sem_repetir == [True]
    janela.abrir_menu()
    QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=QPoint(m.width() + 50, m.height() + 50))
    assert not m.isVisible() and sem_repetir == [True, False]
    tela = janela.screen().availableGeometry()
    m.abrir_em(janela.botao_menu, tela.bottomRight())
    visivel = m.geometry().adjusted(12, 12, -12, -12)
    assert tela.contains(visivel)
    m.close()


def test_itens_do_menu_agem_e_fecham(janela, tmp_path):
    abertas = []
    janela.abrir_pasta = lambda p: abertas.append(p) or True
    janela.abrir_menu()
    assert not janela.menu.destino.isEnabled()  # ainda não há destino
    janela.menu.close()
    janela.opcoes.definir_pasta(str(tmp_path))
    janela.abrir_menu()
    janela.menu.destino.click()
    assert abertas == [tmp_path] and not janela.menu.isVisible()
    for item, classe in ((janela.menu.historico, DialogoHistorico), (janela.menu.sobre, DialogoSobre)):
        janela.abrir_menu()
        item.setFocus()
        QTest.keyClick(item, Qt.Key.Key_Return)
        assert isinstance(janela.dialogo, classe) and not janela.menu.isVisible()
        janela.dialogo.close()
    janela.abrir_menu()
    janela.menu.historico.setFocus()
    QTest.keyClick(janela.menu.historico, Qt.Key.Key_Down)
    assert janela.menu.focusWidget() is janela.menu.destino
    janela.menu.close()


def test_botao_claro_escuro_muda_tudo_e_lembra_o_tema_claro(janela, tema_claro):
    b = janela.botao_tema
    assert b.text() == "Escuro" and b.simbolo == "lua"
    b.click()
    assert janela.config.tema == "aero_escuro" == janela.tema.atual() and tokens.atuais() is tokens.ESCURO
    assert b.text() == "Claro" and b.simbolo == "sol" and "claro" in b.toolTip()
    QTest.keySequence(janela, "Ctrl+T")
    assert janela.config.tema == "aero_claro" == janela.tema.atual()
    janela.tema.amostras["simplificado"].click()
    assert janela.config.tema == "simplificado" and janela.vidro_atual == vidro.OPACO
    assert "Simplificado" in janela.menu.motivo.text() and not janela.menu.motivo.isHidden()
    b.click()
    assert janela.config.tema == "aero_escuro" and janela.menu.motivo.isHidden() == (not janela.motivo_do_vidro)
    b.click()
    assert janela.config.tema == "simplificado"  # o claro que estava em uso, e não outro
    janela.close()
    assert settings.carregar().tema == "simplificado"


def test_tema_pode_mudar_durante_o_lote(janela, tema_claro):
    janela.lote = type("L", (), {"total": 1, "cancelado": False, "parar": lambda s: None})()
    janela._atualizar_botoes()
    assert not janela.opcoes.isEnabled() and janela.botao_tema.isEnabled() and janela.seletor_vidro.isEnabled()


# ------------------------------------------------------------------ relatório e histórico
def test_relatorio_copia_salva_e_avisa_quando_nao_pode(janela, tmp_path, monkeypatch):
    rel = relatorio_de_falha(str(tmp_path / "<b>x.CR2"), FalhaDecodificacao())
    d = DialogoRelatorio(rel, None, janela)
    assert d.titulo.text() == "<b>x.CR2" and "não realizada" in d.subtitulo.text()
    assert "Não foi possível guardar" in d.onde.text()
    d._copiar()
    assert QGuiApplication.clipboard().text() == d.texto and d.botao_copiar.text() == "Copiado"
    destino = tmp_path / "r.txt"
    monkeypatch.setattr(dialogos.QFileDialog, "getSaveFileName", lambda *a: (str(destino), ""))
    d._salvar()
    assert destino.read_text(encoding="utf-8") == d.texto
    avisos = []
    monkeypatch.setattr(dialogos, "avisar", lambda _p, titulo, texto: avisos.append(titulo))
    monkeypatch.setattr(dialogos.QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "nao" / "r.txt"), ""))
    d._salvar()
    assert avisos == ["Não foi possível salvar"]


def test_historico_vazio_convida_e_teclado_abre_o_relatorio(janela, tmp_path):
    janela.mostrar_historico()
    d = janela.dialogo
    assert d.centro.currentIndex() == 0 and not d.botao_relatorio.isEnabled() and d.focusWidget() is d.botao_fechar
    d.close()
    caminho = tmp_path / "r.json"
    import json
    caminho.write_text(json.dumps(relatorio_de_falha(str(tmp_path / "a.CR2"), FalhaDecodificacao())), encoding="utf-8")
    historico.registrar(relatorio_de_falha(str(tmp_path / "a.CR2"), FalhaDecodificacao()), str(caminho))
    janela.mostrar_historico()
    d = janela.dialogo
    assert d.centro.currentIndex() == 1 and d.focusWidget() is d.tabela and d.aviso.text().startswith("1 conversão.")
    assert not d.tabela.item(0, 2).icon().isNull()
    assert d.tabela.item(0, 2).foreground().color().name() == tokens.atuais()["erro"].lower()
    d.tabela.selectRow(0)
    d.tabela.itemActivated.emit(d.tabela.item(0, 0))
    assert isinstance(d.relatorio_aberto, DialogoRelatorio) and d.relatorio_aberto.parentWidget() is d
    d.relatorio_aberto.close()
    caminho.unlink()
    d.ver_relatorio()
    assert d.aviso.property("situacao") == "aviso"


# ------------------------------------------------------------------ comparação
def _lado(valor: int, sha: str) -> LadoComparacao:
    imagem = ImagemTela(60, 40, 8, np.full((40, 60, 3), valor, np.uint8).tobytes())
    return LadoComparacao(imagem, (imagem,) * (GRADE * GRADE), b"", sha, 600, 400)


def _comparacao(identicas: bool) -> ComparacaoVisual:
    return ComparacaoVisual(_lado(90, "ab" * 32), _lado(90 if identicas else 91, "cd" * 32), identicas, None)


def test_comparacao_pelo_teclado_e_textos(janela):
    d = DialogoComparacao(_comparacao(True), janela)
    d.show()
    assert d.focusWidget() is d.visores_previa[0] and d.regiao == 4
    for tecla, regiao in ((Qt.Key.Key_Left, 3), (Qt.Key.Key_Left, 3), (Qt.Key.Key_Up, 0), (Qt.Key.Key_Right, 1),
                          (Qt.Key.Key_Down, 4), (Qt.Key.Key_Down, 7), (Qt.Key.Key_Down, 7)):
        QTest.keyClick(d.visores_previa[0], tecla)
        assert d.regiao == regiao
    assert "região 8 de 9" in d.rotulo_detalhe.text()
    assert d.titulo.text() == "Imagens idênticas" and d.veredito.property("situacao") == "ok"
    QTest.keyClick(d.visores_previa[0], Qt.Key.Key_Return)
    assert not d.isVisible()
    diferente = DialogoComparacao(_comparacao(False), janela)
    assert "diferentes" in diferente.titulo.text() and diferente.veredito.property("situacao") == "erro"


def test_numeros_da_diferenca_no_padrao_brasileiro(janela):
    def veredito(pixels: int, fracao: float) -> str:
        m = Comparacao(False, pixels, fracao, 12, 0.5, 98.765, 0.9999871)
        return DialogoComparacao(replace(_comparacao(False), metricas=m), janela).veredito.text()

    assert "DIFERENTES: 1,2500% dos pixels, diferença máxima 12 de 65535, PSNR 98,77 dB, SSIM 0,999987." in veredito(
        3000, 0.0125)
    assert "menos de 0,0001% dos pixels" in veredito(1, 1 / 24_000_000)  # nunca "0,0000%"


# ------------------------------------------------------------------ sobre, tamanhos e textos
def test_sobre_mostra_versao_atalhos_reais_e_abre_os_registros(janela):
    import aeroraw

    abertas = []
    janela.abrir_pasta = lambda p: abertas.append(p) or True
    janela.mostrar_sobre()
    d = janela.dialogo
    assert aeroraw.__version__ in d.subtitulo.text()
    textos = {r.text() for r in d.findChildren(QLabel)}
    assert {"ExifTool, de Phil Harvey", "LibRaw e rawpy", dialogos.AUTORIA} <= textos
    licenca = (Path(__file__).parents[2] / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in licenca and "Copyright (c) 2026 Pedro Paulo de Lima" in licenca
    existentes = {a.shortcut().toString().replace("Return", "Enter") for a in janela.actions()}
    existentes.add("Espaço")  # tratado pela própria lista (test_triagem_tela confere)
    assert {atalho for atalho, _ in dialogos.ATALHOS} == existentes  # nem atalho inventado nem esquecido
    next(b for b in d.findChildren(QPushButton) if "registros" in b.text()).click()
    assert abertas == [pasta_dados()]


@pytest.mark.parametrize("chave", settings.TEMAS)
def test_nada_se_sobrepoe_no_tamanho_minimo(janela, tema_claro, chave, tmp_path):
    janela._aplicar_tema(chave)
    rel = relatorio_de_falha(str(tmp_path / "a.CR2"), FalhaDecodificacao())
    for d in (DialogoComparacao(_comparacao(True), janela),
              DialogoRelatorio(rel, str(tmp_path / "r.json"), janela),
              DialogoHistorico(janela.perguntar, janela.abrir_pasta, janela),
              DialogoSobre(lambda: None, janela)):
        d.resize(d.minimumSize())
        d.show()
        QApplication.processEvents()
        interior = [w for w in d.findChildren(QWidget) if w.isVisible() and isinstance(w, (QLabel, QPushButton))]
        assert len(interior) > 3
        for w in interior:
            if w.hasHeightForWidth() and w.pixmap().isNull():
                assert w.height() >= w.heightForWidth(w.width()), (type(d).__name__, w.text())
            for outro in interior:
                if outro is not w and outro.parentWidget() is w.parentWidget():
                    assert not w.geometry().intersects(outro.geometry()), (type(d).__name__, w.text(), outro.text())
        d.close()


def test_dialogos_abrem_dentro_da_tela(janela, monkeypatch):
    from PySide6.QtCore import QRect

    class Tela:
        @staticmethod
        def availableGeometry():  # noqa: N802
            return QRect(0, 0, 1024, 560)

    monkeypatch.setattr(JanelaPrincipal, "screen", lambda _s: Tela)
    d = DialogoHistorico(janela.perguntar, janela.abrir_pasta, janela)
    assert d.width() <= 1000 and d.height() <= 536
    assert isinstance(d, QDialog) and auxiliares.NOME_DO_PROGRAMA == "AeroRAW Converter"
