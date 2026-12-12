"""Tela principal (Etapa U3): barra, convite inicial, lista, prévia, opções, doca e adaptação à largura."""
import pytest
from conftest import esperar
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDragLeaveEvent, QDropEvent, QFont, QGuiApplication, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QLineEdit,
    QMenu,
    QStyle,
    QStyleOptionGroupBox,
    QStyleOptionViewItem,
)

from aeroraw.config import settings
from aeroraw.config.modes import Modo, opcoes_do_modo
from aeroraw.ui import janela as modulo
from aeroraw.ui import temas
from aeroraw.ui.aero import moldura, tokens
from aeroraw.ui.aero.moldura import LADO, TOPO
from aeroraw.ui.aero.pecas import CampoDeCaminho, ListaSuspensa, RotuloElidido, quebrar
from aeroraw.ui.janela import ALTURA_DA_DOCA, LARGURA_ESTREITA, LARGURA_MINIMA, JanelaPrincipal
from aeroraw.ui.painel_opcoes import PainelOpcoes
from aeroraw.ui.partes import CAMPOS_DO_ORIGINAL, CAMPOS_DO_PNG, LEGENDA_PREVIA, PAPEL_FRACAO, PAPEL_SITUACAO


@pytest.fixture
def janela(app, monkeypatch):
    j = JanelaPrincipal(settings.Configuracoes())
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    j.abrir_pasta = lambda *_: pytest.fail("abertura inesperada")
    monkeypatch.setattr(j.leve, "enviar", lambda *a, **k: None)  # nenhuma leitura: só a tela
    j.resize(1196, 824)
    j.show()
    j.activateWindow()
    esperar(j.isActiveWindow, 5)
    yield j
    j.lote = None
    j.encerrar()
    j.deleteLater()


class _Lote:
    total, cancelado = 2, False

    def parar(self):
        pass


def _fotos(j, quantas=3):
    j.adicionar([f"C:/fotos/IMG_{i}.CR2" for i in range(quantas)])
    QTest.qWait(20)


# ------------------------------------------------------------------ convite e lista
def test_convite_sem_fotos_e_lista_com_fotos(janela):
    assert janela.centro.currentWidget() is janela.vazia and janela.vazia.fotos.hasFocus()
    _fotos(janela)
    assert janela.lista.isVisible() and janela.lista.hasFocus()
    assert janela.painel_fotos.titulo.text() == "Fotos (3)"
    janela.lista.selectAll()
    janela.remover_selecionada()
    assert janela.vazia.isVisible() and janela.vazia.fotos.hasFocus() and janela.painel_fotos.titulo.text() == "Fotos"


def test_primeira_foto_entra_selecionada_com_a_janela_ativa(janela):
    """Regressão: o foco chegava à lista antes da seleção e o Qt deixava a foto atual sem selecionar."""
    _fotos(janela)
    assert [i.row() for i in janela.lista.selectedIndexes()] == [0]
    assert janela.botao_converter.isEnabled() and janela.botao_remover.isEnabled()


def test_botoes_de_importar_abrem_a_escolha(janela, monkeypatch):
    pedidos = []
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: pedidos.append("fotos") or ([], ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: pedidos.append("pasta") or "")
    for b in (janela.botao_adicionar, janela.vazia.fotos, janela.botao_adicionar_pasta, janela.vazia.pasta):
        QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    QTest.keyClick(janela.vazia.fotos, Qt.Key.Key_Space)
    QTest.keySequence(janela, "Ctrl+O")
    QTest.keySequence(janela, "Ctrl+Shift+O")
    assert pedidos == ["fotos", "fotos", "pasta", "pasta", "fotos", "fotos", "pasta"]


def test_demais_botoes_chamam_a_acao_certa(app, monkeypatch):
    chamadas = []
    acoes = {"botao_remover": "remover_selecionada", "botao_comparar": "comparar", "botao_relatorio": "mostrar_relatorio",
             "botao_destino": "abrir_destino", "botao_historico": "mostrar_historico", "botao_cancelar": "cancelar",
             "botao_converter": "converter", "botao_todas": "converter_todas"}
    for acao in acoes.values():
        monkeypatch.setattr(JanelaPrincipal, acao, lambda _self, a=acao: chamadas.append(a))
    j = JanelaPrincipal(settings.Configuracoes())
    for nome in acoes:
        b = getattr(j, nome)
        b.setEnabled(True)
        b.click()
        assert b.text() and (b.toolTip() or nome == "botao_historico")
    assert chamadas == list(acoes.values())
    j.encerrar()
    j.deleteLater()


def test_lista_desenha_situacao_e_andamento(janela):
    _fotos(janela)
    chave = list(janela.fotos)[1]
    foto, item = janela.fotos[chave], janela._itens[chave]
    cores = tokens.atuais()

    def desenho():
        janela._rotular(chave)
        imagem = QImage(260, 66, QImage.Format.Format_RGB32)
        imagem.fill(QColor(cores["superficie"]))
        p = QPainter(imagem)
        o = QStyleOptionViewItem()
        o.initFrom(janela.lista)
        o.rect, o.widget, o.font = QRect(0, 0, 260, 66), janela.lista, janela.lista.font()
        janela.lista.itemDelegate().paint(p, o, janela.lista.indexFromItem(item))
        p.end()
        return imagem

    def pixels(imagem, cor):
        return sum(imagem.pixelColor(x, y).name() == cor.lower() for x in range(84, 260) for y in range(66))

    foto.ocupacao, foto.fracao = "Gravando o PNG… 40%", .40
    assert item.data(PAPEL_FRACAO) is None
    pouco = pixels(desenho(), cores["primario3"])
    assert item.data(PAPEL_FRACAO) == .40 and item.data(PAPEL_SITUACAO) is None
    foto.fracao = .80
    assert pixels(desenho(), cores["primario3"]) == pytest.approx(2 * pouco, rel=.05) and pouco > 100
    foto.ocupacao, foto.nota, foto.nota_tipo = "", "Cancelada antes de começar", "aviso"
    assert pixels(desenho(), cores["primario3"]) == 0  # acabou: a barra some mesmo com a fração antiga guardada
    assert item.data(PAPEL_SITUACAO) == "aviso"
    assert pixels(desenho(), cores["aviso"]) > 0
    assert item.text() == "IMG_1.CR2\nCancelada antes de começar"


# ------------------------------------------------------------------ prévia e dados
def test_dados_do_png_so_depois_de_converter(janela):
    _fotos(janela)
    assert set(janela.campos) == {"Arquivo", "Situação", "Triagem", *CAMPOS_DO_ORIGINAL, *CAMPOS_DO_PNG}
    assert janela.painel_previa.original.isVisible() and not janela.painel_previa.png.isVisible()
    assert janela.painel_previa.legenda.toolTip() == LEGENDA_PREVIA  # a explicação completa continua na tela
    assert "não é a revelação" in janela.painel_previa.legenda.text()


def test_valor_pode_ser_copiado_inteiro(janela, app, monkeypatch):
    monkeypatch.setattr(QMenu, "popup", lambda menu, _onde: menu.actions()[0].trigger())
    campo = janela.campos["Câmera"]
    campo.setText("Canon EOS com um nome muito, muito comprido que não cabe aqui")
    antes = QGuiApplication.clipboard().text()
    try:
        from PySide6.QtGui import QContextMenuEvent

        app.sendEvent(campo, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(2, 2), QPoint(2, 2)))
        assert QGuiApplication.clipboard().text() == campo.text()
    finally:
        QGuiApplication.clipboard().setText(antes)


# ------------------------------------------------------------------ opções
def test_cartoes_dizem_o_que_cada_modo_gera(app):
    p = PainelOpcoes(settings.Configuracoes())
    for modo, cartao in p.botoes_modo.items():
        espaco = opcoes_do_modo(modo, p._personalizado).espaco.nome.split(" (")[0]
        assert cartao.resultado == f"PNG de 16 bits · {espaco}"
        assert cartao.resultado in cartao.accessibleDescription()
    p.definir_modo(Modo.PERSONALIZADO)
    p.espaco.setCurrentIndex(p.espaco.findData("ADOBE_RGB"))
    assert "Adobe RGB" in p.botoes_modo[Modo.PERSONALIZADO].resultado
    assert "ProPhoto" in p.botoes_modo[Modo.FIDELIDADE].resultado
    assert "Adobe RGB" in p.resumo_da_saida() and "na pasta do original" in p.resumo_da_saida()


def test_ajustes_recolhidos_nos_modos_fixos_e_abertos_no_personalizado(app):
    p = PainelOpcoes(settings.Configuracoes())
    assert not p.ajustes.aberta and p.ajustes.corpo.isHidden() and not p.ajustes.resumo.isHidden()
    assert "AHD" in p.ajustes.resumo.text() and "compressão 6" in p.ajustes.resumo.text()
    p.ajustes.botao.click()  # ainda dá para ver os valores, travados
    assert p.ajustes.aberta and not p.grupo_imagem.isHidden() and not p.algoritmo.isEnabled()
    p.definir_modo(Modo.COMPATIBILIDADE)
    assert not p.ajustes.aberta
    p.definir_modo(Modo.PERSONALIZADO)
    assert p.ajustes.aberta and p.algoritmo.isEnabled() and p.ajustes.resumo.isHidden()
    p.metadados.setChecked(False)
    p.compressao.setValue(1)
    assert "sem metadados" in p.ajustes.resumo.text() and "compressão 1" in p.ajustes.resumo.text()
    assert PainelOpcoes(settings.Configuracoes(modo="personalizado")).ajustes.aberta


def test_mudanca_de_opcao_avisa_uma_vez_e_atualiza_a_doca(janela, tmp_path):
    avisos = []
    janela.opcoes.alterado.connect(lambda: avisos.append(1))
    janela.opcoes.definir_modo(Modo.COMPATIBILIDADE)
    assert len(avisos) == 1 and "sRGB" in janela.doca.saida.text()
    assert not janela.botao_destino.isEnabled()
    janela.opcoes.definir_pasta(str(tmp_path / "revelados"))
    assert janela.doca.saida.text().endswith("na pasta “revelados”") and janela.botao_destino.isEnabled()


def test_cartao_inteiro_e_clicavel_e_as_setas_trocam(janela):
    cartao = janela.opcoes.botoes_modo[Modo.COMPATIBILIDADE]
    QTest.mouseClick(cartao, Qt.MouseButton.LeftButton, pos=QPoint(cartao.width() - 6, cartao.height() - 6))
    assert janela.opcoes.modo() is Modo.COMPATIBILIDADE
    cartao.setFocus()
    QTest.keyClick(cartao, Qt.Key.Key_Up)
    assert janela.opcoes.modo() is Modo.FIDELIDADE and "ProPhoto" in janela.doca.saida.text()


# ------------------------------------------------------------------ doca
def test_doca_fica_no_vidro_e_a_borda_continua_livre(janela):
    margens, doca = janela.contentsMargins(), janela.doca.geometry()
    assert margens.bottom() == ALTURA_DA_DOCA and doca.top() >= janela.height() - ALTURA_DA_DOCA
    assert doca.bottom() < janela.height() - LADO + 1 and doca.left() == LADO
    assert janela.zona(400, janela.height() - 2) == moldura.HTBOTTOM
    assert janela.zona(2, janela.height() - 40) == moldura.HTLEFT
    assert janela.zona(*janela.doca.mapTo(janela, janela.botao_todas.geometry().center()).toTuple()) == moldura.HTCLIENT
    janela.showMaximized()
    assert janela.contentsMargins().bottom() == ALTURA_DA_DOCA and janela.doca.width() == janela.width()
    janela.showNormal()


@pytest.mark.parametrize("com_borda", [True, False])
def test_vidro_da_doca_e_translucido_e_so_existe_com_ela(app, com_borda):
    def desenhar(doca):
        imagem = QImage(600, 400, QImage.Format.Format_ARGB32_Premultiplied)
        imagem.fill(Qt.GlobalColor.transparent)
        p = QPainter(imagem)
        lado = LADO if com_borda else 0
        moldura.pintar(p, 600, 400, QRect(lado, TOPO, 600 - 2 * lado, 400 - TOPO - doca).toRectF(), com_borda=com_borda)
        p.end()
        return imagem

    com, sem = desenhar(88), desenhar(LADO if com_borda else 0)
    assert 140 < com.pixelColor(300, 355).alpha() < 255
    assert com.pixelColor(300, 200).alpha() == 0  # o interior é da janela
    assert sem.pixelColor(300, 355).alpha() == 0
    assert com.copy(0, 0, 600, TOPO) == sem.copy(0, 0, 600, TOPO)  # a barra de título não muda


def test_cancelar_toma_o_lugar_de_converter_durante_o_lote(janela):
    _fotos(janela, 2)
    doca = janela.doca
    assert doca.converter.isVisible() and doca.todas.isVisible() and not doca.cancelar.isVisible()
    assert not doca.progresso.isVisible() and doca.saida.isVisible()
    janela.lote = _Lote()
    janela._atualizar_botoes()
    assert doca.cancelar.isVisible() and doca.cancelar.isEnabled() and not doca.todas.isVisible()
    assert doca.progresso.isVisible() and not doca.saida.isVisible()
    janela.lote, janela._comparando = None, next(iter(janela.fotos))  # comparar não pode ser cancelado
    janela._atualizar_botoes()
    assert doca.progresso.isVisible() and not doca.cancelar.isVisible()
    assert doca.todas.isVisible() and not doca.todas.isEnabled()
    janela._comparando = None


def test_mostrador_usa_cor_e_selo_por_resultado(janela):
    janela._avisar("ok", "ok")
    assert janela.mensagem.property("situacao") == "ok" and janela.doca.selo.isVisible()
    assert janela.mensagem.palette().windowText().color().name() == tokens.atuais()["ok"].lower()
    janela._avisar("texto comum")
    assert not janela.doca.selo.isVisible()
    assert janela.mensagem.palette().windowText().color().name() == tokens.atuais()["texto"].lower()


# ------------------------------------------------------------------ largura
def test_janela_estreita_troca_previa_por_opcoes(janela):
    _fotos(janela)
    assert janela.painel_opcoes.isVisible() and janela.painel_previa.isVisible()
    janela.botao_opcoes.click()  # larga: esconder só aumenta a prévia
    assert not janela.painel_opcoes.isVisible() and janela.painel_previa.isVisible()
    janela.resize(LARGURA_ESTREITA - 1, 700)
    QTest.qWait(20)
    assert not janela.painel_opcoes.isVisible() and janela.painel_previa.isVisible() and not janela.botao_opcoes.isChecked()
    janela.botao_opcoes.click()
    assert janela.painel_opcoes.isVisible() and not janela.painel_previa.isVisible() and janela.lista.isVisible()
    janela.resize(LARGURA_ESTREITA, 700)
    QTest.qWait(20)
    assert janela.painel_opcoes.isVisible() and janela.painel_previa.isVisible() and janela.botao_opcoes.isChecked()


def test_cabe_na_metade_de_uma_tela_pequena(janela):
    assert janela.minimumWidth() == LARGURA_MINIMA <= 1366 // 2 and janela.minimumHeight() <= 600
    janela.resize(janela.minimumSize())
    QTest.qWait(20)
    assert janela.width() == LARGURA_MINIMA and not janela.painel_opcoes.isVisible()


# ------------------------------------------------------------------ arrastar
def test_realce_ao_arrastar(janela, tmp_path, app):
    (tmp_path / "a.CR2").write_bytes(b"x")
    dados = QMimeData()
    argumentos = (Qt.DropAction.CopyAction, dados, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    texto = QDragEnterEvent(QPoint(9, 9), *argumentos)
    texto.ignore()
    janela.dragEnterEvent(texto)  # um texto arrastado não interessa
    assert not texto.isAccepted() and not janela.realce.isVisible()
    dados.setUrls([QUrl.fromLocalFile(str(tmp_path / "a.CR2"))])
    janela.dragEnterEvent(QDragEnterEvent(QPoint(9, 9), *argumentos))
    assert janela.realce.isVisible() and janela.realce.size() == janela.centralWidget().size()
    assert janela.realce.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    janela.dragLeaveEvent(QDragLeaveEvent())
    assert not janela.realce.isVisible()
    janela.dragEnterEvent(QDragEnterEvent(QPoint(9, 9), *argumentos))
    janela.dropEvent(QDropEvent(QPointF(9, 9), *argumentos))
    assert not janela.realce.isVisible() and janela.lista.count() == 1


# ------------------------------------------------------------------ peças
def test_texto_quebrado_com_reticencias_so_no_fim(app):
    fonte = QFont(tokens.FONTE)
    texto = "Uma frase comprida o bastante para ocupar várias linhas quando a largura é pequena"
    inteiro, cortado = quebrar(texto, fonte, 5000, 2)
    assert (inteiro, cortado) == ([texto], False)
    linhas, cortado = quebrar(texto, fonte, 220, 2)
    assert cortado and len(linhas) == 2 and linhas[1].endswith("…") and texto.startswith(linhas[0])
    linhas, cortado = quebrar(texto, fonte, 220, 99)
    assert not cortado and " ".join(linhas) == texto
    assert quebrar("", fonte, 100, 1)[1] is False


def test_rotulo_comprido_nao_alarga_a_janela(app):
    r = RotuloElidido("x" * 5000)
    assert r.minimumSizeHint().width() == 40 and not r.grab().isNull()
    c = ListaSuspensa()
    c.addItem("y" * 500)
    c.resize(120, 28)
    assert not c.grab().isNull() and c.currentText() == "y" * 500  # só o desenho é encurtado
    c.showPopup()
    assert c.view().minimumWidth() > c.fontMetrics().horizontalAdvance("y" * 500)  # aberta, a opção aparece inteira
    c.hidePopup()


def test_cores_do_que_e_pintado_por_codigo_acompanham_o_tema(app):
    for chave, tema in temas.TEMAS.items():
        temas.aplicar_tema(app, chave)
        assert tokens.atuais() is tema.cores


def test_aviso_na_barra_de_tarefas_ao_terminar(janela, monkeypatch):
    alertas = []
    monkeypatch.setattr(modulo.QApplication, "alert", lambda w, *a: alertas.append(w))
    janela.lote, janela._do_lote = _Lote(), set()
    from aeroraw.jobs.fila import Resumo

    for convertidas, falhas, tipo in ((2, 0, "ok"), (1, 1, "erro"), (1, 0, "aviso")):
        janela.lote = _Lote()
        janela._terminar_lote(Resumo(total=2, convertidas=convertidas, puladas=2 - convertidas - falhas, falhas=falhas,
                                     canceladas=0, nao_iniciadas=0, tempo_s=1.0))
        assert janela.mensagem.property("situacao") == tipo
    assert alertas == [janela] * 3


# ------------------------------------------------------------------ textos (Etapa U5)
def test_mensagens_concordam_em_numero(janela, tmp_path):
    texto = janela.mensagem.text
    janela.adicionar(["C:/fotos/a.CR2"])
    assert texto() == "1 foto adicionada."
    janela.adicionar(["C:/fotos/a.CR2", "C:/fotos/b.CR2", "C:/fotos/c.CR2", "C:/fotos/nota.txt"])
    assert texto() == "2 fotos adicionadas. 1 já estava na lista. 1 arquivo ignorado: só .CR2 é aceito."
    janela.adicionar(["C:/fotos/a.CR2", "C:/fotos/b.CR2"])
    assert texto() == "Nenhuma foto nova. 2 já estavam na lista."
    janela.adicionar([str(tmp_path)])  # só uma pasta: a contagem vem depois da procura
    assert texto() == "Procurando fotos nas pastas…"


def test_resumo_do_lote_concorda_em_numero():
    from aeroraw.jobs.fila import Resumo

    def resumo(**n):
        zeros = dict(convertidas=0, puladas=0, falhas=0, canceladas=0, nao_iniciadas=0)
        return JanelaPrincipal._texto_resumo(Resumo(total=9, tempo_s=1.0, **(zeros | n)), None)

    assert resumo(convertidas=1, puladas=2, falhas=1) == (
        "Lote concluído em 1,0 s: 1 convertida e verificada, 2 puladas, 1 com falha.")
    assert resumo(convertidas=3, canceladas=1, nao_iniciadas=5) == (
        "Lote cancelado em 1,0 s: 3 convertidas e verificadas, 1 interrompida, 5 não iniciadas.")


def test_nenhum_texto_da_interface_usa_plural_entre_parenteses():
    import re
    from pathlib import Path

    pasta = Path(modulo.__file__).parent
    achados = [(a.name, m.group()) for a in pasta.rglob("*.py")
               for m in re.finditer(r"[a-zçãéíó]{3,}\((?:s|es|m|is)\)", a.read_text(encoding="utf-8"))]
    assert achados == []


# ------------------------------------------------------------------ acabamento (Etapa U5)
@pytest.mark.parametrize("chave", settings.TEMAS)
def test_titulo_do_grupo_nao_apaga_a_borda(app, chave):
    """O Qt apaga a borda sob o retângulo do título. A letra varia com o computador (o defeito apareceu com 21
    de altura): o título precisa dispor da margem inteira."""
    temas.aplicar_tema(app, chave)
    grupo = QGroupBox("Destino")
    grupo.resize(300, 100)
    grupo.ensurePolished()
    opcao = QStyleOptionGroupBox()
    grupo.initStyleOption(opcao)
    titulo, quadro = (grupo.style().subControlRect(QStyle.ComplexControl.CC_GroupBox, opcao, parte, grupo)
                      for parte in (QStyle.SubControl.SC_GroupBoxLabel, QStyle.SubControl.SC_GroupBoxFrame))
    assert titulo.y() == 0 and quadro.y() >= 21 and titulo.bottom() < quadro.y()


def test_dados_nao_ficam_espremidos_na_janela_minima(janela):
    """As linhas dos dois blocos ficam alinhadas e com a altura inteira, com a altura de letra do Windows."""
    _fotos(janela)
    janela.painel_previa.png.show()
    tamanho = 9.0
    while janela.campos["Câmera"].sizeHint().height() < 21:  # a fonte dos testes é mais baixa que a Segoe UI
        tamanho += 0.5
        janela.painel_previa.setStyleSheet(f"* {{ font-size: {tamanho}pt; }}")
        janela.campos["Câmera"].ensurePolished()
    janela.campos["Situação"].setText("Convertida e verificada: a.png")
    janela.resize(janela.minimumSize())
    QTest.qWait(30)
    for nome in (*CAMPOS_DO_ORIGINAL, *CAMPOS_DO_PNG):
        assert janela.campos[nome].height() == janela.campos[nome].sizeHint().height(), nome
    for a, b in zip(CAMPOS_DO_ORIGINAL, CAMPOS_DO_PNG):
        topo = [janela.campos[nome].mapTo(janela, QPoint(0, 0)).y() for nome in (a, b)]
        assert topo[0] == topo[1], (a, b)


def test_resumo_dos_ajustes_nunca_comeca_linha_com_ponto(app):
    painel = PainelOpcoes(settings.Configuracoes())
    texto = painel.ajustes.resumo.text()
    for largura in range(120, 400, 10):
        linhas, _ = quebrar(texto, painel.ajustes.resumo.font(), largura, 20)
        assert not any(linha.startswith("·") for linha in linhas), (largura, linhas)


def test_caminho_comprido_mostra_o_fim_e_volta_ao_normal_com_foco(app, monkeypatch):
    campo = CampoDeCaminho("C:\\Usuarios\\alguem\\Imagens\\viagem de fim de ano\\convertidas")
    campo.resize(150, 30)
    campo.show()
    comuns = []
    monkeypatch.setattr(QLineEdit, "paintEvent", lambda *_: comuns.append(1))
    assert campo.isReadOnly()
    campo.grab()
    assert comuns == []  # com reticências, quem desenha é o campo
    campo.setText("C:\\a")
    campo.grab()
    assert comuns
    comuns.clear()
    campo.setText("x" * 200)
    monkeypatch.setattr(campo, "hasFocus", lambda: True)
    campo.grab()
    assert comuns  # com o foco, dá para percorrer o texto inteiro
