"""Os quatro orbes aprovados do Aero UI Kit (seção 5 do manual), desenhados com o QPainter.

As receitas do kit são CSS num disco de 72 unidades; aqui as mesmas medidas são desenhadas num
sistema de coordenadas de 72×72 e escaladas. Equivalências que não são óbvias:

- ``box-shadow`` com desfoque B equivale a um gaussiano de desvio B/2. Num disco, o resultado só
  depende da distância ao centro: vira um degradê radial com o perfil da função erro (``_perfil``),
  sem nenhum filtro de desfoque em tempo de execução;
- ``radial-gradient(ellipse at 50% Y%)`` vai até o canto mais distante: raios = os do lado mais
  distante × √2;
- reflexos são retângulos com raios elípticos diferentes em cima e embaixo (``_cupula``).

O disco pronto fica em memória como imagem (``pixmap``): pintar um botão é copiar uma imagem.
Teste e galeria comparam o resultado com a receita original renderizada por um navegador.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

SAFIRA, LIMA, AMBAR, OBSIDIANA = "safira", "lima", "ambar", "obsidiana"
MATERIAIS = (SAFIRA, LIMA, AMBAR, OBSIDIANA)
D = 72.0                # diâmetro de referência do kit
# Versão sem degradê do tema Simplificado: um tom de cada material com contraste >= 4,5 para o símbolo branco
CHAPADA = {SAFIRA: "#1268B0", LIMA: "#3F7F0A", AMBAR: "#B4550A", OBSIDIANA: "#2C4A63"}
MARGEM = 18.0           # espaço em volta do disco para sombra e halo (mesma unidade do D)


def _cor(hexa: str, alfa: float = 1.0) -> QColor:
    c = QColor(hexa)
    c.setAlphaF(alfa)
    return c


def _vertical(y0: float, y1: float, *paradas: tuple[float, QColor]) -> QLinearGradient:
    g = QLinearGradient(0, y0, 0, y1)
    for posicao, cor in paradas:
        g.setColorAt(posicao, cor)
    return g


def _perfil(p: QPainter, centro: QPointF, raio: float, desfoque: float, cor: QColor, interno: bool = False) -> None:
    """Sombra de um disco desfocado: externa (dentro = cheia) ou interna (fora = cheia)."""
    sigma = desfoque / 2
    alcance = raio + 3 * sigma
    g = QRadialGradient(centro, alcance)
    passos = 24
    for i in range(passos + 1):
        # metade das paradas no disco e metade na transição, onde a curva muda depressa
        inicio = max(0.0, raio - 3 * sigma)
        r = inicio + (alcance - inicio) * i / passos
        cobertura = 0.5 * math.erfc((r - raio) / (sigma * math.sqrt(2)))
        c = QColor(cor)
        c.setAlphaF(cor.alphaF() * (1 - cobertura if interno else cobertura))
        g.setColorAt(min(1.0, r / alcance), c)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    if interno:
        p.drawEllipse(QRectF(0, 0, D, D))
    else:
        p.drawEllipse(centro, alcance, alcance)


def _luz(p: QPainter, area: QRectF, y: float, cor: QColor, ate: float) -> None:
    """``radial-gradient(ellipse at 50% y, cor, transparent ate)`` sobre a área, recortado no disco."""
    cx, cy = area.center().x(), area.top() + y * area.height()
    rx = area.width() / 2 * math.sqrt(2)
    ry = max(cy - area.top(), area.bottom() - cy) * math.sqrt(2)
    g = QRadialGradient(0, 0, 1)
    g.setColorAt(0, cor)
    g.setColorAt(ate, _cor(cor.name(), 0))
    p.save()
    p.setClipPath(_elipse(area))
    p.translate(cx, cy)
    p.scale(rx, ry)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawRect(QRectF(-2, -2, 4, 4))
    p.restore()


def _elipse(r: QRectF) -> QPainterPath:
    caminho = QPainterPath()
    caminho.addEllipse(r)
    return caminho


def _cupula(r: QRectF, cima: float, baixo: float) -> QPainterPath:
    """Retângulo com ``border-radius: cima% cima% baixo% baixo%`` (raios elípticos)."""
    cx, cy, bx, by = (r.width() * cima, r.height() * cima, r.width() * baixo, r.height() * baixo)
    c = QPainterPath()
    c.moveTo(r.left(), r.top() + cy)
    c.arcTo(QRectF(r.left(), r.top(), 2 * cx, 2 * cy), 180, -90)
    c.lineTo(r.right() - cx, r.top())
    c.arcTo(QRectF(r.right() - 2 * cx, r.top(), 2 * cx, 2 * cy), 90, -90)
    c.lineTo(r.right(), r.bottom() - by)
    c.arcTo(QRectF(r.right() - 2 * bx, r.bottom() - 2 * by, 2 * bx, 2 * by), 0, -90)
    c.lineTo(r.left() + bx, r.bottom())
    c.arcTo(QRectF(r.left(), r.bottom() - 2 * by, 2 * bx, 2 * by), 270, -90)
    c.closeSubpath()
    return c


def _aro(p: QPainter, inicio: float, largura: float, cor: QColor) -> None:
    """Aro de ``largura`` unidades a partir de ``inicio`` para dentro da borda do disco."""
    m = inicio + largura / 2
    p.setPen(QPen(cor, largura))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(m, m, D - 2 * m, D - 2 * m))


def _reflexo(p: QPainter, r: QRectF, cima: float, baixo: float, a0: QColor, a1: QColor, giro: float = 0) -> None:
    p.save()
    p.translate(r.center())
    p.rotate(giro)
    p.translate(-r.center())
    p.fillPath(_cupula(r, cima, baixo), _vertical(r.top(), r.bottom(), (0, a0), (1, a1)))
    p.restore()


def desenhar(p: QPainter, material: str, sombra: bool = True) -> None:
    """Desenha o orbe no quadrado (0, 0, 72, 72) do sistema de coordenadas atual."""
    disco, dentro, centro = QRectF(0, 0, D, D), QRectF(1, 1, D - 2, D - 2), QPointF(D / 2, D / 2)
    raio, branco = D / 2, "#FFFFFF"
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    halo, escura = {
        SAFIRA: (("#45CFFF", 0x55 / 255, 15), 0x77 / 255), LIMA: (("#7EFF27", 0x26 / 255, 18), 0x88 / 255),
        AMBAR: (("#FFAA28", 0x26 / 255, 15), 0x77 / 255), OBSIDIANA: (None, 0x88 / 255)}[material]
    if sombra:
        if halo is not None:
            _perfil(p, centro, raio, halo[2], _cor(halo[0], halo[1]))
        _perfil(p, centro + QPointF(0, 5), raio, 12, _cor("#000000", escura))

    paradas, luz = {
        SAFIRA: (((0, "#71CFFF"), (.48, "#1681D8"), (.51, "#004391"), (1, "#0071BF")), (1.05, "#86FFFF", .52)),
        LIMA: (((0, "#96DD30"), (.50, "#458E08"), (.51, "#174C00"), (1, "#6BB913")), (1.10, "#DBFF31", .60)),
        AMBAR: (((0, "#FFC94F"), (.48, "#E37E0C"), (.51, "#A63B02"), (1, "#ED9309")), (1.08, "#FFF36A", .55)),
        OBSIDIANA: (((0, "#486A8A"), (.48, "#172E4C"), (.51, "#061120"), (1, "#154B6B")), (1.15, "#45E5FF", .55)),
    }[material]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_vertical(1, D - 1, *((pos, QColor(c)) for pos, c in paradas)))
    p.drawEllipse(disco)
    _luz(p, dentro, luz[0], QColor(luz[1]), luz[2])

    # sombras internas e reflexos (a primeira sombra da receita fica por cima das outras)
    if material == SAFIRA:
        _perfil(p, centro + QPointF(0, -5), raio - 1, 10, _cor("#003568"), interno=True)
        _aro(p, 1, 2, _cor("#003F74", 0x80 / 255))
        _reflexo(p, QRectF(8, 5, 56, 32), .50, .42, _cor(branco, 0xF0 / 255), _cor(branco, 0x12 / 255))
        _aro(p, 0, 1, QColor("#9CE8FF"))
    elif material == LIMA:
        _aro(p, 1, 2, _cor("#E4FFB8", 0x44 / 255))
        _reflexo(p, QRectF(9, 6, 54, 28), .50, .40, _cor(branco, 0xE8 / 255), _cor(branco, 0x15 / 255), giro=-8)
        _luz(p, QRectF(15, 55, 42, 11), .5, _cor("#E5FF8F", 0xAA / 255), 1.0)
        _aro(p, 0, 1, QColor("#D0FFAC"))
    elif material == AMBAR:
        _perfil(p, centro + QPointF(0, -3), raio - 1, 8, _cor("#A64A0B"), interno=True)
        _aro(p, 1, 2, _cor("#814609", 0x55 / 255))
        _reflexo(p, QRectF(11, 6, 50, 29), .50, .35, _cor(branco, 0xE6 / 255), _cor(branco, 0x20 / 255))
        _aro(p, 0, 1, QColor("#FFDEA0"))
    else:
        _aro(p, 1, 4, _cor("#000000", 0x99 / 255))
        _aro(p, 1, 3, _cor("#B0D7E3", 0x66 / 255))
        _reflexo(p, QRectF(11, 8, 50, 26), .50, .35, _cor("#E8F9FF", 0xCF / 255), _cor(branco, 0x08 / 255))
        # ``border-bottom`` de 1 num círculo: crescente entre o círculo e a elipse 1 unidade mais baixa
        lua = _elipse(QRectF(6, 6, 60, 60)).subtracted(_elipse(QRectF(6, 6, 60, 59)))
        p.fillPath(lua, _cor("#A1EFFF", 0x99 / 255))
        _aro(p, 0, 1, QColor("#BDEDFF"))


def desenhar_chapado(p: QPainter, material: str) -> None:
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(CHAPADA[material]))
    p.drawEllipse(QRectF(1, 1, D - 2, D - 2))


@lru_cache(maxsize=64)
def pixmap(material: str, diametro: float, densidade: float = 1.0, chapado: bool = False) -> QPixmap:
    """Disco com sombra, pronto para copiar. O lado é ``diametro × (1 + 2·MARGEM/D)``.

    ``densidade`` é a escala da tela (1,25 a 125%): a imagem nasce no tamanho físico, sem borrar.
    """
    k = diametro / D
    lado = math.ceil((D + 2 * MARGEM) * k * densidade)
    imagem = QPixmap(lado, lado)
    imagem.fill(Qt.GlobalColor.transparent)
    p = QPainter(imagem)
    p.scale(k * densidade, k * densidade)
    p.translate(MARGEM, MARGEM)
    desenhar_chapado(p, material) if chapado else desenhar(p, material)
    p.end()
    imagem.setDevicePixelRatio(densidade)
    return imagem
