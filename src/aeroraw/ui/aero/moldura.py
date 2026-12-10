"""Moldura Aero de uma janela de verdade (seção 4 do manual do kit; D-39).

``Moldura`` é herdada antes da classe do Qt (``class X(Moldura, QMainWindow)``). A janela continua
sendo uma janela comum do Windows, com todos os estilos nativos: só a área que o sistema reservava
para a barra de título passa a ser nossa (resposta a ``WM_NCCALCSIZE``), e nós dizemos ao sistema o
que há em cada ponto dela (``WM_NCHITTEST``). Assim mover, redimensionar, encaixar, o menu do sistema
(Alt+Espaço) e as animações continuam sendo feitos pelo Windows, e não imitados aqui.
``FramelessWindowHint`` é evitado de propósito: tira estilos nativos e torna a janela *layered*.

O vidro é pintado só na borda; o conteúdo fica por cima e é opaco. Todas as cores são fixas: o tema
muda apenas o interior. A borda de baixo pode ser mais alta e abrigar uma **doca** de vidro com os
controles principais (``definir_doca``), como a dos tocadores de mídia do Windows 7 (D-40).
"""
from __future__ import annotations

import ctypes
import math
from ctypes import wintypes
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QRegion,
    QTransform,
)
from PySide6.QtWidgets import QAbstractButton

from . import marca, movimento, vidro

# ------------------------------------------------------------------ medidas (unidades lógicas)
RAIO = 6
LADO = 8                    # linha escura 1, luz 1, vidro 4, aro claro 1, linha do conteúdo 1
ALTURA_TITULO = 34
TOPO = ALTURA_TITULO + 2    # mais a linha de fora e a do conteúdo
BOTAO, BOTAO_FECHAR, ALTURA_BOTAO = 29, 48, 21
LOGO = 20
_BORDA_PEGAVEL, _CANTO_PEGAVEL = LADO - 1, 16   # onde o ponteiro redimensiona
_DURACAO_BRILHO_MS = 100

_CIANO = "#00CCCC"
_OPACIDADE_DO_VIDRO = 0.60
_LINHA_DO_CONTEUDO = "#414242"  # preto a 70% sobre o interior claro do kit; opaca, não varia com o fundo
# Estrias do cabeçalho (seção 12): (cor, opacidade) e os intervalos, em % da linha do degradê a 54°.
_P, _A, _B = ("#000000", .13), ("#666666", .07), ("#AAAAAA", .07)
_C, _D, _E = ("#BBBBBB", .13), ("#AAAAAA", .13), ("#BBBBBB", .07)
_ESTRIAS = ((_P, 0, 4), (_A, 6, 6), (_P, 8, 10), (_P, 15, 16), (_B, 17, 18), (_P, 23, 24), (_C, 25, 26),
            (_P, 31, 33), (_P, 34, 34.5), (_C, 36, 40), (_P, 41, 41.5), (_C, 44, 45), (_C, 46, 47), (_P, 48, 49),
            (_P, 50, 50.5), (_P, 56, 56.5), (_C, 57, 63), (_P, 67, 69), (_C, 69.5, 70), (_P, 73.5, 74),
            (_C, 74.5, 79), (_P, 80, 84), (_D, 85, 86), (_P, 87, 87), (_E, 90, 90))

# ------------------------------------------------------------------ Windows
_WM_SIZE, _WM_SETTINGCHANGE, _WM_NCCALCSIZE, _WM_NCHITTEST = 0x0005, 0x001A, 0x0083, 0x0084
_WM_NCMOUSEMOVE, _WM_NCLBUTTONDOWN, _WM_NCLBUTTONUP, _WM_NCLBUTTONDBLCLK = 0x00A0, 0x00A1, 0x00A2, 0x00A3
_WM_NCRBUTTONUP, _WM_SYSCOMMAND, _WM_MOUSEMOVE, _WM_NCMOUSELEAVE = 0x00A5, 0x0112, 0x0200, 0x02A2
_WM_POWERBROADCAST, _WM_DWMCOMPOSITIONCHANGED, _WM_DWMCOLORIZATIONCOLORCHANGED = 0x0218, 0x031E, 0x0320
_PREFERENCIAS = {_WM_SETTINGCHANGE, _WM_POWERBROADCAST, _WM_DWMCOMPOSITIONCHANGED, _WM_DWMCOLORIZATIONCOLORCHANGED}
HTCLIENT, HTCAPTION, HTSYSMENU, HTMAXBUTTON = 1, 2, 3, 9
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = range(10, 18)
_SM_CXSIZEFRAME, _SM_CXPADDEDBORDER = 32, 92
_SWP_SO_A_MOLDURA = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # sem mover, redimensionar, reordenar nem ativar
_TME_LEAVE_NONCLIENT = 0x0002 | 0x0010
_SC_TAMANHO, _SC_MOVER, _SC_MINIMIZAR, _SC_MAXIMIZAR, _SC_FECHAR, _SC_RESTAURAR = (
    0xF000, 0xF010, 0xF020, 0xF030, 0xF060, 0xF120)
_MF_CINZA, _TPM_BOTAO_DIREITO_DEVOLVE = 0x1, 0x0002 | 0x0100
_ABM_GETSTATE, _ABM_GETAUTOHIDEBAREX, _ABS_AUTOHIDE = 0x4, 0xB, 0x1
_MONITOR_DEFAULTTONEAREST = 2


class _Rastreio(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("hwnd", wintypes.HWND),
                ("espera", wintypes.DWORD)]


class _Monitor(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("tela", wintypes.RECT), ("util", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


class _BarraDeTarefas(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hwnd", wintypes.HWND), ("mensagem", wintypes.UINT),
                ("borda", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]


@lru_cache(maxsize=1)
def _user32() -> ctypes.WinDLL:
    u = ctypes.WinDLL("user32")
    for nome, tipos in (("IsZoomed", [wintypes.HWND]), ("GetDpiForWindow", [wintypes.HWND]),
                        ("ClientToScreen", [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]),
                        ("GetClientRect", [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
                        ("TrackMouseEvent", [ctypes.POINTER(_Rastreio)]),
                        ("EnableMenuItem", [wintypes.HMENU, wintypes.UINT, wintypes.UINT]),
                        ("SetMenuDefaultItem", [wintypes.HMENU, wintypes.UINT, wintypes.UINT]),
                        ("TrackPopupMenu", [wintypes.HMENU, wintypes.UINT, *[ctypes.c_int] * 3, wintypes.HWND,
                                            ctypes.c_void_p]),
                        ("PostMessageW", [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
                        ("GetMonitorInfoW", [wintypes.HMONITOR, ctypes.POINTER(_Monitor)]),
                        ("SetWindowPos", [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT])):
        getattr(u, nome).argtypes = tipos
    u.GetSystemMenu.argtypes, u.GetSystemMenu.restype = [wintypes.HWND, wintypes.BOOL], wintypes.HMENU
    u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR
    return u


def _encaixada(hwnd: int) -> bool:
    """Presa a um lado da tela pelo encaixe do Windows (que então não arredonda os cantos)."""
    try:
        funcao = _user32().IsWindowArranged
    except AttributeError:  # só existe a partir do Windows 10 1903
        return False
    funcao.argtypes = [wintypes.HWND]
    return bool(funcao(hwnd))


def _bordas_de_barra_oculta(hwnd: int) -> set[int]:
    """Lados do monitor (0 esquerda, 1 cima, 2 direita, 3 baixo) com barra de tarefas que se oculta."""
    shell = ctypes.WinDLL("shell32").SHAppBarMessage
    shell.argtypes, shell.restype = [wintypes.DWORD, ctypes.POINTER(_BarraDeTarefas)], ctypes.c_size_t
    dados = _BarraDeTarefas(ctypes.sizeof(_BarraDeTarefas))
    if not shell(_ABM_GETSTATE, ctypes.byref(dados)) & _ABS_AUTOHIDE:
        return set()
    monitor = _Monitor(ctypes.sizeof(_Monitor))
    u = _user32()
    u.GetMonitorInfoW(u.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST), ctypes.byref(monitor))
    bordas = set()
    for borda in range(4):
        dados.borda, dados.rc = borda, monitor.tela
        if shell(_ABM_GETAUTOHIDEBAREX, ctypes.byref(dados)):
            bordas.add(borda)
    return bordas


def _area_maximizada(r: wintypes.RECT, espessura: int, ocultas: set[int]) -> None:
    """Desconta da janela maximizada a borda que o Windows deixa para fora da tela.

    Onde há uma barra de tarefas que se oculta, sobram 2 pixels: cobrindo a tela inteira, a janela
    impediria a barra de reaparecer quando o ponteiro encosta na borda.
    """
    r.left += espessura + (2 if 0 in ocultas else 0)
    r.top += espessura + (2 if 1 in ocultas else 0)
    r.right -= espessura + (2 if 2 in ocultas else 0)
    r.bottom -= espessura + (2 if 3 in ocultas else 0)


# ------------------------------------------------------------------ desenho
def _cor(nome: str, opacidade: float) -> QColor:
    c = QColor(nome)
    c.setAlphaF(opacidade)
    return c


def _linear(a: QPointF, b: QPointF, *paradas) -> QBrush:
    g = QLinearGradient(a, b)
    for posicao, cor in paradas:
        g.setColorAt(posicao, cor)
    return QBrush(g)


_LUZ_DA_DOCA = ((0, _cor("#FFFFFF", .62)), (.46, _cor("#FFFFFF", .26)), (.47, _cor("#003C50", .16)),
                (.75, _cor("#003C50", .04)), (1, _cor("#FFFFFF", .34)))


def _arredondado(r: QRectF, raio: float) -> QPainterPath:
    c = QPainterPath()
    c.addRoundedRect(r, max(0.0, raio), max(0.0, raio))
    return c


def _recuado(r: QRectF, n: float) -> QRectF:
    return r.adjusted(n, n, -n, -n)


def _aro(p: QPainter, r: QRectF, raio: float, u: float, cor: QColor) -> None:
    """Linha de ``u`` unidades por dentro de ``r``."""
    if raio > 0:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillPath(_arredondado(r, raio) - _arredondado(_recuado(r, u), raio - u), cor)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        return
    for lado in (QRectF(r.x(), r.y(), r.width(), u), QRectF(r.x(), r.bottom() - u, r.width(), u),
                 QRectF(r.x(), r.y() + u, u, r.height() - 2 * u),
                 QRectF(r.right() - u, r.y() + u, u, r.height() - 2 * u)):
        p.fillRect(lado, cor)


def _estrias(largura: float, altura: float) -> QBrush:
    """``linear-gradient(54deg, …)`` sobre a janela inteira (o "viewport" do original)."""
    angulo = math.radians(54)
    dx, dy = math.sin(angulo), -math.cos(angulo)
    meio = (largura * abs(dx) + altura * abs(dy)) / 2
    cx, cy = largura / 2, altura / 2
    paradas = []
    for (cor, opacidade), de, ate in _ESTRIAS:
        paradas.append((de / 100, _cor(cor, opacidade)))
        if ate != de:
            paradas.append((ate / 100, _cor(cor, opacidade)))
    return _linear(QPointF(cx - dx * meio, cy - dy * meio), QPointF(cx + dx * meio, cy + dy * meio), *paradas)


def pintar(p: QPainter, largura: float, altura: float, conteudo: QRectF, densidade: float = 1.0, *,
           opaca: bool = False, ativa: bool = True, raio: float = RAIO, com_borda: bool = True) -> None:
    """Pinta a moldura em volta de ``conteudo`` (que é coberto depois pelo interior da janela).

    ``com_borda=False`` é a janela maximizada: sem linhas externas nem cantos.
    """
    u = max(1, int(densidade)) / densidade  # "1 unidade" em pixels inteiros: linhas nítidas em qualquer escala
    fora = QRectF(0, 0, largura, altura)
    dentro = _recuado(fora, u) if com_borda else fora
    p.save()
    # Só a borda: uma unidade por baixo do conteúdo evita frestas quando a escala é fracionada
    doca = altura - conteudo.bottom() > 2 * LADO
    borda = QRegion(fora.toAlignedRect()) - QRegion(conteudo.toAlignedRect().adjusted(1, 1, -1, -1))
    if not com_borda:  # só o cabeçalho e, se houver, a doca
        partes = QRegion(QRectF(0, 0, largura, conteudo.y()).toAlignedRect())
        if doca:
            partes += QRegion(QRectF(0, conteudo.bottom(), largura, altura - conteudo.bottom()).toAlignedRect())
        borda &= partes
    p.setClipRegion(borda, Qt.ClipOperation.IntersectClip)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    # Grupo de vidro: as três camadas são compostas opacas e só depois o conjunto recebe a opacidade
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    p.fillRect(fora, QColor(_CIANO))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.fillRect(dentro, _linear(dentro.topLeft(), dentro.topRight(), (0, _cor("#FFFFFF", .40)),
                               (.5, _cor("#000000", .10)), (1, _cor("#FFFFFF", .20))))
    p.fillRect(dentro, _linear(dentro.topLeft(), dentro.bottomLeft(), (0, _cor("#FFFFFF", 0)),
                               (.20, _cor("#FFFFFF", 0)), (.40, _cor("#FFFFFF", .70)),
                               (.41, _cor("#FFFFFF", 0)), (1, _cor("#FFFFFF", 0))))
    if not opaca:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.fillRect(fora, QColor(0, 0, 0, round(255 * _OPACIDADE_DO_VIDRO)))

    # Cabeçalho: estrias e as duas luzes diagonais dos cantos. Sem foco, só estes realces diminuem
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    if not ativa:
        p.setOpacity(.5)
    titulo = QRectF(dentro.x(), dentro.y(), dentro.width(), ALTURA_TITULO)
    p.fillRect(titulo, _estrias(largura, altura))
    luz = ((0, _cor("#FFFFFF", .33)), (.70, _cor("#FFFFFF", .33)), (1, _cor("#FFFFFF", 0)))
    alcance = 100 / math.sqrt(2)  # 100 unidades na diagonal
    metade = min(150.0, titulo.width() / 2)
    for canto, sentido in ((titulo.topLeft(), 1), (titulo.topRight(), -1)):
        area = QRectF(canto.x() - (metade if sentido < 0 else 0), canto.y(), metade, titulo.height())
        p.fillRect(area, _linear(canto, canto + QPointF(sentido * alcance, alcance), *luz))
    if doca:
        # lâmina de vidro própria: cúpula clara em cima, corte na metade e luz que volta na base
        area = QRectF(dentro.x(), conteudo.bottom(), dentro.width(), dentro.bottom() - conteudo.bottom())
        p.fillRect(area, _linear(area.topLeft(), area.bottomLeft(), *_LUZ_DA_DOCA))
    p.setOpacity(1)

    if com_borda:
        # fora da curva não há vidro; na linha externa, só o preto a 70% sobre o que estiver atrás
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        _aro(p, fora, 0, u, QColor("#000000"))
        if raio > 0:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            tudo = QPainterPath()
            tudo.addRect(fora)
            p.fillPath(tudo - _arredondado(dentro, raio - u), QColor("#000000"))
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        _aro(p, fora, raio, u, _cor("#000000", .70))
        _aro(p, dentro, raio - u, u, _cor("#FFFFFF", .99))

    # Abertura do conteúdo: linha escura encostada nele e um aro claro por fora
    linha = conteudo.adjusted(-u, -u, u, u)
    if com_borda:
        _aro(p, linha, 0, u, QColor(_LINHA_DO_CONTEUDO))
        _aro(p, linha.adjusted(-u, -u, u, u), 0, u, _cor("#FFFFFF", .60))
    else:
        p.fillRect(QRectF(0, linha.y(), largura, u), QColor(_LINHA_DO_CONTEUDO))
        p.fillRect(QRectF(0, linha.y() - u, largura, u), _cor("#FFFFFF", .60))
        if doca:
            p.fillRect(QRectF(0, linha.bottom() - u, largura, u), QColor(_LINHA_DO_CONTEUDO))
            p.fillRect(QRectF(0, linha.bottom(), largura, u), _cor("#FFFFFF", .60))
    p.restore()


def _desfocar(mascara: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussiana separável (imagens pequenas: o título da janela)."""
    n = math.ceil(3 * sigma)
    nucleo = np.exp(-np.arange(-n, n + 1) ** 2 / (2 * sigma * sigma))
    nucleo /= nucleo.sum()
    for eixo in (0, 1):
        mascara = np.apply_along_axis(np.convolve, eixo, mascara, nucleo, "same")
    return mascara


def _imagem_branca(alfa: np.ndarray, cor: QColor, densidade: float) -> QPixmap:
    """Uma cor só com a transparência dada (0 a 1) por pixel."""
    alfa = np.clip(alfa, 0, 1)[..., None]
    bgra = np.array([cor.blueF(), cor.greenF(), cor.redF(), 1.0])
    dados = np.ascontiguousarray(np.rint(alfa * bgra * 255).astype(np.uint8))
    imagem = QImage(dados.data, dados.shape[1], dados.shape[0], 4 * dados.shape[1],
                    QImage.Format.Format_ARGB32_Premultiplied)
    resultado = QPixmap.fromImage(imagem.copy())
    resultado.setDevicePixelRatio(densidade)
    return resultado


MARGEM_HALO = 16


@lru_cache(maxsize=24)
def titulo_com_halo(texto: str, fonte: str, densidade: float) -> QPixmap:
    """Título preto sobre oito halos brancos (``text-shadow: 0 0 10px white`` × 8), com margem em volta.

    É o halo que garante a leitura sobre qualquer fundo que apareça através do vidro.
    """
    f = QFont()
    f.fromString(fonte)
    metrica = QFontMetricsF(f)
    largura = math.ceil((metrica.horizontalAdvance(texto) + 2 * MARGEM_HALO) * densidade)
    altura = math.ceil((metrica.height() + 2 * MARGEM_HALO) * densidade)
    imagem = QImage(largura, altura, QImage.Format.Format_ARGB32_Premultiplied)
    imagem.setDevicePixelRatio(densidade)
    imagem.fill(Qt.GlobalColor.transparent)
    p = QPainter(imagem)
    p.setFont(f)
    p.setPen(QColor("#000000"))
    p.drawText(QPointF(MARGEM_HALO, MARGEM_HALO + metrica.ascent()), texto)
    p.end()
    letras = np.frombuffer(imagem.constBits(), np.uint8).reshape(altura, largura, 4)[..., 3] / 255.0
    halo = 1 - (1 - _desfocar(letras, 5 * densidade)) ** 8
    resultado = _imagem_branca(halo, QColor("#FFFFFF"), densidade)
    p = QPainter(resultado)
    p.drawImage(QPointF(0, 0), imagem)
    p.end()
    return resultado


@lru_cache(maxsize=8)
def _brilho(largura: int, altura: int, cor: str, densidade: float) -> QPixmap:
    """``box-shadow: 0 0 7px 3px cor`` de um botão, com 14 unidades de margem."""
    sigma, margem, expansao = 3.5, 14, 3

    def perfil(tamanho: int) -> np.ndarray:
        x = (np.arange(math.ceil((tamanho + 2 * margem) * densidade)) + .5) / densidade - margem
        k = sigma * math.sqrt(2)
        return np.array([.5 * (math.erf((v + expansao) / k) - math.erf((v - tamanho - expansao) / k)) for v in x])

    return _imagem_branca(np.outer(perfil(altura), perfil(largura)), QColor(cor), densidade)


# ------------------------------------------------------------------ botões de controle
MINIMIZAR, MAXIMIZAR, FECHAR = "Minimizar", "Maximizar", "Fechar"
_MEIO = 10 / ALTURA_BOTAO  # a divisão das duas metades, na mesma linha de pixels do original
# (metade de cima, metade de baixo, luz que sobe da base)
_SOBRE = {False: ("#B6D9EE", "#1A6CA1", "#2ACEDA"), True: ("#FFBDB3", "#D40000", "#FF8A7A")}
_APERTADO = {False: ("#86A7BC", "#092747", "#0BFDFA"), True: ("#D45050", "#8B0000", None)}
_COR_DO_BRILHO = {False: "#5DC4F0", True: "#FF5030"}


class BotaoControle(QAbstractButton):
    """Minimizar, maximizar ou fechar. Fora da ordem do Tab, como nas janelas do Windows.

    O botão maximizar não recebe os eventos de mouse comuns: para o Windows 11 ele é o botão nativo
    (é o que faz aparecer o menu de encaixe), e a ``Moldura`` repassa o estado por ``marcar``.
    """

    def __init__(self, tipo: str, parent) -> None:
        super().__init__(parent)
        self.tipo = tipo
        self.setAccessibleName(tipo)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(BOTAO_FECHAR if tipo == FECHAR else BOTAO, ALTURA_BOTAO)
        self.restaurar = False
        self.reta = False             # janela maximizada: sem cantos
        self.primeiro = tipo == MINIMIZAR  # o da esquerda tem o canto arredondado
        self.brilho = 0.0
        self._sobre = self._apertado = False
        self._animacao: QVariantAnimation | None = None

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def marcar(self, sobre: bool, apertado: bool) -> None:
        if (sobre, apertado) == (self._sobre, self._apertado):
            return
        self._sobre, self._apertado = sobre, apertado
        self._acender(sobre and not apertado)

    def enterEvent(self, evento) -> None:  # noqa: N802
        super().enterEvent(evento)
        self.marcar(True, self.isDown())

    def leaveEvent(self, evento) -> None:  # noqa: N802
        super().leaveEvent(evento)
        self.marcar(False, False)

    def mousePressEvent(self, evento) -> None:  # noqa: N802
        super().mousePressEvent(evento)
        self.marcar(self._sobre, self.isDown())

    def mouseMoveEvent(self, evento) -> None:  # noqa: N802
        super().mouseMoveEvent(evento)
        self.marcar(self.rect().contains(evento.position().toPoint()), self.isDown())

    def mouseReleaseEvent(self, evento) -> None:  # noqa: N802
        self.marcar(self._sobre, False)
        super().mouseReleaseEvent(evento)  # pode fechar a janela: nada depois daqui

    def _acender(self, aceso: bool) -> None:
        alvo = 1.0 if aceso else 0.0
        if self._animacao is not None:
            self._animacao.stop()
            self._animacao = None
        if movimento.reduzido() or alvo == self.brilho:
            self._quadro(alvo)
            return
        self._animacao = QVariantAnimation(self)
        self._animacao.setDuration(_DURACAO_BRILHO_MS)
        self._animacao.setStartValue(self.brilho)
        self._animacao.setEndValue(alvo)
        self._animacao.valueChanged.connect(self._quadro)
        self._animacao.finished.connect(self._terminou)
        self._animacao.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)

    def _terminou(self) -> None:
        self._animacao = None

    def _quadro(self, valor: float) -> None:
        self.brilho = valor
        self.parentWidget().update(self.geometry().adjusted(-14, -14, 14, 14))

    def paintEvent(self, _evento) -> None:  # noqa: N802
        p = QPainter(self)
        ativa = self.window().isActiveWindow()
        fechar = self.tipo == FECHAR
        self.pintar(p, "apertado" if self._apertado and self._sobre else "sobre" if self._sobre else "repouso",
                    vermelho=fechar and (ativa or self._sobre))
        p.end()

    def pintar(self, p: QPainter, estado: str, vermelho: bool) -> None:
        r = QRectF(self.rect())
        densidade = self.devicePixelRatioF()
        u = max(1, int(densidade)) / densidade
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        raio = 0 if self.reta else 5  # só nos cantos de baixo do primeiro e do último
        forma = _com_cantos_embaixo(r, raio if self.primeiro else 0, raio if self.tipo == FECHAR else 0)
        cima, baixo = r.topLeft(), r.bottomLeft()
        simbolo, luz = QColor("#FFFFFF"), None
        if estado == "repouso" and vermelho:
            fundo = _linear(cima, baixo, (0, QColor("#E0A197")), (.25, QColor("#CF796A")), (_MEIO, QColor("#CF796A")),
                            (_MEIO + .001, QColor("#D54F36")), (1, QColor("#D54F36")))
        elif estado == "repouso":
            fundo = _linear(cima, baixo, (0, _cor("#FFFFFF", .50)), (.45, _cor("#FFFFFF", .30)),
                            (.50, _cor("#000000", .10)), (.75, _cor("#000000", .10)), (1, _cor("#FFFFFF", .50)))
            simbolo = _cor("#000000", .67)
        else:
            alto, fundo2, luz = (_SOBRE if estado == "sobre" else _APERTADO)[vermelho]
            fundo = _linear(cima, baixo, (0, QColor(alto)), (_MEIO, QColor(alto)), (_MEIO + .001, QColor(fundo2)),
                            (1, QColor(fundo2)))
        p.fillPath(forma, fundo)
        if luz:  # radial-gradient(circle at bottom, luz, transparent 65%)
            g = QRadialGradient(QPointF(r.center().x(), r.bottom()), math.hypot(r.width() / 2, r.height()))
            g.setColorAt(0, QColor(luz))
            g.setColorAt(.65, _cor(luz, 0))
            p.fillPath(forma, QBrush(g))
        if estado != "repouso":  # inset 0 0 0 1px branco
            p.setPen(QPen(_cor("#FFFFFF", .98), u))
            p.drawPath(_contraido(forma, r, u))
        elif self.tipo != FECHAR:
            p.fillRect(QRectF(r.right() - u, r.top(), u, r.height()), _cor("#000000", .30))
        self._simbolo(p, r.center(), simbolo, u)

    def _simbolo(self, p: QPainter, c: QPointF, cor: QColor, u: float) -> None:
        """Os três desenhos das janelas do Windows, nítidos em qualquer escala."""
        densidade = self.devicePixelRatioF()
        origem = self.mapTo(self.window(), QPointF(0, 0))

        def n(v: float, base: float) -> float:  # encosta na grade de pixels da tela
            return round((v + base) * densidade) / densidade - base

        p.setRenderHint(QPainter.RenderHint.Antialiasing, self.tipo == FECHAR)
        if self.tipo == FECHAR:
            p.setPen(QPen(cor, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for s in (1, -1):
                p.drawLine(c + QPointF(-4, -3.5 * s), c + QPointF(4, 3.5 * s))
            return
        x, y = n(c.x() - 4.5, origem.x()), n(c.y() - 4, origem.y())
        grosso = max(2, round(2 * densidade)) / densidade
        if self.tipo == MINIMIZAR:
            p.fillRect(QRectF(x, n(c.y() + 1, origem.y()), 9, grosso), cor)
        elif self.restaurar:
            frente, tras = QRectF(x, y + 3, 7, 6), QRectF(x + 3, y, 7, 6)
            p.fillRect(QRectF(tras.x(), tras.y(), tras.width(), grosso), cor)
            p.fillRect(QRectF(tras.right() - u, tras.y() + grosso, u, tras.height() - grosso), cor)
            p.fillRect(QRectF(frente.right() + u, tras.bottom() - u, tras.right() - frente.right() - 2 * u, u), cor)
            self._quadro_simbolo(p, frente, grosso, u, cor)
        else:
            self._quadro_simbolo(p, QRectF(x, y, 9, 8), grosso, u, cor)

    @staticmethod
    def _quadro_simbolo(p: QPainter, r: QRectF, topo: float, u: float, cor: QColor) -> None:
        for parte in (QRectF(r.x(), r.y(), r.width(), topo), QRectF(r.x(), r.bottom() - u, r.width(), u),
                      QRectF(r.x(), r.y() + topo, u, r.height() - topo - u),
                      QRectF(r.right() - u, r.y() + topo, u, r.height() - topo - u)):
            p.fillRect(parte, cor)


class BotaoDoLogo(QAbstractButton):
    """O logo da barra de título como botão de menu: uma placa clara sob o ponteiro e uma seta discreta."""

    LARGURA, ALTURA = 38, 26

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setFixedSize(self.LARGURA, self.ALTURA)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def paintEvent(self, _evento) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        placa = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        aberto = self.isDown() or self.isChecked()
        if aberto or self.underMouse() or self.hasFocus():
            p.setPen(QPen(_cor("#003C50", .75 if self.hasFocus() else .45), 1.5 if self.hasFocus() else 1))
            p.setBrush(_linear(placa.topLeft(), placa.bottomLeft(), (0, _cor("#FFFFFF", .85)),
                               (.49, _cor("#FFFFFF", .55)),
                               (.5, _cor("#9AD9E8" if aberto else "#FFFFFF", .55 if aberto else .30)),
                               (1, _cor("#FFFFFF", .70))))
            p.drawRoundedRect(placa, 4, 4)
        p.drawPixmap(QPointF(3, (self.ALTURA - LOGO) / 2), marca.pixmap(LOGO, self.devicePixelRatioF()))
        x, y = 3 + LOGO + 7, self.ALTURA / 2 + 2
        seta = QPainterPath(QPointF(x - 3.5, y - 2.5))
        seta.lineTo(x, y + 1.5)
        seta.lineTo(x + 3.5, y - 2.5)
        # contorno claro: a seta precisa ser lida sobre o que aparecer através do vidro
        for cor, grosso in ((_cor("#FFFFFF", .85), 4.0), (QColor("#0B2E3C"), 1.8)):
            p.setPen(QPen(cor, grosso, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(seta)
        p.end()


def _com_cantos_embaixo(r: QRectF, esquerdo: float, direito: float) -> QPainterPath:
    c = QPainterPath(r.topLeft())
    c.lineTo(r.topRight())
    c.lineTo(r.right(), r.bottom() - direito)
    if direito:
        c.arcTo(QRectF(r.right() - 2 * direito, r.bottom() - 2 * direito, 2 * direito, 2 * direito), 0, -90)
    c.lineTo(r.left() + esquerdo, r.bottom())
    if esquerdo:
        c.arcTo(QRectF(r.left(), r.bottom() - 2 * esquerdo, 2 * esquerdo, 2 * esquerdo), 270, -90)
    c.closeSubpath()
    return c


def _contraido(forma: QPainterPath, r: QRectF, u: float) -> QPainterPath:
    """A mesma forma meia linha para dentro, para o traço não sair dela."""
    t = QTransform()
    t.translate(r.center().x(), r.center().y())
    t.scale((r.width() - u) / r.width(), (r.height() - u) / r.height())
    t.translate(-r.center().x(), -r.center().y())
    return t.map(forma)


# ------------------------------------------------------------------ a janela
class Moldura:
    """Moldura Aero para uma janela do Qt. Chamar ``iniciar_moldura`` no construtor, antes de mostrar."""

    _nativa = False           # só depois de preparada (há mensagens do Windows antes disso)
    _arredondada = True
    vidro_escolhido = vidro_atual = vidro.OPACO
    motivo_do_vidro = ""
    _simplificado = False
    _desfocada = False
    _doca = None              # componente dentro do vidro de baixo
    altura_doca = 0           # da linha do conteúdo à borda da janela
    _redimensionavel = True
    botao_do_logo = None      # com menu, o logo vira botão (``definir_menu``)

    def iniciar_moldura(self, modo: str, simplificado: bool = False, botoes: tuple[str, ...] | None = None,
                        redimensionavel: bool = True) -> None:
        """``botoes``: quais controles a janela tem, da esquerda para a direita (o último é sempre o fechar)."""
        # Precisa vir antes de a janela nativa existir: dá a ela um canal de transparência. O modo
        # opaco também o usa (pintando tudo sem transparência), para trocar de modo com a janela aberta.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._redimensionavel = redimensionavel
        self.controles = [BotaoControle(t, self) for t in botoes or (MINIMIZAR, MAXIMIZAR, FECHAR)]
        self.controles[0].primeiro = True
        acoes = {MINIMIZAR: self.showMinimized, MAXIMIZAR: self.alternar_maximizada, FECHAR: self.close}
        for b in self.controles:
            b.clicked.connect(lambda _=False, acao=acoes[b.tipo]: acao())
        self.windowTitleChanged.connect(lambda _: self.update())
        self._ajustar_margens()
        self.definir_vidro(modo, simplificado)

    def _controle(self, tipo: str) -> BotaoControle | None:
        return next((b for b in self.controles if b.tipo == tipo), None)

    def definir_menu(self, abrir) -> BotaoDoLogo:
        """O logo da barra de título passa a chamar ``abrir``. O menu do sistema continua no botão direito."""
        self.botao_do_logo = BotaoDoLogo(self)
        self.botao_do_logo.clicked.connect(lambda _=False: abrir())
        self._posicionar_controles()
        self.botao_do_logo.show()
        return self.botao_do_logo

    def definir_doca(self, componente, altura: int) -> None:
        """Vidro de ``altura`` unidades embaixo do conteúdo, com ``componente`` dentro dele."""
        componente.setParent(self)
        self._doca, self.altura_doca = componente, altura
        self._ajustar_margens()
        componente.show()

    # ---------------------------------------------------------------- vidro
    def definir_vidro(self, modo: str, simplificado: bool) -> None:
        self.vidro_escolhido, self._simplificado = modo, simplificado
        self.reavaliar_vidro()

    def reavaliar_vidro(self) -> None:
        """Aplica o modo escolhido ou, se o Windows não permitir agora, o opaco."""
        antes = (self.vidro_atual, self.motivo_do_vidro)
        self.vidro_atual, self.motivo_do_vidro = vidro.modo_efetivo(self.vidro_escolhido, self._simplificado)
        desfocar = self.vidro_atual == vidro.DESFOQUE
        if self._nativa and desfocar != self._desfocada:
            aceito = vidro.desfocar_fundo(int(self.winId()), desfocar)
            self._desfocada = desfocar and aceito
            if desfocar and not aceito:
                self.vidro_atual, self.motivo_do_vidro = vidro.TRANSLUCIDO, "Este Windows não oferece o desfoque."
        if antes != (self.vidro_atual, self.motivo_do_vidro):
            self.update()
            self.vidro_mudou()

    def vidro_mudou(self) -> None:
        """Para a janela atualizar o seletor de modo."""

    # ---------------------------------------------------------------- geometria
    def alternar_maximizada(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _ajustar_margens(self) -> None:
        maximizada = self.isMaximized()
        lado = 0 if maximizada else LADO
        self.setContentsMargins(lado, TOPO - (1 if maximizada else 0), lado, max(lado, self.altura_doca))
        maximizar = self._controle(MAXIMIZAR)
        if maximizar is not None:
            maximizar.restaurar = maximizada
            maximizar.setAccessibleName("Restaurar" if maximizada else MAXIMIZAR)
        for b in self.controles:
            b.reta = maximizada
        self._posicionar_controles()
        self._posicionar_doca()
        self.update()

    def _posicionar_controles(self) -> None:
        # Maximizada, o botão fechar encosta no canto da tela: basta jogar o ponteiro lá
        maximizada = self.isMaximized()
        x = self.width() - (0 if maximizada else LADO)
        for b in reversed(self.controles):
            x -= b.width()
            b.move(x, 0 if maximizada else 1)
        if self.botao_do_logo is not None:
            logo = self._area_do_logo()
            self.botao_do_logo.move(round(logo.x()) - 3, round(logo.center().y() - BotaoDoLogo.ALTURA / 2))

    def _posicionar_doca(self) -> None:
        if self._doca is None:
            return
        lado = 0 if self.isMaximized() else LADO
        # duas unidades abaixo do conteúdo (a linha escura e a clara); a borda que redimensiona fica livre
        self._doca.setGeometry(lado, self.height() - self.altura_doca + 2, self.width() - 2 * lado,
                               self.altura_doca - 2 - lado)

    def _tamanho_exato(self) -> tuple[float, float]:
        """Em unidades lógicas, mas com o tamanho real em pixels: em escalas fracionadas o Qt arredonda
        ``width()``, e a linha da direita ou a de baixo cairia fora da janela."""
        if self._nativa:
            r = wintypes.RECT()
            _user32().GetClientRect(int(self.winId()), ctypes.byref(r))
            densidade = self.devicePixelRatioF()
            if r.right and r.bottom:
                return r.right / densidade, r.bottom / densidade
        return float(self.width()), float(self.height())

    def zona(self, x: float, y: float) -> int:
        """O que há no ponto (em unidades da janela), no vocabulário do ``WM_NCHITTEST``."""
        ponto = QPointF(x, y)
        for b in self.controles:
            if QRectF(b.geometry()).contains(ponto):
                return HTMAXBUTTON if b.tipo == MAXIMIZAR else HTCLIENT
        largura, altura = self.width(), self.height()
        if not self.isMaximized() and self._redimensionavel:
            perto, longe = _BORDA_PEGAVEL, _CANTO_PEGAVEL
            if x < perto or y < perto or x >= largura - perto or y >= altura - perto:
                esquerda, direita = x < longe, x >= largura - longe
                if y < longe and (esquerda or direita):
                    return HTTOPLEFT if esquerda else HTTOPRIGHT
                if y >= altura - longe and (esquerda or direita):
                    return HTBOTTOMLEFT if esquerda else HTBOTTOMRIGHT
                return HTLEFT if x < perto else HTRIGHT if x >= largura - perto else HTTOP if y < perto else HTBOTTOM
        if y < TOPO:
            if self.botao_do_logo is not None and QRectF(self.botao_do_logo.geometry()).contains(ponto):
                return HTCLIENT
            return HTSYSMENU if self._area_do_logo().contains(ponto) else HTCAPTION
        return HTCLIENT

    def _area_do_logo(self) -> QRectF:
        x = 4 if self.isMaximized() else LADO
        return QRectF(x, (TOPO - LOGO) / 2, LOGO, LOGO)

    # ---------------------------------------------------------------- eventos do Qt
    def event(self, evento) -> bool:
        resultado = super().event(evento)
        if evento.type() == QEvent.Type.WinIdChange and self.internalWinId() and hasattr(self, "controles"):
            self._preparar_nativa()
        return resultado

    def _preparar_nativa(self) -> None:
        if QGuiApplication.platformName() != "windows":
            return
        tamanho = self.size()
        hwnd = int(self.winId())
        self._nativa, self._desfocada = True, False
        self._arredondada = vidro.ajustar_contorno(hwnd)
        vidro.permitir_transparencia(hwnd)
        _user32().SetWindowPos(hwnd, None, 0, 0, 0, 0, _SWP_SO_A_MOLDURA)  # faz o Windows refazer a moldura
        self.resize(tamanho)  # o Qt criou a janela somando a borda nativa que acabou de sair
        self.reavaliar_vidro()

    def changeEvent(self, evento) -> None:  # noqa: N802
        super().changeEvent(evento)
        if not hasattr(self, "controles"):
            return
        if evento.type() == QEvent.Type.WindowStateChange:
            self._ajustar_margens()
        elif evento.type() == QEvent.Type.ActivationChange:
            self.reavaliar_vidro()  # a economia de bateria, por exemplo, nem sempre avisa
            self.update()

    def resizeEvent(self, evento) -> None:  # noqa: N802
        super().resizeEvent(evento)
        self._posicionar_controles()
        self._posicionar_doca()

    def paintEvent(self, evento) -> None:  # noqa: N802
        conteudo = self.contentsRect()
        if conteudo.contains(evento.rect()):
            return  # só o interior mudou (progresso, lista…): a moldura não é redesenhada
        largura, altura = self._tamanho_exato()
        maximizada, ativa = self.isMaximized(), self.isActiveWindow()
        densidade = self.devicePixelRatioF()
        reta = maximizada or not self._arredondada or (self._nativa and _encaixada(int(self.winId())))
        # As linhas de dentro seguem o interior como o Qt o desenha (em pixels inteiros); as de fora, a janela.
        # Em escala fracionada os dois podem diferir em 1 pixel, que fica no vidro e não vira fresta.
        bordas = [math.floor(v * densidade + .5) / densidade for v in (
            conteudo.x(), conteudo.y(), conteudo.x() + conteudo.width(), conteudo.y() + conteudo.height())]
        p = QPainter(self)
        if maximizada:
            # aqui não há vidro ao lado (nem embaixo, sem doca): o pixel que sobrar recebe a cor do interior
            p.fillRect(QRectF(0, TOPO, largura, altura - TOPO - self.altura_doca), self.palette().window())
        pintar(p, largura, altura, QRectF(QPointF(*bordas[:2]), QPointF(*bordas[2:])), densidade,
               opaca=self.vidro_atual == vidro.OPACO, ativa=ativa, raio=0 if reta else RAIO,
               com_borda=not maximizada)
        self._pintar_titulo(p, densidade)
        self._pintar_fundo_dos_controles(p, densidade)
        p.end()

    def _pintar_titulo(self, p: QPainter, densidade: float) -> None:
        area = self._area_do_logo()
        if self.botao_do_logo is None:
            p.drawPixmap(area.topLeft(), marca.pixmap(LOGO, densidade))
            x = area.right() + 7
        else:  # o botão desenha o logo
            x = self.botao_do_logo.geometry().right() + 7
        limite = self.controles[0].x() - 12 - x
        texto = self.fontMetrics().elidedText(self.windowTitle(), Qt.TextElideMode.ElideRight, int(max(0, limite)))
        if texto:
            imagem = titulo_com_halo(texto, self.font().toString(), densidade)
            alto = imagem.height() / densidade
            y = round((TOPO / 2 - alto / 2) * densidade) / densidade
            p.drawPixmap(QPointF(x - MARGEM_HALO, y), imagem)

    def _pintar_fundo_dos_controles(self, p: QPainter, densidade: float) -> None:
        primeiro, ultimo = self.controles[0].geometry(), self.controles[-1].geometry()
        u = max(1, int(densidade)) / densidade
        grupo = QRectF(QRect(primeiro.topLeft(), ultimo.bottomRight()))
        raio = 0 if self.controles[0].reta else 5

        def forma(n: float) -> QPainterPath:
            """O grupo com ``n`` unidades a mais dos lados e embaixo, sem cantos em cima."""
            r = grupo.adjusted(-n, -20, n, n)
            return _arredondado(r, raio + n if raio else 0)

        p.save()
        p.setClipRect(QRectF(0, grupo.y(), self.width(), TOPO), Qt.ClipOperation.IntersectClip)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillPath(forma(0), _cor("#FFFFFF", .20))
        p.fillPath(forma(u) - forma(0), _cor("#000000", .30))
        p.fillPath(forma(2 * u) - forma(u), _cor("#FFFFFF", .98))
        for b in self.controles:
            if b.brilho > 0:
                p.setOpacity(b.brilho)
                p.drawPixmap(QPointF(b.x() - 14, b.y() - 14),
                             _brilho(b.width(), b.height(), _COR_DO_BRILHO[b.tipo == FECHAR], densidade))
        p.restore()

    # ---------------------------------------------------------------- mensagens do Windows
    def nativeEvent(self, _tipo, mensagem):  # noqa: N802
        if self._nativa:
            msg = wintypes.MSG.from_address(int(mensagem))
            resposta = self._responder(msg)
            if resposta is not None:
                return True, resposta
        return False, 0

    def _responder(self, msg: wintypes.MSG) -> int | None:
        """Resposta ao Windows, ou ``None`` para deixar o tratamento normal."""
        codigo = msg.message
        if codigo == _WM_NCCALCSIZE:
            u = _user32()
            if u.IsZoomed(msg.hWnd):
                dpi = u.GetDpiForWindow(msg.hWnd)
                espessura = (u.GetSystemMetricsForDpi(_SM_CXSIZEFRAME, dpi)
                             + u.GetSystemMetricsForDpi(_SM_CXPADDEDBORDER, dpi))
                # a área proposta é o primeiro RECT nas duas formas da mensagem
                _area_maximizada(wintypes.RECT.from_address(msg.lParam), espessura, _bordas_de_barra_oculta(msg.hWnd))
            return 0  # toda a janela é área nossa: sem barra nem bordas nativas
        if codigo == _WM_NCHITTEST:
            origem = wintypes.POINT(0, 0)  # canto da área da janela, em pixels da tela
            _user32().ClientToScreen(msg.hWnd, ctypes.byref(origem))
            densidade = self.devicePixelRatioF()
            # c_short: em monitores à esquerda ou acima do principal as coordenadas são negativas
            x = ctypes.c_short(msg.lParam & 0xFFFF).value - origem.x
            y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value - origem.y
            return self.zona((x + .5) / densidade, (y + .5) / densidade)
        if codigo == _WM_NCLBUTTONDBLCLK and msg.wParam == HTCAPTION and self._controle(MAXIMIZAR) is None:
            return 0  # sem o botão, o título também não maximiza
        if codigo in (_WM_NCMOUSEMOVE, _WM_MOUSEMOVE, _WM_NCMOUSELEAVE, _WM_NCLBUTTONDOWN, _WM_NCLBUTTONDBLCLK,
                      _WM_NCLBUTTONUP):
            return self._mouse_no_maximizar(msg)
        if codigo == _WM_NCRBUTTONUP and msg.wParam in (HTCAPTION, HTSYSMENU):
            # fora daqui: o menu tem um laço de mensagens próprio
            QTimer.singleShot(0, self, lambda onde=msg.lParam: self._menu_do_sistema(
                ctypes.c_short(onde & 0xFFFF).value, ctypes.c_short((onde >> 16) & 0xFFFF).value))
            return 0
        if codigo == _WM_SIZE:
            # 1 pixel a mais pode não mudar o tamanho lógico, e aí o Qt não redesenharia as linhas externas
            QTimer.singleShot(0, self, self.update)
        if codigo in _PREFERENCIAS:
            QTimer.singleShot(0, self, self.reavaliar_vidro)
        return None

    def _menu_do_sistema(self, x: int, y: int) -> None:
        """Restaurar, Mover, Fechar…: o menu do próprio Windows, no ponto da tela (em pixels).

        Com a barra nativa, quem o abre no botão direito é o Windows; sem ela, ele não reconhece o título.
        """
        u, hwnd = _user32(), int(self.winId())
        menu, maximizada = u.GetSystemMenu(hwnd, False), self.isMaximized()
        for comando, vale in ((_SC_RESTAURAR, maximizada), (_SC_MOVER, not maximizada),
                              (_SC_TAMANHO, not maximizada and self._redimensionavel),
                              (_SC_MINIMIZAR, self._controle(MINIMIZAR) is not None),
                              (_SC_MAXIMIZAR, not maximizada and self._controle(MAXIMIZAR) is not None),
                              (_SC_FECHAR, True)):
            u.EnableMenuItem(menu, comando, 0 if vale else _MF_CINZA)
        u.SetMenuDefaultItem(menu, _SC_FECHAR, 0)
        comando = u.TrackPopupMenu(menu, _TPM_BOTAO_DIREITO_DEVOLVE, x, y, 0, hwnd, None)
        if comando:
            u.PostMessageW(hwnd, _WM_SYSCOMMAND, comando, 0)

    def _mouse_no_maximizar(self, msg: wintypes.MSG) -> int | None:
        """O botão maximizar é "nativo" (HTMAXBUTTON): o Windows manda mensagens em vez de eventos."""
        botao = self._controle(MAXIMIZAR)
        if botao is None:
            return None
        nele = msg.message not in (_WM_MOUSEMOVE, _WM_NCMOUSELEAVE) and msg.wParam == HTMAXBUTTON
        if not nele:
            botao.marcar(False, False)
            return None
        if msg.message == _WM_NCMOUSEMOVE:
            if not botao._sobre:  # pede para ser avisado quando o ponteiro sair
                pedido = _Rastreio(ctypes.sizeof(_Rastreio), _TME_LEAVE_NONCLIENT, msg.hWnd, 0)
                _user32().TrackMouseEvent(ctypes.byref(pedido))
            botao.marcar(True, botao._apertado)
            return None
        apertado = botao._apertado
        botao.marcar(True, msg.message != _WM_NCLBUTTONUP)
        if msg.message == _WM_NCLBUTTONUP and apertado:
            botao.click()
        return 0  # sem isto o Windows desenharia o botão antigo dele por cima
