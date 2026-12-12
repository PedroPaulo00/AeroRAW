"""Ícones pequenos: um dos quatro orbes do kit com o símbolo da ação (todos desenhados por código).

Cada ação tem sempre o mesmo material em todas as telas (mapeamento registrado em D-38):
Lima = converter/concluído; Safira = adicionar; Âmbar = cancelar/atenção; Obsidiana = utilidades.
"Erro" é uma placa vermelha de cantos arredondados, e não um orbe: o kit não tem orbe vermelho, e a
forma diferente ajuda quem não distingue as cores. No tema Simplificado os discos são chapados.
"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from .aero import botoes, marca, orbes, simbolos

MATERIAL = {
    "adicionar": orbes.SAFIRA, "foto": orbes.SAFIRA, "pasta": orbes.SAFIRA,
    "converter": orbes.LIMA, "ok": orbes.LIMA,
    "cancelar": orbes.AMBAR, "aviso": orbes.AMBAR,
    "remover": orbes.OBSIDIANA, "comparar": orbes.OBSIDIANA, "relatorio": orbes.OBSIDIANA,
    "historico": orbes.OBSIDIANA, "espera": orbes.OBSIDIANA, "menu": orbes.OBSIDIANA,
    "opcoes": orbes.OBSIDIANA, "lua": orbes.OBSIDIANA, "sol": orbes.OBSIDIANA, "sobre": orbes.SAFIRA,
    "pergunta": orbes.AMBAR, "analisar": orbes.OBSIDIANA, "avaliar": orbes.OBSIDIANA,
}
_VERMELHO = "#C0392B"
_TAMANHOS = (16, 20, 24, 32, 48, 64, 96)  # o ícone é desenhado em cada tamanho, não reduzido de um só


def _placa_de_erro(p: QPainter, lustro: bool) -> None:
    placa = QRectF(5, 5, 62, 62)
    if lustro:
        g = QLinearGradient(0, 5, 0, 67)
        for posicao, cor in ((0, "#F2A093"), (.49, "#D24A37"), (.51, "#A81E10"), (1, "#E0503A")):
            g.setColorAt(posicao, QColor(cor))
        p.setBrush(g)
    else:
        p.setBrush(QColor(_VERMELHO))
    p.setPen(QPen(QColor("#7A1409"), 2))
    p.drawRoundedRect(placa, 13, 13)


@lru_cache(maxsize=256)
def pixmap(nome: str, tamanho: int = 64, lustro: bool = True) -> QPixmap:
    """Ícone quadrado de ``tamanho`` pixels físicos. ``app`` é o logo (igual em todos os temas)."""
    imagem = QPixmap(tamanho, tamanho)
    imagem.fill(Qt.GlobalColor.transparent)
    p = QPainter(imagem)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if nome == "app":
        marca.desenhar(p, tamanho)
        p.end()
        return imagem
    p.save()
    p.scale(tamanho / orbes.D, tamanho / orbes.D)
    if nome == "erro":
        _placa_de_erro(p, lustro)
    elif lustro:
        orbes.desenhar(p, MATERIAL[nome], sombra=False)
    else:
        orbes.desenhar_chapado(p, MATERIAL[nome])
    p.restore()
    simbolos.desenhar_no_orbe(p, nome, tamanho)
    p.end()
    return imagem


def para_tela(nome: str, lado: int, densidade: float, lustro: bool | None = None) -> QPixmap:
    """Ícone de ``lado`` unidades, nítido na escala da tela. Sem ``lustro``, o do tema em uso."""
    if lustro is None:
        lustro = not QApplication.instance().property(botoes.PROPRIEDADE_CHAPADO)
    imagem = pixmap(nome, round(lado * densidade), lustro).copy()
    imagem.setDevicePixelRatio(densidade)
    return imagem


@lru_cache(maxsize=64)
def icone(nome: str, lustro: bool = True) -> QIcon:
    resultado = QIcon()
    for tamanho in _TAMANHOS:
        resultado.addPixmap(pixmap(nome, tamanho, lustro))
    return resultado
