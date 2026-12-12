"""Janelas auxiliares: relatório técnico, comparação revelação × PNG, histórico e "Sobre"."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.errors import ErroAeroRAW
from ..core.relatorio import resumo_verificacao, texto_relatorio
from ..jobs import historico
from ..jobs.previa import GRADE, ComparacaoVisual, regiao
from . import icones
from .aero import tokens
from .aero.pecas import RotuloElidido
from .auxiliares import NOME_DO_PROGRAMA, JanelaAuxiliar, avisar
from .imagens import qimage

log = logging.getLogger("aeroraw.interface")


class Visor(QLabel):
    """Mostra uma imagem ajustada ao espaço (mantém a proporção); informa o ponto clicado (0..1).

    Com ``aceitar_teclado``, recebe o foco e informa as setas do teclado em ``movido`` (colunas, linhas).
    """

    clicado = Signal(float, float)
    movido = Signal(int, int)
    _SETAS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}

    def __init__(self, texto: str = "", parent: QWidget | None = None) -> None:
        super().__init__(texto, parent)
        self.setObjectName("visor")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(240, 160)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._imagem: QImage | None = None
        self._retangulo: tuple[float, float, float, float] | None = None
        self._area = QRect()

    @property
    def imagem(self) -> QImage | None:
        return self._imagem

    def definir(self, imagem: QImage | None, texto: str = "",
                retangulo: tuple[float, float, float, float] | None = None) -> None:
        self._imagem, self._retangulo = imagem, retangulo
        if imagem is None:
            self.clear()
            self.setText(texto)
        else:
            self._redesenhar()

    def _redesenhar(self) -> None:
        if self._imagem is None:
            return
        alvo = self.contentsRect().size()
        # nunca amplia: um detalhe "a 100%" continua a 100%
        if self._imagem.width() > alvo.width() or self._imagem.height() > alvo.height():
            escalada = self._imagem.scaled(alvo, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        else:
            escalada = self._imagem
        mapa = QPixmap.fromImage(escalada)
        if self._retangulo is not None:
            p = QPainter(mapa)
            p.setPen(QPen(QColor("#B9E52F"), 2))
            x, y, w, h = self._retangulo
            p.drawRect(QRect(round(x * mapa.width()), round(y * mapa.height()),
                             round(w * mapa.width()), round(h * mapa.height())))
            p.end()
        self._area = QRect((self.width() - mapa.width()) // 2, (self.height() - mapa.height()) // 2,
                           mapa.width(), mapa.height())
        self.setPixmap(mapa)

    def aceitar_teclado(self, nome: str) -> None:
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(nome)

    def keyPressEvent(self, evento) -> None:  # noqa: N802 (nome do Qt)
        seta = self._SETAS.get(evento.key())
        if seta is None:
            super().keyPressEvent(evento)
        else:
            self.movido.emit(*seta)

    def resizeEvent(self, evento) -> None:  # noqa: N802
        super().resizeEvent(evento)
        self._redesenhar()

    def mousePressEvent(self, evento) -> None:  # noqa: N802
        if self._imagem is not None and self._area.contains(evento.position().toPoint()):
            ponto = evento.position().toPoint() - self._area.topLeft()
            self.clicado.emit(ponto.x() / self._area.width(), ponto.y() / self._area.height())
        super().mousePressEvent(evento)


# resultado -> (selo, situação, texto)
_RESULTADO = {"aprovado": ("ok", "ok", "Conversão aprovada"), "pulado": ("aviso", "aviso", "Foto pulada"),
              "cancelado": ("aviso", "aviso", "Conversão cancelada")}
_RESULTADO_FALHA = ("erro", "erro", "Conversão não realizada")


class DialogoRelatorio(JanelaAuxiliar):
    def __init__(self, relatorio: dict, caminho_json: str | None, parent: QWidget | None = None) -> None:
        # Tudo o que LÊ o relatório vem antes de criar a janela: um relatório ilegível (arquivo
        # alterado na pasta do usuário) não deixa um diálogo pela metade preso à janela-mãe.
        nome = Path(relatorio["original"]["caminho"]).name
        texto = texto_relatorio(relatorio)
        resumo = resumo_verificacao(relatorio) if relatorio["resultado"] == "aprovado" else []
        selo, situacao, frase = _RESULTADO.get(relatorio["resultado"], _RESULTADO_FALHA)
        quando = _data_curta(str(relatorio.get("data_hora") or ""))
        sugestao = str(Path(relatorio["original"]["caminho"]).with_suffix("")) + " - relatório.txt"
        super().__init__("Relatório técnico", parent)
        self.texto, self._sugestao = texto, sugestao
        _, subtitulo = self.cabecalho(selo, nome, f"{frase} · {quando}" if quando else frase)
        subtitulo.setProperty("situacao", situacao)

        self.resumo: list[tuple[str, str, bool | None]] = resumo
        if self.resumo:
            quadro = QFrame()
            quadro.setObjectName("painel")
            grade = QGridLayout(quadro)
            grade.setContentsMargins(10, 8, 10, 8)
            grade.setHorizontalSpacing(8)
            grade.setVerticalSpacing(3)
            for linha, (rotulo, valor, ok) in enumerate(self.resumo):
                marca, resposta = QLabel(), RotuloElidido(valor)  # texto vindo do relatório: nunca HTML
                marca.setPixmap(icones.para_tela({True: "ok", False: "erro", None: "aviso"}[ok], 16,
                                                 self.devicePixelRatioF()))
                marca.setAccessibleName({True: "Conferido", False: "Não conferido", None: "Não se aplica"}[ok])
                resposta.setProperty("situacao", {True: "ok", False: "erro", None: "aviso"}[ok])
                grade.addWidget(marca, linha, 0)
                grade.addWidget(QLabel(rotulo), linha, 1)
                grade.addWidget(resposta, linha, 2)
            grade.setColumnStretch(2, 1)
            grade.setColumnMinimumWidth(2, 230)
            self.corpo.addWidget(quadro)

        caixa = QPlainTextEdit(self.texto)
        caixa.setObjectName("tecnico")
        caixa.setReadOnly(True)
        caixa.setTabChangesFocus(True)
        caixa.setAccessibleName("Relatório completo")
        caixa.setFont(QFont("Consolas", 9))
        caixa.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        caixa.setMinimumHeight(90)
        self.corpo.addWidget(caixa, 1)
        self.onde = RotuloElidido(f"Cópia em JSON: {caminho_json}" if caminho_json
                                  else "Não foi possível guardar a cópia no histórico local.", copiavel=True)
        self.onde.setProperty("fraco", True)
        self.corpo.addWidget(self.onde)

        self.botao_copiar = self.botao("Copiar texto", self._copiar, a_esquerda=True)
        self.botao("Salvar como…", self._salvar, a_esquerda=True)
        self.botao("Fechar", self.accept, principal=True).setFocus()
        self.tamanho_inicial(760, 640)

    def _copiar(self) -> None:
        QGuiApplication.clipboard().setText(self.texto)
        self.botao_copiar.setText("Copiado")  # sem temporizador: volta se a janela for aberta de novo

    def _salvar(self) -> None:
        # o diálogo do sistema pede confirmação antes de substituir um arquivo existente
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar relatório", self._sugestao, "Texto (*.txt)")
        if caminho:
            try:
                Path(caminho).write_text(self.texto, encoding="utf-8")
            except OSError as e:
                avisar(self, "Não foi possível salvar", str(e))


class DialogoComparacao(JanelaAuxiliar):
    """Lado a lado: revelação do CR2 (esquerda) e PNG decodificado (direita)."""

    def __init__(self, dados: ComparacaoVisual, parent: QWidget | None = None) -> None:
        super().__init__("Comparação: revelação do RAW × PNG exportado", parent, maximizavel=True)
        self.dados = dados
        self.regiao = (GRADE * GRADE) // 2
        a, b = dados.revelacao, dados.png
        self._previas = (qimage(a.previa, a.icc), qimage(b.previa, b.icc))

        self.titulo, self.veredito = self.cabecalho(
            "ok" if dados.identicas else "erro",
            "Imagens idênticas" if dados.identicas else "As imagens são diferentes", self._texto_veredito())
        self.veredito.setProperty("situacao", "ok" if dados.identicas else "erro")

        grade = QGridLayout()
        grade.setHorizontalSpacing(10)
        grade.setVerticalSpacing(5)
        self.visores_previa = (Visor(), Visor())
        self.visores_detalhe = (Visor(), Visor())
        lados = ("Revelação do CR2 (refeita agora)", "PNG exportado (lido pela libpng)")
        for coluna, titulo in enumerate(lados):
            rotulo = QLabel(titulo)
            rotulo.setProperty("secao", True)
            grade.addWidget(rotulo, 0, coluna)
            grade.addWidget(self.visores_previa[coluna], 1, coluna)
            grade.addWidget(self.visores_detalhe[coluna], 3, coluna)
            grade.setColumnStretch(coluna, 1)
            visor = self.visores_previa[coluna]
            visor.setMinimumSize(200, 110)
            self.visores_detalhe[coluna].setMinimumSize(200, 110)
            visor.aceitar_teclado(f"{titulo}. Setas escolhem a região ampliada.")
            visor.clicado.connect(self._clicar)
            visor.movido.connect(self._mover)
        self.rotulo_detalhe = QLabel()
        self.rotulo_detalhe.setWordWrap(True)
        grade.addWidget(self.rotulo_detalhe, 2, 0, 1, 2)
        grade.setRowStretch(1, 1)
        grade.setRowStretch(3, 1)
        self.corpo.addLayout(grade, 1)
        nota = QLabel("Telas mostram em 8 bits, convertendo o perfil para sRGB; a igualdade acima é conferida "
                      "nos 16 bits de todos os pixels do arquivo, não nestas imagens. Sem ajustes automáticos, "
                      "a revelação costuma parecer mais escura que o JPEG da câmera.")
        nota.setProperty("fraco", True)
        nota.setWordWrap(True)
        self.corpo.addWidget(nota)
        self.botao("Fechar", self.accept, principal=True)
        self.visores_previa[0].setFocus()  # as setas já escolhem a região; Enter e Esc fecham
        self.mostrar_regiao(self.regiao)
        self.tamanho_inicial(1144, 730)

    def _texto_veredito(self) -> str:
        d = self.dados
        if d.identicas:
            pixels = f"{d.png.largura * d.png.altura:,}".replace(",", ".")  # milhar no padrão brasileiro
            return (f"IDÊNTICAS bit a bit: os {pixels} pixels ({d.png.largura} × {d.png.altura}, 16 bits) "
                    f"são iguais.\nSHA-256 dos pixels: {d.png.sha256_pixels}")
        if d.metricas is None:
            return (f"DIFERENTES: a revelação tem {d.revelacao.largura} × {d.revelacao.altura} e o PNG "
                    f"{d.png.largura} × {d.png.altura}.")
        m = d.metricas
        # um pixel só, em milhões, não pode aparecer como "0,0000%"
        fracao = f"{m.fracao_diferente:.4%}" if m.fracao_diferente >= 1e-6 else "menos de 0.0001%"
        numeros = (f"{fracao} dos pixels, diferença máxima {m.diferenca_maxima} de 65535, "
                   f"PSNR {m.psnr_db:.2f} dB, SSIM {m.ssim:.6f}").replace(".", ",")  # decimal brasileiro
        return f"DIFERENTES: {numeros}. O PNG pode ter sido alterado depois da conversão."

    def _clicar(self, x: float, y: float) -> None:
        self.mostrar_regiao(min(GRADE - 1, int(y * GRADE)) * GRADE + min(GRADE - 1, int(x * GRADE)))

    def _mover(self, colunas: int, linhas: int) -> None:
        linha, coluna = divmod(self.regiao, GRADE)
        linha, coluna = min(GRADE - 1, max(0, linha + linhas)), min(GRADE - 1, max(0, coluna + colunas))
        if linha * GRADE + coluna != self.regiao:
            self.mostrar_regiao(linha * GRADE + coluna)

    def mostrar_regiao(self, indice: int) -> None:
        self.regiao = indice
        for coluna, lado in enumerate((self.dados.revelacao, self.dados.png)):
            x, y, w, h = regiao(lado.largura, lado.altura, indice)
            marca = (x / lado.largura, y / lado.altura, w / lado.largura, h / lado.altura)
            self.visores_previa[coluna].definir(self._previas[coluna], retangulo=marca)
            self.visores_detalhe[coluna].definir(qimage(lado.recortes[indice], lado.icc))
        x, y, w, h = regiao(self.dados.png.largura, self.dados.png.altura, indice)
        self.rotulo_detalhe.setText(f"Detalhe a 100% (região {indice + 1} de {GRADE * GRADE}, a partir de "
                                    f"x={x}, y={y}). Clique numa das imagens de cima, ou use as setas do teclado, "
                                    "para escolher outra região.")


_RESULTADO_HISTORICO = {"aprovado": "Convertida", "pulado": "Pulada", "cancelado": "Cancelada", "falha": "Falhou"}
_MAX_RELATORIO = 4 * 2**20  # bytes; um relatório real tem ~6 KB (medido na Etapa 9)


def _data_curta(iso: str) -> str:
    try:
        return f"{datetime.fromisoformat(iso):%d/%m/%Y %H:%M:%S}"
    except ValueError:
        return iso


class DialogoHistorico(JanelaAuxiliar):
    """Conversões anteriores (guardadas só neste computador)."""

    _COLUNAS = ("Data e hora", "Foto", "Resultado", "Dimensões", "Tamanho do PNG", "Tempo", "Observação")

    def __init__(self, perguntar: Callable[..., bool], abrir_pasta: Callable[[Path], bool],
                 parent: QWidget | None = None) -> None:
        super().__init__("Histórico de conversões", parent, maximizavel=True)
        self._perguntar, self._abrir_pasta = perguntar, abrir_pasta
        self.registros: list[historico.Registro] = []
        self.relatorio_aberto: DialogoRelatorio | None = None

        _, self.aviso = self.cabecalho("historico", "Conversões anteriores")
        self.aviso.setProperty("fraco", True)
        self.tabela = QTableWidget(0, len(self._COLUNAS))
        self.tabela.setHorizontalHeaderLabels(self._COLUNAS)
        self.tabela.setAccessibleName("Conversões anteriores")
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabela.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.setShowGrid(False)
        self.tabela.setTabKeyNavigation(False)  # o Tab sai da tabela; as linhas se percorrem com as setas
        self.tabela.setIconSize(QSize(16, 16))
        self.tabela.setMinimumHeight(130)
        self.tabela.verticalHeader().hide()
        self.tabela.verticalHeader().setDefaultSectionSize(26)
        cabecalho = self.tabela.horizontalHeader()
        cabecalho.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cabecalho.setSectionResizeMode(len(self._COLUNAS) - 1, QHeaderView.ResizeMode.Stretch)
        cabecalho.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        cabecalho.setHighlightSections(False)
        self.tabela.itemSelectionChanged.connect(self._atualizar)
        self.tabela.itemActivated.connect(lambda _i: self.ver_relatorio())  # duplo clique ou Enter

        vazio = QLabel("Nada por aqui ainda.\nAs conversões feitas neste computador aparecem nesta lista.")
        vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vazio.setProperty("fraco", True)
        quadro = QFrame()
        quadro.setObjectName("painel")
        QVBoxLayout(quadro).addWidget(vazio)
        self.centro = QStackedWidget()
        self.centro.addWidget(quadro)
        self.centro.addWidget(self.tabela)
        self.corpo.addWidget(self.centro, 1)

        self.botao_limpar = self.botao("Limpar histórico…", self.limpar, a_esquerda=True)
        self.botao_relatorio = self.botao("Relatório técnico", self.ver_relatorio)
        self.botao_pasta = self.botao("Abrir a pasta", self.abrir_pasta_da_linha)
        self.botao_fechar = self.botao("Fechar", self.accept, principal=True)
        self.carregar()
        (self.tabela if self.registros else self.botao_fechar).setFocus()
        self.tamanho_inicial(1120, 540)

    def carregar(self) -> None:
        try:
            self.registros = historico.listar()
        except ErroAeroRAW as e:
            self.registros = []
            self._informar(f"{e.mensagem} O arquivo foi mantido como está: {historico.caminho_historico()}", "erro")
        else:
            n = len(self.registros)
            if n == historico.LIMITE_LISTAGEM:
                texto = f"As {n} conversões mais recentes. Guardado só neste computador."
            elif n:
                texto = (f"{n} {'conversão' if n == 1 else 'conversões, as mais recentes primeiro'}. "
                         "Guardado só neste computador.")
            else:
                texto = "Guardado só neste computador."
            self._informar(texto)
        cores = tokens.atuais()
        self.tabela.setRowCount(len(self.registros))
        for linha, r in enumerate(self.registros):
            valores = (
                _data_curta(r.data_hora),
                Path(r.cr2).name,
                _RESULTADO_HISTORICO.get(r.resultado, r.resultado),
                f"{r.largura} × {r.altura}" if r.largura else "—",
                f"{r.tamanho_png / 2**20:.1f} MB".replace(".", ",") if r.tamanho_png else "—",
                f"{r.tempo_s:.1f} s".replace(".", ",") if r.tempo_s is not None else "—",
                r.mensagem or (r.espaco or ""),
            )
            _, tipo, _ = _RESULTADO.get(r.resultado, _RESULTADO_FALHA)
            for coluna, valor in enumerate(valores):
                item = QTableWidgetItem(valor)
                item.setToolTip(r.png or r.cr2 if coluna == 1 else valor)
                if coluna == 2:
                    item.setIcon(icones.icone(tipo, self._com_lustro))
                    item.setForeground(QColor(cores[tipo]))
                self.tabela.setItem(linha, coluna, item)
        self.botao_limpar.setEnabled(bool(self.registros))
        self.centro.setCurrentIndex(1 if self.registros else 0)
        self._atualizar()

    def _informar(self, texto: str, tipo: str | None = None) -> None:
        self.aviso.setText(texto)
        self.aviso.setProperty("situacao", tipo)
        self.aviso.setProperty("fraco", tipo is None)
        self.aviso.style().unpolish(self.aviso)
        self.aviso.style().polish(self.aviso)

    def registro(self) -> historico.Registro | None:
        linhas = self.tabela.selectionModel().selectedRows()
        return self.registros[linhas[0].row()] if linhas else None

    def _atualizar(self) -> None:
        r = self.registro()
        self.botao_relatorio.setEnabled(r is not None and r.relatorio is not None)
        self.botao_pasta.setEnabled(r is not None)

    def ver_relatorio(self) -> None:
        r = self.registro()
        if r is None or r.relatorio is None:
            return
        try:
            caminho = Path(r.relatorio)
            # Lido na linha da interface: um histórico adulterado não pode apontar para um arquivo
            # enorme e travar a janela (Etapa 9). Um relatório real tem ~6 KB.
            if caminho.stat().st_size > _MAX_RELATORIO:
                raise ValueError(f"{caminho.stat().st_size} bytes: grande demais para um relatório")
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            dialogo = DialogoRelatorio(dados, r.relatorio, self)
        except FileNotFoundError:
            self._informar(f"O relatório desta conversão não está mais disponível: {r.relatorio}", "aviso")
            return
        except Exception:  # arquivo de fora do programa: qualquer conteúdo é possível (Etapa 9)
            log.exception("Relatório ilegível: %s", r.relatorio)
            self._informar(f"O relatório desta conversão não pôde ser lido (alterado ou danificado): {r.relatorio}",
                           "erro")
            return
        dialogo.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialogo.finished.connect(lambda _c: setattr(self, "relatorio_aberto", None))
        self.relatorio_aberto = dialogo
        dialogo.open()

    def abrir_pasta_da_linha(self) -> None:
        r = self.registro()
        if r is None:
            return
        pasta = Path(r.png or r.cr2).parent
        if not self._abrir_pasta(pasta):
            self._informar(f"A pasta não está disponível: {pasta}", "aviso")

    def limpar(self) -> None:
        if not self._perguntar("Limpar o histórico?",
                               "Apaga a lista de conversões anteriores. Os PNGs, os CR2 e os relatórios "
                               "em JSON não são apagados.", "Limpar"):
            return
        try:
            historico.limpar()
        except ErroAeroRAW as e:
            self._informar(e.mensagem, "erro")
            return
        self.carregar()
        self.botao_fechar.setFocus()  # o botão Limpar, que tinha o foco, acabou de ser desativado


# Componentes de terceiros e licenças (conferidos em DECISIONS.md, "Licenças verificadas")
_COMPONENTES = (
    ("LibRaw e rawpy", "leitura e revelação do CR2", "LGPL 2.1 ou CDDL 1.0; MIT"),
    ("Qt e PySide6", "interface", "LGPL 3.0"),
    ("ExifTool, de Phil Harvey", "metadados", "Artistic ou GPL"),
    ("NumPy", "cálculo", "BSD"),
    ("OpenCV e libpng", "conferência e triagem", "Apache 2.0; libpng"),
    ("psutil", "memória disponível", "BSD"),
    ("Compact ICC Profiles", "perfis de cor", "CC0"),
    ("YuNet, do OpenCV Zoo", "rostos na triagem", "MIT"),
    ("MediaPipe, do Google", "olhos na triagem", "Apache 2.0"),
)
AUTORIA = "© 2026 Pedro Paulo de Lima. Programa livre, sob a licença MIT."
ATALHOS = (
    ("Ctrl+O", "Escolher fotos"), ("Ctrl+Shift+O", "Escolher uma pasta"), ("Del", "Tirar da lista"),
    ("Ctrl+Enter", "Converter as selecionadas"), ("Ctrl+Shift+Enter", "Converter todas"),
    ("Ctrl+T", "Tema claro ou escuro"), ("F10", "Menu do programa"),
    ("Ctrl+Shift+A", "Analisar as fotos (triagem)"), ("Ctrl+Shift+I", "Avaliar com IA local"),
    ("Espaço", "Na lista: aprovar ou tirar das aprovadas"),
)


class DialogoSobre(JanelaAuxiliar):
    """Versão, privacidade, atalhos e componentes de terceiros."""

    def __init__(self, abrir_registros: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(f"Sobre o {NOME_DO_PROGRAMA}", parent, redimensionavel=False)
        _, subtitulo = self.cabecalho("app", NOME_DO_PROGRAMA, f"Versão {__version__}")
        subtitulo.setProperty("fraco", True)
        texto = QLabel("Converte fotos Canon CR2 em PNG de 16 bits por canal, sem ajustes automáticos. Tudo acontece "
                       "neste computador: o programa não usa a internet e não envia nada. A avaliação por IA é opcional e "
                       "usa um programa de IA deste computador.")
        texto.setWordWrap(True)
        self.corpo.addWidget(texto)
        autoria = QLabel(AUTORIA)
        autoria.setProperty("fraco", True)
        self.corpo.addWidget(autoria)
        for titulo, linhas in (("Atalhos do teclado", ATALHOS), ("Componentes de terceiros", _COMPONENTES)):
            quadro = QFrame()
            quadro.setObjectName("painel")
            grade = QGridLayout(quadro)
            grade.setContentsMargins(10, 7, 10, 8)
            grade.setHorizontalSpacing(14)
            grade.setVerticalSpacing(2)
            cabeca = QLabel(titulo)
            cabeca.setProperty("secao", True)
            grade.addWidget(cabeca, 0, 0, 1, 3)
            for n, valores in enumerate(linhas, 1):
                for coluna, valor in enumerate(valores):
                    rotulo = QLabel(valor)
                    rotulo.setProperty("fraco", coluna > 0)
                    grade.addWidget(rotulo, n, coluna)
            grade.setColumnStretch(2, 1)
            self.corpo.addWidget(quadro)
        self.botao("Abrir pasta de registros", abrir_registros, a_esquerda=True,
                   dica="Registro de erros, relatórios e histórico, guardados só neste computador")
        self.botao("Fechar", self.accept, principal=True).setFocus()
        self.ensurePolished()
        self.setFixedSize(self.sizeHint())
