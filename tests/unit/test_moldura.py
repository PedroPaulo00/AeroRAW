"""Moldura Aero (Etapa U2): desenho, modos de vidro, zonas da janela e mensagens do Windows."""
import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

import pytest
from conftest import RAIZ, esperar
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from aeroraw.config import settings
from aeroraw.ui import temas
from aeroraw.ui.aero import moldura, movimento, vidro
from aeroraw.ui.aero.moldura import LADO, RAIO, TOPO, Moldura
from aeroraw.ui.janela import JanelaPrincipal

# Cores que o Firefox desenhou com o CSS original do kit numa janela de 600 × 400 (fora do nosso código).
_PONTOS = ((300, 1), (60, 6), (60, 20), (200, 10), (260, 28), (330, 12), (400, 20), (450, 30), (3, 100), (3, 158),
           (3, 170), (6, 250), (7, 250), (596, 120), (596, 300), (300, 395), (300, 398), (300, 399),
           (300, 34), (300, 35))
_NAVEGADOR = {
    ("#FFFFFF", False): (
        "#ffffff", "#bceaea", "#bceaea", "#6abfbf", "#75d0d0", "#5ab8b8", "#76d2d2", "#62bdbd", "#b2efef", "#e2f8f8",
        "#a2ecec", "#d9f7f7", "#414242", "#afeeee", "#84e6e6", "#65d3d3", "#fdfefe", "#4c4c4c", "#c4ebeb", "#414242"),
    ("#000000", False): (
        "#ffffff", "#81afaf", "#81afaf", "#126767", "#1d7878", "#016060", "#1e7a7a", "#0b6565", "#4d8989", "#7c9393",
        "#3c8686", "#b1cece", "#414242", "#498989", "#1e8080", "#006e6e", "#fbfcfc", "#000000", "#a1c8c8", "#414242"),
    ("#FFFFFF", True): (
        "#ffffff", "#94e1e1", "#94e1e1", "#1eabab", "#20b8b8", "#03a0a0", "#22bcbc", "#12a8a8", "#80e5e5", "#cff5f5",
        "#65e0e0", "#c1f2f2", "#414242", "#7be4e4", "#33d6d6", "#00b7b7", "#fcfefe", "#4c4c4c", "#a1e1e1", "#414242"),
}


def _canais(cor: QColor) -> tuple[int, int, int]:
    return cor.red(), cor.green(), cor.blue()


def _desenhar(largura_px: int, altura_px: int, densidade: float = 1.0, fundo: str | None = None, **opcoes) -> QImage:
    imagem = QImage(largura_px, altura_px, QImage.Format.Format_ARGB32_Premultiplied)
    imagem.fill(Qt.GlobalColor.transparent)
    largura, altura = largura_px / densidade, altura_px / densidade
    p = QPainter(imagem)
    p.scale(densidade, densidade)
    interior = QRectF(LADO, TOPO, largura - 2 * LADO, altura - TOPO - LADO)
    moldura.pintar(p, largura, altura, interior, densidade, **opcoes)
    p.end()
    if fundo is None:
        return imagem
    sobre = QImage(largura_px, altura_px, QImage.Format.Format_RGB32)
    sobre.fill(QColor(fundo))
    p = QPainter(sobre)
    p.drawImage(0, 0, imagem)
    p.end()
    return sobre


class _Janela(Moldura, QWidget):
    avisos = 0

    def vidro_mudou(self) -> None:
        self.avisos += 1


@pytest.fixture
def permitido(monkeypatch):
    """Um Windows em que a transparência pode ser usada (independe do computador que roda o teste)."""
    monkeypatch.setattr(vidro, "transparencia_ligada", lambda: True)
    for nome in ("_alto_contraste", "_sessao_remota", "_economia_de_bateria"):
        monkeypatch.setattr(vidro, nome, lambda: False)


@pytest.fixture
def janela(app, permitido):
    temas.aplicar_tema(app, "aero_claro")
    j = _Janela()
    j.setWindowTitle("AeroRAW Converter")
    j.iniciar_moldura(vidro.DESFOQUE)
    j.resize(700, 400)
    j.show()
    yield j
    j.close()
    j.deleteLater()


# ------------------------------------------------------------------ desenho
@pytest.mark.parametrize("fundo,opaca", _NAVEGADOR)
def test_moldura_igual_a_do_kit_renderizada_por_navegador(app, fundo, opaca):
    imagem = _desenhar(600, 400, fundo=fundo, opaca=opaca)
    for (x, y), esperado in zip(_PONTOS, _NAVEGADOR[fundo, opaca], strict=True):
        obtido = _canais(imagem.pixelColor(x, y))
        assert max(abs(a - b) for a, b in zip(obtido, _canais(QColor(esperado)))) <= 6, ((x, y), obtido, esperado)


def test_opacidade_do_vidro_por_modo(app):
    ponto = (4, 300)
    assert _desenhar(600, 400).pixelColor(*ponto).alpha() == pytest.approx(153, abs=1)
    assert _desenhar(600, 400, opaca=True).pixelColor(*ponto).alpha() == 255
    assert _desenhar(600, 400).pixelColor(300, 200).alpha() == 0  # o interior é da janela, não da moldura


@pytest.mark.parametrize("densidade", [1.0, 1.25, 1.5, 1.75, 2.0])
@pytest.mark.parametrize("sobra", [0, 1, 2, 3])
def test_linhas_externas_nitidas_em_qualquer_escala(app, densidade, sobra):
    """Em escala fracionada a largura em pixels não é múltipla da lógica: a última linha não pode sumir."""
    w, h = 900 + sobra, 600 + sobra
    imagem = _desenhar(w, h, densidade)
    for x, y in ((w - 1, 300), (0, 300), (450, h - 1), (450, 0)):
        cor = imagem.pixelColor(x, y)
        assert cor.alpha() == pytest.approx(178, abs=1) and max(_canais(cor)) == 0, (x, y, cor.getRgb())
    grossura = int(densidade)
    for x, y in ((w - 1 - grossura, 300), (450, h - 1 - grossura)):
        assert min(_canais(imagem.pixelColor(x, y))) > 245, (x, y)


def test_cantos_arredondados_ou_retos(app):
    assert _desenhar(600, 400).pixelColor(0, 0).alpha() == 0
    assert _desenhar(600, 400, raio=0).pixelColor(0, 0).alpha() == pytest.approx(178, abs=1)
    maximizada = _desenhar(600, 400, com_borda=False, raio=0)
    assert maximizada.pixelColor(0, 0).alpha() > 150 and maximizada.pixelColor(0, 0).green() > 150  # vidro até a ponta


def test_sem_foco_so_os_realces_diminuem(app):
    ativa, inativa = _desenhar(600, 400), _desenhar(600, 400, ativa=False)
    assert ativa.pixelColor(200, 10) != inativa.pixelColor(200, 10)
    assert ativa.pixelColor(4, 300) == inativa.pixelColor(4, 300)
    assert ativa.pixelColor(300, 399) == inativa.pixelColor(300, 399)


@pytest.mark.parametrize("densidade", [1.0, 1.25, 2.0])
def test_titulo_legivel_sobre_qualquer_fundo(app, densidade):
    """O halo garante o contraste mesmo com a área de trabalho preta atrás do vidro."""
    fonte = QFont("Segoe UI")
    fonte.setPointSizeF(9.75)
    imagem = moldura.titulo_com_halo("AeroRAW Converter", fonte.toString(), densidade)
    vidro_escuro = _desenhar(600, 400, fundo="#000000").pixelColor(330, 12)  # o ponto mais escuro do cabeçalho
    quadro = QImage(imagem.size(), QImage.Format.Format_RGB32)
    quadro.fill(vidro_escuro)
    p = QPainter(quadro)
    p.drawImage(QRect(QPoint(0, 0), imagem.size()), imagem.toImage())
    p.end()
    margem = round(moldura.MARGEM_HALO * densidade)
    # fundo das letras: os pixels claros da faixa do texto (os escuros são as próprias letras)
    faixa = [quadro.pixelColor(x, y) for y in range(margem, quadro.height() - margem, 2)
             for x in range(margem, quadro.width() - margem, 2)]
    assert min(_canais(c)[1] for c in faixa) < 60, "as letras não foram desenhadas"
    um = round(densidade)
    vizinhos = [quadro.pixelColor(x, quadro.height() // 2) for x in (margem - um, quadro.width() - margem + um)]
    for cor in vizinhos:  # encostado na primeira e na última letra: onde o halo é mais fraco
        assert temas.contraste("#000000", cor.name()) >= 4.5, cor.name()


# ------------------------------------------------------------------ zonas e controles
def test_zonas_da_janela(janela):
    minimizar, maximizar, fechar = [b.geometry().center() for b in janela.controles]
    w, h = janela.width(), janela.height()
    for (x, y), esperado in {
        (2, 2): 13, (300, 2): 12, (w - 2, 2): 14, (2, 200): 10, (w - 2, 200): 11, (2, h - 2): 16, (300, h - 2): 15,
        (w - 2, h - 2): 17, (300, 18): 2, (18, 18): 3, (300, 200): 1, (LADO, TOPO): 1,
        minimizar.toTuple(): 1, maximizar.toTuple(): 9, fechar.toTuple(): 1,
    }.items():
        assert janela.zona(x, y) == esperado, (x, y)


def test_maximizada_sem_bordas_e_com_o_fechar_no_canto(janela):
    janela.controles[1].click()
    assert janela.isMaximized() and janela.controles[1].accessibleName() == "Restaurar"
    margens = janela.contentsMargins()
    assert (margens.left(), margens.right(), margens.bottom()) == (0, 0, 0)
    assert janela.controles[2].geometry().topRight() == janela.rect().topRight()
    assert janela.zona(0, 300) == 1 and janela.zona(300, 0) == 2  # nada de redimensionar
    assert not janela.grab().isNull()
    janela.controles[1].click()
    assert not janela.isMaximized() and janela.contentsMargins().left() == LADO
    assert janela.controles[1].accessibleName() == "Maximizar"


def test_controles_agem_e_ficam_fora_do_tab(janela):
    assert [b.accessibleName() for b in janela.controles] == ["Minimizar", "Maximizar", "Fechar"]
    assert all(b.focusPolicy() == Qt.FocusPolicy.NoFocus for b in janela.controles)
    QTest.mouseClick(janela.controles[0], Qt.MouseButton.LeftButton)
    assert janela.isMinimized()
    janela.showNormal()
    QTest.mouseClick(janela.controles[2], Qt.MouseButton.LeftButton)
    assert not janela.isVisible()


def test_brilho_do_controle_anima_e_para(janela, monkeypatch):
    monkeypatch.setattr(movimento, "reduzido", lambda: False)
    fechar = janela.controles[2]
    fechar.marcar(True, False)
    assert fechar._animacao is not None
    esperar(lambda: fechar.brilho == 1.0 and fechar._animacao is None, 5)
    monkeypatch.setattr(movimento, "reduzido", lambda: True)
    fechar.marcar(False, False)
    assert fechar.brilho == 0.0 and fechar._animacao is None


def _mensagem(codigo, w=0, lp=0) -> wintypes.MSG:
    return wintypes.MSG(None, codigo, w, lp, 0, wintypes.POINT(0, 0))


def test_maximizar_pelas_mensagens_do_windows(janela):
    """Para o Windows 11 mostrar o menu de encaixe, o botão é "nativo": não há eventos comuns de mouse."""
    sobre, apertar, soltar, sair = 0xA0, 0xA1, 0xA2, 0x2A2
    b = janela.controles[1]
    assert janela._responder(_mensagem(sobre, 9)) is None and b._sobre
    assert janela._responder(_mensagem(apertar, 9)) == 0 and b._apertado and not janela.isMaximized()
    assert janela._responder(_mensagem(sair)) is None and not b._apertado and not b._sobre
    janela._responder(_mensagem(soltar, 9))  # soltou sem ter apertado aqui
    assert not janela.isMaximized()
    janela._responder(_mensagem(apertar, 9))
    janela._responder(_mensagem(soltar, 9))
    assert janela.isMaximized()
    assert janela._responder(_mensagem(apertar, 2)) is None  # o título é com o Windows


def test_botao_direito_no_titulo_abre_o_menu_do_sistema(janela, monkeypatch):
    """Regressão: sem a barra nativa, o Windows não abre mais este menu sozinho."""
    pontos = []
    monkeypatch.setattr(janela, "_menu_do_sistema", lambda x, y: pontos.append((x, y)))
    onde = (120 << 16) | (-40 & 0xFFFF)  # monitor à esquerda do principal: x negativo
    assert janela._responder(_mensagem(0xA5, 2, onde)) == 0
    esperar(lambda: pontos == [(-40, 120)], 5)
    assert janela._responder(_mensagem(0xA5, 1, onde)) is None


def test_area_maximizada_desconta_a_borda_e_a_barra_oculta():
    r = wintypes.RECT(-10, -10, 1930, 1090)
    moldura._area_maximizada(r, 10, set())
    assert (r.left, r.top, r.right, r.bottom) == (0, 0, 1920, 1080)
    r = wintypes.RECT(-10, -10, 1930, 1090)
    moldura._area_maximizada(r, 10, {3})
    assert (r.left, r.top, r.right, r.bottom) == (0, 0, 1920, 1078)


def test_mudanca_so_no_interior_nao_redesenha_a_moldura(janela, monkeypatch):
    interior = QWidget(janela)
    interior.setGeometry(janela.contentsRect())
    interior.show()
    QTest.qWait(50)
    vezes = []
    monkeypatch.setattr(moldura, "pintar", lambda *a, **k: vezes.append(1))
    interior.update(QRect(20, 20, 100, 30))
    QTest.qWait(50)
    assert vezes == []
    janela.update()
    esperar(lambda: vezes == [1], 5)


# ------------------------------------------------------------------ modos de vidro
def test_modo_efetivo_e_motivos(permitido, monkeypatch):
    assert vidro.modo_efetivo(vidro.DESFOQUE, False) == (vidro.DESFOQUE, "")
    assert vidro.modo_efetivo(vidro.TRANSLUCIDO, False) == (vidro.TRANSLUCIDO, "")
    assert vidro.modo_efetivo(vidro.DESFOQUE, True) == (vidro.OPACO, vidro.MOTIVO_TEMA)
    for nome, valor, motivo in (("transparencia_ligada", False, vidro.MOTIVO_TRANSPARENCIA),
                                ("_economia_de_bateria", True, vidro.MOTIVO_BATERIA),
                                ("_sessao_remota", True, vidro.MOTIVO_REMOTO),
                                ("_alto_contraste", True, vidro.MOTIVO_CONTRASTE)):
        with monkeypatch.context() as m:
            m.setattr(vidro, nome, lambda v=valor: v)
            assert vidro.modo_efetivo(vidro.TRANSLUCIDO, False) == (vidro.OPACO, motivo)
            assert vidro.modo_efetivo(vidro.OPACO, False) == (vidro.OPACO, "")  # foi escolha: nada a explicar


def test_consultas_ao_windows_respondem(app, monkeypatch):
    for consulta in (vidro.transparencia_ligada, vidro._alto_contraste, vidro._sessao_remota,
                     vidro._economia_de_bateria):
        assert isinstance(consulta(), bool)
    vidro._ui_settings.cache_clear()
    monkeypatch.setattr(vidro, "_ui_settings", lambda: (_ for _ in ()).throw(OSError("sem a API")))
    assert vidro.transparencia_ligada() is True


def test_windows_que_recusa_o_desfoque_fica_translucido(janela, monkeypatch):
    monkeypatch.setattr(vidro, "desfocar_fundo", lambda _h, _ligar: False)
    janela._nativa = True
    janela.definir_vidro(vidro.DESFOQUE, False)
    janela._nativa = False
    assert janela.vidro_atual == vidro.TRANSLUCIDO and "desfoque" in janela.motivo_do_vidro


def test_aviso_do_windows_troca_para_opaco_e_volta(app, permitido, monkeypatch):
    j = JanelaPrincipal(settings.Configuracoes(vidro="translucido"))
    try:
        assert j.vidro_atual == "translucido" and j.seletor_vidro.currentData() == "translucido"
        with monkeypatch.context() as m:
            m.setattr(vidro, "transparencia_ligada", lambda: False)
            j._responder(_mensagem(0x1A))
            esperar(lambda: j.vidro_atual == "opaco", 5)
            assert j.seletor_vidro.currentData() == "opaco" and not j.seletor_vidro.isEnabled()
            assert "transparência" in j.seletor_vidro.toolTip() and "Vidro sem desfoque" in j.seletor_vidro.toolTip()
            assert j.config.vidro == "translucido"  # a escolha não é perdida
        j._responder(_mensagem(0x1A))
        esperar(lambda: j.vidro_atual == "translucido", 5)
        assert j.seletor_vidro.isEnabled() and j.seletor_vidro.currentData() == "translucido"
    finally:
        j.encerrar()
        j.deleteLater()


def test_escolha_do_vidro_e_gravada_e_o_simplificado_fica_opaco(app, permitido):
    j = JanelaPrincipal(settings.Configuracoes())
    assert j.vidro_atual == "desfoque"  # padrão escolhido pelo usuário
    j.seletor_vidro.setCurrentIndex(j.seletor_vidro.findData("translucido"))
    j.seletor_vidro.activated.emit(j.seletor_vidro.currentIndex())
    assert j.vidro_atual == "translucido"
    j.tema.amostras["simplificado"].click()
    assert j.vidro_atual == "opaco" and vidro.MOTIVO_TEMA in j.seletor_vidro.toolTip()
    assert j.close()
    assert settings.carregar().vidro == "translucido"
    j.deleteLater()


def test_modos_iguais_nas_configuracoes_e_na_moldura():
    assert settings.VIDROS == tuple(vidro.MODOS) and settings.Configuracoes().vidro == vidro.DESFOQUE


# ------------------------------------------------------------------ janela de verdade
_NATIVA = """
import ctypes, json, sys
from ctypes import wintypes as W
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from aeroraw.config import settings
from aeroraw.ui.aero import vidro
from aeroraw.ui.janela import JanelaPrincipal
app = QApplication([])
chamadas, permitir = [], vidro.permitir_transparencia
vidro.permitir_transparencia = lambda h: chamadas.append(permitir(h)) or chamadas[-1]
j = JanelaPrincipal(settings.Configuracoes(vidro="translucido"))
j.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
j.show()
app.processEvents()
h, u = int(j.winId()), ctypes.WinDLL("user32")
u.SendMessageW.argtypes = [W.HWND, W.UINT, ctypes.c_ssize_t, ctypes.c_ssize_t]
u.GetWindowLongW.argtypes = [W.HWND, ctypes.c_int]
janela, area = W.RECT(), W.RECT()
u.GetWindowRect(W.HWND(h), ctypes.byref(janela))
u.GetClientRect(W.HWND(h), ctypes.byref(area))
d = j.devicePixelRatioF()
def zona(x, y):
    return u.SendMessageW(h, 0x84, 0, ((int(janela.top + y * d) & 0xFFFF) << 16) | (int(janela.left + x * d) & 0xFFFF))
m = j.controles[1].geometry().center()
tamanho = [janela.right - janela.left, janela.bottom - janela.top]
print(json.dumps({"area_e_a_janela_inteira": [area.right, area.bottom] == tamanho,
    "estilo": u.GetWindowLongW(h, -16) & 0xFFFFFFFF, "extra": u.GetWindowLongW(h, -20) & 0xFFFFFFFF,
    "zonas": [zona(400, 18), zona(m.x(), m.y()), zona(2, 300), zona(400, 300)],
    "ao_criar": chamadas[:], "desfoque": vidro.desfocar_fundo(h, True), "desligar": vidro.desfocar_fundo(h, False),
    "no_fim": chamadas[:]}))
j.encerrar()
"""


def test_janela_nativa_continua_sendo_do_windows(tmp_path):
    """Num processo próprio, com o Windows de verdade (a janela é criada mas nunca aparece na tela)."""
    ambiente = {**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONPATH": str(RAIZ / "src"),
                "AERORAW_DADOS": str(tmp_path), "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-c", _NATIVA], env=ambiente, capture_output=True, text=True,
                       encoding="utf-8", timeout=120, cwd=Path(RAIZ))
    assert r.returncode == 0, r.stderr
    dados = json.loads(r.stdout.strip().splitlines()[-1])
    assert dados["area_e_a_janela_inteira"], "a barra de título nativa continua ocupando espaço"
    for nome, bit in {"legenda": 0xC00000, "menu do sistema": 0x80000, "redimensionar": 0x40000,
                      "minimizar": 0x20000, "maximizar": 0x10000}.items():
        assert dados["estilo"] & bit == bit, f"a janela perdeu o estilo nativo: {nome}"
    assert not dados["extra"] & 0x80000, "janela layered"
    assert dados["zonas"] == [2, 9, 10, 1]
    assert dados["desfoque"] and dados["desligar"]
    # Regressão: sem este pedido ao criar, e de novo ao desligar o desfoque, o vidro aparecia sobre PRETO
    assert dados["ao_criar"] == [True] and dados["no_fim"] == [True, True]


def test_raio_do_kit():
    assert RAIO == 6 and ctypes.sizeof(moldura._BarraDeTarefas) == 48
