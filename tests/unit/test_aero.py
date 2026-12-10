"""Materiais e componentes do Aero UI Kit (Etapa U1): orbes, logo, símbolos, botão-orbe e fonte."""
import re
from pathlib import Path

import pytest
from conftest import esperar
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QEnterEvent, QFocusEvent, QFont, QHoverEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from aeroraw.config import settings
from aeroraw.ui import icones, temas
from aeroraw.ui.aero import marca, movimento, orbes, simbolos, tokens
from aeroraw.ui.aero.botoes import BotaoOrbe
from aeroraw.ui.janela import JanelaPrincipal

# Pontos do disco de 72 unidades (e da sombra) e a cor que o Firefox desenhou neles com a receita CSS
# original do manual do kit, sobre branco, a 100%. Não vêm do nosso código: são a referência externa.
_PONTOS = ((36, 3), (36, 12), (36, 24), (36, 33), (36, 40), (36, 55), (36, 66), (14, 36), (58, 44), (18, 20),
           (54, 20), (20, 56), (36, 78), (36, 84), (77, 44))
_NAVEGADOR = {
    "safira": ("#61bef2", "#d2ecfc", "#8ac7f0", "#57b2e7", "#328cbd", "#56c5e0", "#3083a5", "#024998", "#004c99",
               "#a2d3f4", "#a2d3f4", "#2384b9", "#cad1d3", "#f3f5f5", "#e3ebee"),
    "lima": ("#90d72d", "#daeec0", "#a8d26e", "#85bd2d", "#71a017", "#b6e03e", "#c5f12b", "#2b6504", "#3a7208",
             "#bcdc99", "#a6d177", "#85bb20", "#c9cdc8", "#f3f4f2", "#e7ebe5"),
    "ambar": ("#f6b944", "#fdeaca", "#f4c781", "#eeaf4b", "#cd882b", "#edc247", "#dcaa3d", "#ac4103", "#b65105",
              "#f7d097", "#f7d097", "#dd9927", "#d3d1ce", "#f5f4f4", "#eeece9"),
    "obsidiana": ("#566e7a", "#afc5d3", "#66859c", "#2f627d", "#1e5f73", "#2e9bb4", "#37b8d4", "#081424", "#091e31",
                  "#7e94a9", "#7e94a9", "#206982", "#cdcdcd", "#f4f4f4", "#ebebeb"),
}


def _canais(cor: QColor) -> tuple[int, int, int]:
    return cor.red(), cor.green(), cor.blue()


@pytest.fixture
def base(app):
    """Janela vazia com o tema claro já aplicado (a fonte vem antes dos componentes)."""
    temas.aplicar_tema(app, "aero_claro")
    w = QWidget()
    QVBoxLayout(w)
    yield w
    w.close()
    w.deleteLater()


# ------------------------------------------------------------------ orbes
@pytest.mark.parametrize("material", orbes.MATERIAIS)
def test_orbe_igual_ao_do_kit_renderizado_por_navegador(app, material):
    imagem = QImage(120, 120, QImage.Format.Format_RGB32)
    imagem.fill(QColor("white"))
    p = QPainter(imagem)
    p.translate(24, 24)
    orbes.desenhar(p, material)
    p.end()
    for (x, y), esperado in zip(_PONTOS, _NAVEGADOR[material], strict=True):
        obtido = _canais(imagem.pixelColor(24 + x, 24 + y))
        diferenca = max(abs(a - b) for a, b in zip(obtido, _canais(QColor(esperado))))
        assert diferenca <= 9, f"{material} em ({x}, {y}): {obtido} != {esperado}"


def test_orbe_pronto_acompanha_a_escala_da_tela(app):
    a100, a200 = orbes.pixmap("lima", 40, 1.0), orbes.pixmap("lima", 40, 2.0)
    assert a200.width() == pytest.approx(2 * a100.width(), abs=1)
    assert a200.devicePixelRatio() == 2.0
    assert orbes.pixmap("lima", 40, 1.0) is a100  # vem da memória: não é redesenhado
    assert orbes.pixmap("lima", 40, 1.0, True).toImage() != a100.toImage()


def test_simbolo_branco_legivel_nos_orbes_chapados(app):
    for material, cor in orbes.CHAPADA.items():
        assert temas.contraste("#FFFFFF", cor) >= 4.5, material


def test_simbolos_e_icones_completos(app):
    assert set(icones.MATERIAL) | {"erro"} == set(simbolos.SIMBOLOS)
    assert set(icones.MATERIAL.values()) == set(orbes.MATERIAIS)
    desenhos = set()
    for nome in simbolos.SIMBOLOS:
        imagem = simbolos.pixmap(nome, 24, "#000000").toImage()
        desenhos.add(bytes(imagem.constBits()))
        assert all(imagem.pixelColor(0, i).alpha() == 0 for i in range(24)), f"{nome} encosta na borda"
    assert len(desenhos) == len(simbolos.SIMBOLOS) - 1  # "erro" e "cancelar" são o mesmo X; o resto difere


@pytest.mark.parametrize("tamanho", [16, 20, 24, 32, 48, 256])
def test_logo_em_todos_os_tamanhos(app, tamanho):
    imagem = marca.pixmap(tamanho).toImage()
    assert (imagem.width(), imagem.height()) == (tamanho, tamanho)
    assert all(imagem.pixelColor(x, y).alpha() == 0 for x in (0, tamanho - 1) for y in (0, tamanho - 1))
    assert imagem.pixelColor(tamanho // 2, tamanho // 2).alpha() == 255, "o corpo da câmera é opaco"
    opacos = sum(imagem.pixelColor(x, y).alpha() > 200 for x in range(tamanho) for y in range(tamanho))
    assert .45 < opacos / tamanho ** 2 < .85, "o desenho ocupa o quadrado sem preenchê-lo todo"


def test_logo_sem_pontos_soltos_nem_corpo_translucido(app):
    imagem = QImage(str(marca.ARQUIVO))
    assert (imagem.width(), imagem.height()) == (256, 256)
    opacidades = [imagem.pixelColor(x, y).alpha() for x in range(256) for y in range(256)]
    assert opacidades.count(255) > .45 * len(opacidades)
    # as quatro faixas da borda ficam vazias: os restos da remoção do fundo sumiram
    assert all(imagem.pixelColor(i, j).alpha() == 0 for i in range(256) for j in (0, 1, 254, 255))


# ------------------------------------------------------------------ botão-orbe
def test_botao_orbe_e_um_botao_comum(base):
    cliques = []
    b = BotaoOrbe("Converter todas", orbes.LIMA, "converter")
    b.clicked.connect(lambda: cliques.append(1))
    base.layout().addWidget(b)
    base.show()
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    QTest.keyClick(b, Qt.Key.Key_Space)
    assert len(cliques) == 2
    b.setEnabled(False)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    assert len(cliques) == 2
    with pytest.raises(ValueError):
        BotaoOrbe("x", "rubi", "converter")


@pytest.mark.parametrize("abaixo", [False, True])
def test_rotulo_do_botao_orbe_nunca_e_cortado(base, abaixo):
    b = BotaoOrbe("Comparar revelação × PNG", orbes.OBSIDIANA, "comparar", abaixo=abaixo)
    base.layout().addWidget(b)
    base.resize(base.minimumSizeHint())
    base.show()
    _, rotulo = b._areas()
    metrica = b.fontMetrics()
    assert rotulo.width() >= metrica.horizontalAdvance(b.text())
    assert rotulo.height() >= metrica.height() and rotulo.bottom() <= b.height()


def _passar_o_ponteiro(b, entra: bool) -> None:
    b.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, entra)
    tipo = QEvent.Type.HoverEnter if entra else QEvent.Type.HoverLeave
    QApplication.sendEvent(b, QHoverEvent(tipo, QPointF(5, 5), QPointF(5, 5), QPointF(-1, -1)))


def test_animacao_do_orbe_so_existe_durante_a_interacao(base, monkeypatch):
    monkeypatch.setattr(movimento, "reduzido", lambda: False)
    b = BotaoOrbe("Fotos", orbes.SAFIRA, "foto")
    base.layout().addWidget(b)
    base.show()
    assert b._animacao is None  # em repouso nada roda nem ocupa memória
    _passar_o_ponteiro(b, True)
    assert b._animacao.state() == b._animacao.State.Running and b._animacao.duration() == 220
    esperar(lambda: b._atual == pytest.approx((1.07, -3.0)), 5)
    assert b._animacao.state() == b._animacao.State.Stopped
    QTest.mousePress(b, Qt.MouseButton.LeftButton)
    esperar(lambda: b._atual == pytest.approx((0.94, 0.0)), 5)
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton)
    _passar_o_ponteiro(b, False)
    esperar(lambda: b._atual == pytest.approx((1.0, 0.0)), 5)


def test_movimento_reduzido_nao_anima(base, monkeypatch):
    monkeypatch.setattr(movimento, "reduzido", lambda: True)
    b = BotaoOrbe("Fotos", orbes.SAFIRA, "foto")
    base.layout().addWidget(b)
    base.show()
    _passar_o_ponteiro(b, True)
    QTest.mousePress(b, Qt.MouseButton.LeftButton)
    assert b._animacao is None and b._atual == (1.0, 0.0)
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton)


def test_movimento_reduzido_ligado_com_o_botao_ampliado(base, monkeypatch):
    monkeypatch.setattr(movimento, "reduzido", lambda: False)
    b = BotaoOrbe("Fotos", orbes.SAFIRA, "foto")
    base.layout().addWidget(b)
    base.show()
    _passar_o_ponteiro(b, True)
    esperar(lambda: b._atual == pytest.approx((1.07, -3.0)), 5)
    monkeypatch.setattr(movimento, "reduzido", lambda: True)
    _passar_o_ponteiro(b, False)
    assert b._animacao is None and b._atual == (1.0, 0.0)  # volta na hora, sem animar


def test_anel_de_foco_so_pelo_teclado(base, app):
    b = BotaoOrbe("Fotos", orbes.SAFIRA, "foto")
    base.layout().addWidget(b)
    base.show()
    sem = b.grab().toImage()
    app.sendEvent(b, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
    assert b.grab().toImage() == sem
    app.sendEvent(b, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    assert b.grab().toImage() != sem
    app.sendEvent(b, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason))
    assert b.grab().toImage() == sem


def test_simplificado_usa_discos_chapados(base, app):
    b = BotaoOrbe("Fotos", orbes.SAFIRA, "foto")
    base.layout().addWidget(b)
    base.show()

    def cores() -> int:
        canto, _ = b._areas()
        imagem = b.grab().toImage()
        x = round((canto.x() + b.diametro / 2) * imagem.devicePixelRatio())
        topo = round(canto.y() + 3)
        return len({imagem.pixelColor(x, topo + i).name() for i in range(6)})

    assert cores() > 3
    temas.aplicar_tema(app, "simplificado")
    assert cores() == 1


# ------------------------------------------------------------------ fonte e folha de estilo
@pytest.mark.parametrize("chave", settings.TEMAS)
def test_folha_sem_peso_700_e_com_imagens_existentes(app, chave):
    qss = temas.folha_de_estilo(chave)
    assert not re.search(r"font-weight:\s*(700|bold)", qss)  # viraria Segoe UI Black no Windows 11
    imagens = re.findall(r'url\("([^"]+)"\)', qss)
    assert len(imagens) >= 6 and all(Path(i).is_file() for i in imagens)


def test_limites_e_foco_visiveis(app):
    for tema in temas.TEMAS.values():
        for a, b in temas.PARES_DE_FOCO:
            assert temas.contraste(tema.cores[a], tema.cores[b]) >= 3, (tema.chave, a, b)


def test_fundo_das_fotos_e_cinza_neutro(app):
    for tema in temas.TEMAS.values():
        assert len(set(_canais(QColor(tema.cores["visor"])))) == 1, tema.chave


def test_fonte_chega_a_todos_os_componentes(base, app, request):
    # O Windows impõe fontes próprias a listas, cabeçalhos e menus; o modo sem tela não. Aqui isso é imitado.
    for classe in ("QAbstractItemView", "QHeaderView", "QMenu"):
        original = app.font(classe)
        request.addfinalizer(lambda c=classe, f=original: app.setFont(f, c))
        app.setFont(QFont("Courier New", 15), classe)
    combo = QComboBox()
    pecas = [QLabel("x"), QPushButton("x"), QCheckBox("x"), QLineEdit(), combo, QListWidget(), QTableWidget(1, 1)]
    for w in pecas:
        base.layout().addWidget(w)
    pecas += [pecas[-1].horizontalHeader(), combo.view(), QMenu(base)]
    for w in pecas:
        w.ensurePolished()
        assert (w.font().family(), w.font().pointSizeF()) == (tokens.FONTE, tokens.FONTE_CORPO_PT), type(w).__name__


@pytest.mark.parametrize("chave", settings.TEMAS)
def test_janela_usa_a_fonte_e_nao_corta_o_painel(app, chave):
    """Regressão: a fonte era aplicada depois de criar a janela e quase nada a usava."""
    app.setFont(QFont("Arial", 20))  # estado de quem ainda não aplicou tema nenhum
    j = JanelaPrincipal(settings.Configuracoes(tema=chave))
    try:
        j.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        j.resize(j.minimumSize())
        j.show()
        app.processEvents()
        textos = [w for w in j.findChildren(QLabel) + j.findChildren(QPushButton) if w.objectName() != "titulo"]
        assert len(textos) > 20
        assert {(w.font().family(), w.font().pointSizeF()) for w in textos} == {(tokens.FONTE, tokens.FONTE_CORPO_PT)}
        j.botao_opcoes.setChecked(True)  # na janela estreita as opções começam fechadas
        app.processEvents()
        visivel = j.painel_opcoes.viewport().width()
        assert j.painel_opcoes.widget().width() <= visivel, "a borda direita das opções ficaria cortada"
        j.menu.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        j.abrir_menu()
        app.processEvents()
        for i in range(j.seletor_vidro.count()):
            livre = j.seletor_vidro.width() - 34  # margens e seta
            assert j.seletor_vidro.fontMetrics().horizontalAdvance(j.seletor_vidro.itemText(i)) <= livre
        for a in j.tema.amostras.values():
            assert a.fontMetrics().horizontalAdvance(a.text()) <= a.width() - 6, a.text()
        j.menu.close()
    finally:
        j.encerrar()
        j.deleteLater()


def test_preferencia_de_animacao_do_windows_nunca_falha(app, monkeypatch):
    assert isinstance(movimento.reduzido(), bool)

    def sem_user32(_nome):
        raise OSError("sem user32")

    monkeypatch.setattr(movimento.ctypes, "WinDLL", sem_user32)
    assert movimento.reduzido() is False


def test_evento_de_entrada_nao_quebra_sem_texto(base):
    b = BotaoOrbe("", orbes.AMBAR, "cancelar", 32)
    b.setAccessibleName("Cancelar")
    base.layout().addWidget(b)
    base.show()
    b.enterEvent(QEnterEvent(QPointF(1, 1), QPointF(1, 1), QPointF(1, 1)))
    assert not b.grab().isNull() and b.sizeHint().width() < 50
