"""Base das janelas auxiliares e as mensagens do programa (D-41).

``JanelaAuxiliar`` é um diálogo comum do Qt com a moldura de vidro da janela principal: herda dela o
modo de vidro, abre centralizada sobre quem a chamou e nunca maior que a tela. O interior tem um
cabeçalho (selo, título e subtítulo), o corpo e um rodapé com os botões.

``perguntar`` e ``avisar`` substituem as caixas do sistema: dizem no botão o que vai acontecer
("Substituir", e não "Sim"), e Enter, Esc e o botão fechar escolhem sempre o caminho seguro.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QAccessibleEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import icones
from .aero import vidro
from .aero.botoes import PROPRIEDADE_CHAPADO
from .aero.moldura import FECHAR, LADO, MAXIMIZAR, TOPO, Moldura
from .aero.pecas import RotuloElidido

NOME_DO_PROGRAMA = "AeroRAW Converter"
_FOLGA_DA_TELA = 24


class JanelaAuxiliar(Moldura, QDialog):
    def __init__(self, titulo: str, parent: QWidget | None = None, maximizavel: bool = False,
                 redimensionavel: bool = True) -> None:
        super().__init__(parent)
        dicas = (Qt.WindowType.Dialog | Qt.WindowType.CustomizeWindowHint | Qt.WindowType.WindowTitleHint
                 | Qt.WindowType.WindowSystemMenuHint | Qt.WindowType.WindowCloseButtonHint)
        if maximizavel:
            dicas |= Qt.WindowType.WindowMaximizeButtonHint
        if not redimensionavel:
            dicas |= Qt.WindowType.MSWindowsFixedSizeDialogHint
        self.setWindowFlags(dicas)
        self._com_lustro = not QApplication.instance().property(PROPRIEDADE_CHAPADO)
        self.setWindowTitle(titulo)
        dona = parent.window() if parent is not None else None
        self.iniciar_moldura(getattr(dona, "vidro_escolhido", vidro.OPACO), getattr(dona, "_simplificado", False),
                             botoes=(MAXIMIZAR, FECHAR) if maximizavel else (FECHAR,),
                             redimensionavel=redimensionavel)

        fundo = QWidget()
        fundo.setObjectName("fundo")
        por_fora = QVBoxLayout(self)
        por_fora.setContentsMargins(0, 0, 0, 0)
        por_fora.addWidget(fundo)
        raiz = QVBoxLayout(fundo)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        self.corpo = QVBoxLayout()
        self.corpo.setContentsMargins(14, 12, 14, 12)
        self.corpo.setSpacing(8)
        raiz.addLayout(self.corpo, 1)
        rodape = QFrame()
        rodape.setObjectName("rodape")
        self._botoes = QHBoxLayout(rodape)
        self._botoes.setContentsMargins(14, 9, 14, 9)
        self._botoes.setSpacing(8)
        self._botoes.addStretch(1)
        self._a_esquerda = 0
        raiz.addWidget(rodape)

    # ---------------------------------------------------------------- montagem
    def cabecalho(self, selo: str, titulo: str, subtitulo: str = "") -> tuple[RotuloElidido, QLabel]:
        """Selo grande, título e, embaixo, uma linha de explicação. Texto de fora nunca é lido como HTML."""
        h = QHBoxLayout()
        h.setSpacing(12)
        self.selo = QLabel()
        self.selo.setFixedSize(40, 40)
        self.selo.setPixmap(icones.para_tela(selo, 40, self.devicePixelRatioF()))
        h.addWidget(self.selo, 0, Qt.AlignmentFlag.AlignTop)
        textos = QVBoxLayout()
        textos.setSpacing(1)
        self.titulo = RotuloElidido(titulo, copiavel=True)
        self.titulo.setObjectName("titulo")
        self.subtitulo = QLabel(subtitulo)
        self.subtitulo.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitulo.setWordWrap(True)
        self.subtitulo.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        textos.addWidget(self.titulo)
        textos.addWidget(self.subtitulo)
        textos.addStretch(1)
        h.addLayout(textos, 1)
        self.corpo.addLayout(h)
        return self.titulo, self.subtitulo

    def botao(self, texto: str, acao, a_esquerda: bool = False, principal: bool = False, dica: str = "") -> QPushButton:
        """Botão do rodapé. ``principal`` é o que a tecla Enter aciona quando nenhum outro tem o foco."""
        b = QPushButton(texto)
        b.setAutoDefault(False)
        b.setToolTip(dica)
        b.clicked.connect(lambda _=False: acao())
        if a_esquerda:
            self._botoes.insertWidget(self._a_esquerda, b)
            self._a_esquerda += 1
        else:
            self._botoes.addWidget(b)
        if principal:
            b.setDefault(True)
        return b

    def tamanho_inicial(self, largura: int, altura: int) -> None:
        """Tamanho do interior, limitado ao que cabe na tela de quem abriu a janela."""
        pai = self.parentWidget()
        livre = (pai or self).screen().availableGeometry()
        # O mínimo do Qt não conta as linhas a mais de um texto que quebra na largura mínima: elas se sobreporiam
        self.ensurePolished()
        minimo = self.minimumSizeHint()
        self.setMinimumSize(minimo.width(), max(minimo.height(),
                                                self.layout().totalMinimumHeightForWidth(minimo.width())))
        self.resize(min(largura + 2 * LADO, livre.width() - _FOLGA_DA_TELA),
                    min(altura + TOPO + LADO, livre.height() - _FOLGA_DA_TELA))


class Mensagem(JanelaAuxiliar):
    """Pergunta ou aviso. ``itens``: lista (de arquivos, por exemplo) mostrada inteira, com rolagem."""

    LARGURA = 460

    def __init__(self, selo: str, titulo: str, texto: str, itens: tuple[str, ...] = (), acao: str | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(NOME_DO_PROGRAMA, parent, redimensionavel=False)
        self.cabecalho(selo, titulo, texto)
        self.lista: QPlainTextEdit | None = None
        if itens:
            self.lista = QPlainTextEdit("\n".join(itens))
            self.lista.setReadOnly(True)
            self.lista.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            self.lista.setTabChangesFocus(True)
            self.lista.setAccessibleName("Itens")
            self.lista.ensurePolished()
            metrica = self.lista.fontMetrics()
            rolagem = 17 if max(map(metrica.horizontalAdvance, itens)) > self.LARGURA - 45 else 0
            self.lista.setFixedHeight(min(8, len(itens)) * metrica.lineSpacing() + 18 + rolagem)
            self.corpo.addWidget(self.lista)
        if acao is None:
            self.botao_seguro = self.botao("Fechar", self.reject, principal=True)
        else:
            self.botao_acao = self.botao(acao, self.accept)
            self.botao_seguro = self.botao("Cancelar", self.reject, principal=True)
        self.botao_seguro.setFocus()
        self.setAccessibleDescription(texto)
        # a altura depende da quebra do texto naquela largura
        self.ensurePolished()
        largura = self.LARGURA + 2 * LADO
        self.setFixedSize(largura, self.layout().totalHeightForWidth(largura))

    def showEvent(self, evento) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(evento)
        # o mesmo aviso das caixas do sistema: som do Windows e leitura pelo leitor de tela
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.Alert))


def _mostrar(mensagem: Mensagem) -> bool:
    try:
        return mensagem.exec() == QDialog.DialogCode.Accepted
    finally:
        mensagem.deleteLater()


def perguntar(parent: QWidget | None, titulo: str, texto: str, acao: str, itens: tuple[str, ...] = ()) -> bool:
    """Verdadeiro só se o botão ``acao`` for acionado."""
    return _mostrar(Mensagem("pergunta", titulo, texto, tuple(itens), acao, parent))


def avisar(parent: QWidget | None, titulo: str, texto: str, selo: str = "erro") -> None:
    _mostrar(Mensagem(selo, titulo, texto, parent=parent))
