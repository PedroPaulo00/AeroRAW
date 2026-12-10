"""Folha de estilo (QSS) dos componentes convencionais, montada a partir dos ``tokens``.

Só degradês e bordas: o QSS não tem sombras nem halos. A cavidade dos campos é a primeira parada do
degradê, e o halo de foco do kit vira uma borda de 2 unidades na cor de destaque (que o manual
também pede). Duas regras que vieram de medição:

- ênfase é sempre peso 600: com 700, o Qt escolhe a Segoe UI Black no Windows 11;
- listas, tabelas, menus e dicas recebem a fonte aqui, porque o Windows dá a eles uma fonte própria
  (a dos ícones, que o usuário pode trocar) e o Qt ignora a do programa.

Propriedades dinâmicas aceitas: ``fraco``, ``secao``, ``situacao`` (ok, erro, aviso), ``titulo`` e
``invalido``.
"""
from __future__ import annotations

from pathlib import Path
from string import Template

from . import tokens

_IMAGENS = Path(__file__).parent.parent / "imagens_qss"

_QSS = Template("""
QWidget { color: $texto; }
QAbstractItemView, QHeaderView, QMenu, QToolTip, QMessageBox { font-family: "$fonte"; font-size: ${fonte_pt}pt; }
QWidget#fundo, QMessageBox {
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $fundo1, stop:1 $fundo2); }
QFrame#cabecalho { border: none; border-bottom: 1px solid $divisor;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $barra1, stop:1 $barra2); }
QFrame#rodape { border: none; border-top: 1px solid $divisor;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $barra2, stop:1 $barra1); }
QFrame#miolo { border: 1px solid $borda; border-radius: ${raio}px; background: $superficie; }
QFrame#risco { border: none; background: $divisor; margin: 2px 0; }
QFrame#divisor { border: none; background: $divisor; margin: 10px 0; }
QFrame#mostrador { border: 1px solid $borda; border-radius: ${raio_mostrador}px;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $barra2, stop:0.25 $superficie, stop:1 $superficie); }
QFrame#painel { background: $superficie; border: 1px solid $borda; border-radius: ${raio}px; }
QScrollArea, QScrollArea > QWidget > QWidget#rolagem { background: transparent; border: none; }
QSplitter::handle { background: transparent; }

QLabel { background: transparent; }
QLabel#titulo, QLabel[titulo="true"] { color: $titulo; font-size: 15pt; }
QLabel[fraco="true"] { color: $texto_fraco; font-weight: 400; }
QLabel[secao="true"] { color: $titulo; font-weight: 600; }
QLabel[situacao="ok"] { color: $ok; }
QLabel[situacao="erro"] { color: $erro; }
QLabel[situacao="aviso"] { color: $aviso; }
QLabel:disabled { color: $desativado; }
QLabel#visor { background: $visor; color: $visor_texto; border: 1px solid $borda; border-radius: 2px; }
QLabel#visor:focus { border: 2px solid $destaque; }

QGroupBox { background: $superficie; border: 1px solid $divisor; border-radius: ${raio}px;
  margin-top: 22px; padding: 8px 6px 6px 6px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 2px; top: 0; color: $titulo; }

QGroupBox#cartoes { background: transparent; border: none; padding: 2px 0 0 0; }
CartaoOpcao { border: 1px solid $botao_borda; border-radius: ${raio}px;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $superficie, stop:1 $lateral); }
CartaoOpcao:hover { border-color: $campo_realce; background: $realce; }
CartaoOpcao:checked { border: 1px solid $destaque;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $selecao1, stop:1 $selecao2); }
CartaoOpcao:focus { border: 2px solid $destaque; }
CartaoOpcao:disabled { border-color: $divisor; background: $campo_off; }
QToolButton#secao { color: $titulo; font-weight: 600; text-align: left; border: 1px solid transparent;
  border-radius: ${raio_selecao}px; background: transparent; padding: 4px 4px; }
QToolButton#secao:hover { border-color: $realce_borda; background: $realce; }
QToolButton#secao:focus { border: 2px solid $destaque; padding: 3px 3px; }

QRadioButton, QCheckBox { background: transparent; spacing: 7px; font-weight: 400; min-height: 20px; }
QRadioButton:disabled, QCheckBox:disabled { color: $desativado; }
QRadioButton::indicator, QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid $campo_borda;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $campo1, stop:0.4 $campo2, stop:1 $campo3); }
QRadioButton::indicator { border-radius: 7px; }
QCheckBox::indicator { border-radius: 2px; }
QRadioButton::indicator:hover, QCheckBox::indicator:hover { border-color: $campo_realce; }
QRadioButton::indicator:focus, QCheckBox::indicator:focus { border: 2px solid $destaque; width: 11px; height: 11px; }
QRadioButton::indicator:checked { border-color: $destaque;
  background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.42, fy:0.34,
    stop:0 $campo2, stop:0.18 $destaque, stop:0.52 $destaque, stop:0.64 $campo3, stop:1 $campo3); }
QCheckBox::indicator:checked { border-color: $destaque; background: $destaque; image: url("$marca"); }
QRadioButton::indicator:disabled, QCheckBox::indicator:disabled { border-color: $desativado; background: $campo_off; }
QRadioButton::indicator:checked:disabled { background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
  stop:0 $desativado, stop:0.52 $desativado, stop:0.64 $campo_off, stop:1 $campo_off); }
QCheckBox::indicator:checked:disabled { background: $desativado; }

QLineEdit, QComboBox, QSpinBox { color: $campo_texto; border: 1px solid $campo_borda; border-radius: ${raio_campo}px;
  padding: 3px 8px; min-height: 20px; font-weight: 400;
  selection-background-color: $destaque; selection-color: $destaque_texto; placeholder-text-color: $marcador;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $campo1, stop:0.4 $campo2, stop:1 $campo3); }
QLineEdit:hover, QComboBox:hover, QSpinBox:hover { border-color: $campo_realce; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 2px solid $destaque; padding: 2px 7px; }
QLineEdit:read-only { background: $campo_lido; }
QLineEdit[invalido="true"] { border-color: $erro; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: $campo_off_texto; background: $campo_off;
  border-color: $divisor; }
QComboBox { padding-right: 24px; }
QComboBox:focus { padding-right: 23px; }
QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: center right; width: 24px; border: none; }
QComboBox::down-arrow { image: url("$seta_baixo"); width: 9px; height: 9px; }
QComboBox::down-arrow:disabled { image: url("$seta_baixo_off"); }
QComboBox QAbstractItemView { background: $superficie; color: $texto; border: 1px solid $borda; outline: none;
  padding: 2px; selection-background-color: $selecao2; selection-color: $selecao_texto; }
QComboBox QAbstractItemView::item { min-height: 24px; padding: 0 6px; border: 1px solid transparent; }

QPushButton { color: $botao_texto; border: 1px solid $botao_borda; border-radius: ${raio_campo}px;
  padding: 4px 13px 5px 13px; min-height: 20px;  /* com 18, letras maiores perdiam a perna do "p" e do "g" */
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 $botao1, stop:0.49 $botao2, stop:0.5 $botao3, stop:1 $botao4); }
QPushButton:hover { border-color: $campo_realce;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 $botao_sob1, stop:0.49 $botao_sob2, stop:0.5 $botao_sob3, stop:1 $botao_sob4); }
QPushButton:pressed { border-color: $destaque;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $botao_apertado1, stop:1 $botao_apertado2); }
QPushButton:focus { border: 2px solid $destaque; padding: 3px 12px 4px 12px; }
QPushButton:disabled { color: $campo_off_texto; border-color: $divisor; background: $campo_off; }
QPushButton#primario { color: $primario_texto; border-color: $primario_borda; font-weight: 600; padding: 8px 22px;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 $primario1, stop:0.49 $primario2, stop:0.5 $primario3, stop:1 $primario4); }
QPushButton#primario:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 $primario_sob1, stop:0.49 $primario_sob2, stop:0.5 $primario_sob3, stop:1 $primario_sob4); }
QPushButton#primario:pressed { background: $primario3; }
QPushButton#primario:focus { border: 2px solid $destaque; padding: 7px 21px; }
QPushButton#primario:disabled { color: $campo_off_texto; border-color: $divisor; background: $campo_off; }

BotaoOrbe { min-height: 0; padding: 0; border: none; background: transparent; }

QListWidget, QTableWidget, QPlainTextEdit { background: $superficie; color: $texto; border: 1px solid $divisor;
  border-radius: 2px; font-weight: 400; outline: none;
  selection-background-color: $selecao2; selection-color: $selecao_texto; }
QListWidget:focus, QTableWidget:focus, QPlainTextEdit:focus { border-color: $destaque; }
QListWidget::item { padding: 4px; border: 1px solid transparent; border-radius: ${raio_selecao}px; }
QListWidget::item:hover { background: $realce; border-color: $realce_borda; }
QListWidget::item:selected { color: $selecao_texto; border-color: $selecao_borda;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $selecao1, stop:1 $selecao2); }
QListWidget#fotos { border: none; border-top: 1px solid $divisor; border-radius: 0; }
QListWidget#fotos:focus { border-top-color: $destaque; }
QPlainTextEdit { selection-background-color: $destaque; selection-color: $destaque_texto; }
QPlainTextEdit#tecnico { font-family: "Consolas"; font-size: 9pt; }
QTableWidget { gridline-color: $divisor; alternate-background-color: $lateral; }
QTableWidget::item { padding: 0 6px; border: none; }
QTableWidget::item:selected { background: $selecao2; color: $selecao_texto; }
QHeaderView { background: transparent; }
QHeaderView::section { color: $texto_fraco; border: none; border-right: 1px solid $divisor;
  border-bottom: 1px solid $divisor; padding: 5px 7px; font-weight: 400;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $barra1, stop:1 $barra2); }
QTableCornerButton::section { background: $barra2; border: none; }

QProgressBar { border: 1px solid $borda; border-radius: 3px; min-height: 12px; max-height: 12px; text-align: center;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $barra_fundo1, stop:1 $barra_fundo2); }
QProgressBar::chunk { border-radius: 2px; background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
  stop:0 $primario1, stop:0.45 $primario2, stop:0.5 $primario3, stop:1 $primario4); }

QSlider { min-height: 24px; }
QSlider::groove:horizontal { height: 4px; border: 1px solid $borda; border-radius: 3px;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $barra_fundo1, stop:1 $barra_fundo2); }
QSlider::sub-page:horizontal { border: 1px solid $campo_borda; border-radius: 3px; background: $destaque; }
QSlider::handle:horizontal { width: 11px; height: 18px; margin: -8px 0;
  border: 1px solid $botao_borda; border-radius: 3px;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 $botao1, stop:0.49 $botao2, stop:0.5 $botao3, stop:1 $botao4); }
QSlider::handle:horizontal:hover { border-color: $campo_realce; background: $botao_sob3; }
QSlider::handle:horizontal:focus { border: 2px solid $destaque; width: 9px; }
QSlider::sub-page:horizontal:disabled { background: $divisor; border-color: $borda; }
QSlider::handle:horizontal:disabled { background: $campo_off; border-color: $divisor; }

QScrollBar { background: $rolagem_trilho; border: none; }
QScrollBar:vertical { width: 15px; margin: 15px 0; }
QScrollBar:horizontal { height: 15px; margin: 0 15px; }
QScrollBar::handle { border: 1px solid $rolagem_borda; border-radius: 3px; }
QScrollBar::handle:vertical { min-height: 28px; margin: 0 1px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
  stop:0 $rolagem1, stop:0.49 $rolagem2, stop:0.5 $rolagem3, stop:1 $rolagem4); }
QScrollBar::handle:horizontal { min-width: 28px; margin: 1px 0; background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
  stop:0 $rolagem1, stop:0.49 $rolagem2, stop:0.5 $rolagem3, stop:1 $rolagem4); }
QScrollBar::handle:hover { border-color: $campo_realce; background: $botao_sob3; }
QScrollBar::handle:pressed { border-color: $destaque; background: $botao_apertado1; }
QScrollBar::add-page, QScrollBar::sub-page { background: $rolagem_trilho; }
QScrollBar::add-line, QScrollBar::sub-line { background: $rolagem_trilho; border: none; subcontrol-origin: margin; }
QScrollBar::add-line:vertical { height: 15px; subcontrol-position: bottom; }
QScrollBar::sub-line:vertical { height: 15px; subcontrol-position: top; }
QScrollBar::add-line:horizontal { width: 15px; subcontrol-position: right; }
QScrollBar::sub-line:horizontal { width: 15px; subcontrol-position: left; }
QScrollBar::add-line:hover, QScrollBar::sub-line:hover { background: $botao_sob3; }
QScrollBar::up-arrow { image: url("$seta_cima"); width: 7px; height: 7px; }
QScrollBar::down-arrow { image: url("$seta_baixo"); width: 7px; height: 7px; }
QScrollBar::left-arrow { image: url("$seta_esquerda"); width: 7px; height: 7px; }
QScrollBar::right-arrow { image: url("$seta_direita"); width: 7px; height: 7px; }

QMenu { background: $superficie; color: $texto; border: 1px solid $borda; padding: 3px; }
QMenu::item { padding: 6px 26px 6px 10px; border: 1px solid transparent; border-radius: ${raio_selecao}px; }
QMenu::item:selected { border-color: $selecao_borda; color: $selecao_texto;
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $selecao1, stop:1 $selecao2); }
QMenu::item:disabled { color: $desativado; }
QMenu::separator { height: 1px; background: $divisor; margin: 4px 6px; }
QToolTip { background: $superficie; color: $texto; border: 1px solid $borda; padding: 4px 6px; }
""")


def montar(cores: dict[str, str], escuro: bool, suave: bool) -> str:
    """``escuro``: usa as setas claras; ``suave``: cantos arredondados (o Simplificado é quase reto)."""
    def imagem(nome: str) -> str:
        return (_IMAGENS / f"{nome}.svg").as_posix()

    # a marca da caixa de seleção contrasta com o destaque, que é claro no tema escuro
    tom = "clara" if escuro else "escura"
    return _QSS.substitute(
        cores, fonte=tokens.FONTE, fonte_pt=tokens.FONTE_CORPO_PT,
        raio=tokens.RAIO_PAINEL if suave else 1, raio_mostrador=7 if suave else 1,
        raio_campo=tokens.RAIO_CAMPO if suave else 1, raio_selecao=tokens.RAIO_SELECAO if suave else 0,
        marca=imagem("marca_escura" if escuro else "marca_clara"),
        seta_baixo=imagem(f"seta_baixo_{tom}"), seta_cima=imagem(f"seta_cima_{tom}"),
        seta_esquerda=imagem(f"seta_esquerda_{tom}"), seta_direita=imagem(f"seta_direita_{tom}"),
        seta_baixo_off=imagem("seta_baixo_off"))
