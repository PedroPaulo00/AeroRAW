"""Temas: Aero claro, Aero escuro e Simplificado (D-30, revisto em D-38).

As cores estão em ``aero/tokens`` e a folha de estilo em ``aero/folha``; aqui ficam a escolha do tema
e a aplicação ao programa. O tema muda só o interior da janela. O Simplificado usa as mesmas peças
com cores chapadas (sem degradê e quase sem curvas) para computadores modestos.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from .aero import botoes, folha, tokens
from .aero.tokens import PARES_DE_CONTRASTE, PARES_DE_FOCO

__all__ = ["TEMAS", "Tema", "PARES_DE_CONTRASTE", "PARES_DE_FOCO", "folha_de_estilo", "aplicar_tema", "contraste"]


@dataclass(frozen=True)
class Tema:
    chave: str
    nome: str
    lustro: bool            # gradientes e ícones com brilho
    cores: dict[str, str]


TEMAS: dict[str, Tema] = {
    "aero_claro": Tema("aero_claro", "Aero claro", True, tokens.CLARO),
    "aero_escuro": Tema("aero_escuro", "Aero escuro", True, tokens.ESCURO),
    "simplificado": Tema("simplificado", "Simplificado", False, tokens.SIMPLES),
}


def folha_de_estilo(chave: str) -> str:
    tema = TEMAS[chave]
    return folha.montar(tema.cores, escuro=tema.chave == "aero_escuro", suave=tema.lustro)


def aplicar_tema(app: QApplication, chave: str) -> None:
    """Cores, fonte e folha de estilo do programa.

    Chamar pela primeira vez ANTES de criar janelas: a fonte só chega aos componentes criados
    depois dela (medido: os anteriores ficam na "MS Shell Dlg" 7,5). Trocar de tema com a janela
    aberta funciona, porque a fonte é a mesma em todos.
    """
    c = TEMAS[chave].cores
    tokens.usar(c)
    app.setStyle("Fusion")  # base uniforme para o QSS em qualquer versão do Windows
    paleta = QPalette()
    papeis = QPalette.ColorRole
    for papel, cor in (
        (papeis.Window, c["fundo1"]), (papeis.WindowText, c["texto"]), (papeis.Base, c["superficie"]),
        (papeis.AlternateBase, c["lateral"]), (papeis.Text, c["texto"]), (papeis.Button, c["botao2"]),
        (papeis.ButtonText, c["botao_texto"]), (papeis.Highlight, c["destaque"]),
        (papeis.HighlightedText, c["destaque_texto"]), (papeis.ToolTipBase, c["superficie"]),
        (papeis.ToolTipText, c["texto"]), (papeis.PlaceholderText, c["marcador"]), (papeis.Link, c["destaque"]),
    ):
        paleta.setColor(papel, QColor(cor))
    for papel in (papeis.WindowText, papeis.Text, papeis.ButtonText):
        paleta.setColor(QPalette.ColorGroup.Disabled, papel, QColor(c["desativado"]))
    app.setPalette(paleta)
    fonte = QFont(tokens.FONTE)
    fonte.setPointSizeF(tokens.FONTE_CORPO_PT)
    if app.font() != fonte:
        app.setFont(fonte)
    app.setProperty(botoes.PROPRIEDADE_CHAPADO, not TEMAS[chave].lustro)
    app.setStyleSheet(folha_de_estilo(chave))


def contraste(cor_a: str, cor_b: str) -> float:
    """Razão de contraste WCAG entre duas cores #RRGGBB."""
    def luminancia(cor: str) -> float:
        c = QColor(cor)
        canais = (c.redF(), c.greenF(), c.blueF())
        lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in canais]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    a, b = sorted((luminancia(cor_a), luminancia(cor_b)), reverse=True)
    return (a + 0.05) / (b + 0.05)
