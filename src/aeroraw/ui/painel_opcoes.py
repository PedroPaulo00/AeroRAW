"""Painel de opções: os 3 modos e as escolhas do modo Personalizado.

Nos modos Fidelidade Máxima e Compatibilidade os controles de imagem ficam recolhidos, com um resumo do
que será usado; abertos, aparecem desativados e MOSTRAM os mesmos valores. As escolhas do Personalizado
são preservadas. Destino e nomes duplicados valem para todos os modos (não afetam os pixels).
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..config.modes import AltasLuzes, Area, Balanco, Modo, OpcoesGravacao, OpcoesRevelacao, opcoes_do_modo
from ..config.settings import Configuracoes
from ..core.color import EspacoCor
from ..core.demosaic import ALGORITMOS
from ..core.gravacao import PoliticaDuplicados
from ..core.png_writer import NIVEL_PADRAO
from ..jobs.fila import paralelismo_maximo
from .aero.pecas import CampoDeCaminho, CartaoOpcao, ListaSuspensa, Secao

TEXTO_COMPRESSAO = ("A compressão PNG muda só o tamanho do arquivo e o tempo de gravação. "
                    "Os pixels são idênticos em todos os níveis (0\u00a0a\u00a09).")
DICA_DADOS_PESSOAIS = (
    "Não copia para o PNG: autor, direitos autorais, dono da câmera, números de série (câmera e lente), "
    "identificador único da foto, localização (GPS) e as notas do fabricante (MakerNotes).\n"
    "Data, câmera, lente, exposição e ISO continuam. Em câmeras antigas o nome da lente só existe "
    "nas notas do fabricante e também sai. O PNG é conferido depois de gravado.")

_MODOS = (
    (Modo.FIDELIDADE, "Fidelidade Máxima (padrão)", "Balanço da câmera, sem ajustes."),
    (Modo.COMPATIBILIDADE, "Compatibilidade", "Abre bem em qualquer programa."),
    (Modo.PERSONALIZADO, "Personalizado", "Você escolhe cada ajuste."),
)
_BALANCOS = ((Balanco.CAMERA, "Registrado pela câmera"), (Balanco.LUZ_DO_DIA, "Luz do dia"),
             (Balanco.AUTOMATICO, "Automático (calculado da imagem)"))
_ALTAS = ((AltasLuzes.RECORTAR, "Recortar (áreas estouradas brancas)"),
          (AltasLuzes.PRESERVAR_SINAL, "Preservar sinal (mais escuro, para editar)"))
_AREAS = ((Area.CAMERA, "A mesma do JPEG da câmera"), (Area.SENSOR_COMPLETO, "Toda a área visível do sensor"))
_DUPLICADOS = ((PoliticaDuplicados.RENOMEAR, "Renomear: foto (1).png"),
               (PoliticaDuplicados.PULAR, "Pular (não converter)"),
               (PoliticaDuplicados.SUBSTITUIR, "Substituir (pede confirmação)"))


def _rotulo(texto: str) -> QLabel:
    r = QLabel(texto)
    r.setWordWrap(True)
    r.setProperty("fraco", True)
    return r


def _combo(itens) -> QComboBox:
    c = ListaSuspensa()
    for dado, texto in itens:
        c.addItem(texto, dado.value if hasattr(dado, "value") else dado)
    # sem isto o painel fica largo demais por causa do texto mais longo
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(12)
    return c


def _escolher(c: QComboBox, valor: str) -> None:
    c.setCurrentIndex(max(0, c.findData(valor)))


class PainelOpcoes(QWidget):
    alterado = Signal()

    def __init__(self, config: Configuracoes, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("rolagem")
        self._mostrando = False
        self._personalizado = self._de_config(config)
        self._compressao = config.compressao
        self._metadados = config.metadados
        self._sem_pessoais = config.remover_dados_pessoais

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 4, 0)

        grupo_modo = QGroupBox("Modo de conversão")
        grupo_modo.setObjectName("cartoes")
        v = QVBoxLayout(grupo_modo)
        v.setContentsMargins(0, 2, 0, 0)
        v.setSpacing(5)
        self.modos = QButtonGroup(self)
        self.botoes_modo: dict[Modo, CartaoOpcao] = {}
        for i, (modo, nome, descricao) in enumerate(_MODOS):
            botao = CartaoOpcao(nome, self._saida_do_modo(modo), descricao)
            self.modos.addButton(botao, i)
            self.botoes_modo[modo] = botao
            v.addWidget(botao)
        raiz.addWidget(grupo_modo)
        posicao_destino = raiz.count()

        self.ajustes = Secao("Ajustes do modo")
        raiz.addWidget(self.ajustes)
        corpo = self.ajustes.corpo.layout()

        self.grupo_imagem = QGroupBox("Revelação")
        f = QFormLayout(self.grupo_imagem)
        f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        # nome em cima: ao lado, quase todas as escolhas ficariam com reticências
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        f.setVerticalSpacing(3)
        self.algoritmo = _combo([(a.chave, a.nome) for a in ALGORITMOS.values()])
        for i, a in enumerate(ALGORITMOS.values()):
            self.algoritmo.setItemData(i, a.descricao, Qt.ItemDataRole.ToolTipRole)
        self.balanco = _combo(_BALANCOS)
        self.espaco = _combo([(e.name, e.nome) for e in EspacoCor])
        self.altas_luzes = _combo(_ALTAS)
        self.area = _combo(_AREAS)
        for rotulo, controle in (("Demosaicing", self.algoritmo), ("Balanço", self.balanco),
                                 ("Cor", self.espaco), ("Altas luzes", self.altas_luzes),
                                 ("Área", self.area)):
            f.addRow(rotulo, controle)
        corpo.addWidget(self.grupo_imagem)

        self.grupo_png = QGroupBox("Arquivo PNG")
        v = QVBoxLayout(self.grupo_png)
        linha = QHBoxLayout()
        linha.addWidget(QLabel("Compressão"))
        self.compressao = QSlider(Qt.Orientation.Horizontal)
        self.compressao.setRange(0, 9)
        self.compressao.setPageStep(1)
        self.compressao.setAccessibleName("Compressão")
        self.valor_compressao = QLabel()
        self.valor_compressao.setMinimumWidth(14)
        linha.addWidget(self.compressao, 1)
        linha.addWidget(self.valor_compressao)
        v.addLayout(linha)
        v.addWidget(_rotulo(TEXTO_COMPRESSAO))
        self.metadados = QCheckBox("Preservar metadados EXIF")
        v.addWidget(self.metadados)
        self.sem_pessoais = QCheckBox("Remover dados pessoais")
        self.sem_pessoais.setToolTip(DICA_DADOS_PESSOAIS)
        recuo = QHBoxLayout()  # recuada: depende de "Preservar metadados"
        recuo.setContentsMargins(18, 0, 0, 0)
        recuo.addWidget(self.sem_pessoais)
        v.addLayout(recuo)
        corpo.addWidget(self.grupo_png)

        grupo_destino = QGroupBox("Destino")
        v = QVBoxLayout(grupo_destino)
        self.mesma_pasta = QRadioButton("Mesma pasta do original")
        self.outra_pasta = QRadioButton("Outra pasta:")
        grupo = QButtonGroup(self)
        grupo.addButton(self.mesma_pasta)
        grupo.addButton(self.outra_pasta)
        v.addWidget(self.mesma_pasta)
        v.addWidget(self.outra_pasta)
        linha = QHBoxLayout()
        self.pasta = CampoDeCaminho(config.pasta_destino)
        self.pasta.setPlaceholderText("nenhuma pasta escolhida")
        self.pasta.setToolTip(config.pasta_destino)
        self.pasta.textChanged.connect(self.pasta.setToolTip)
        self.botao_pasta = QPushButton("Escolher…")
        self.botao_pasta.setToolTip("Escolher a pasta onde os PNG serão gravados")
        self.botao_pasta.clicked.connect(self._escolher_pasta)
        linha.addWidget(self.pasta, 1)
        linha.addWidget(self.botao_pasta)
        v.addLayout(linha)
        v.addWidget(QLabel("Se o nome já existir:"))
        self.duplicados = _combo(_DUPLICADOS)
        self.duplicados.setAccessibleName("Se o nome já existir")
        _escolher(self.duplicados, config.duplicados)
        v.addWidget(self.duplicados)
        raiz.insertWidget(posicao_destino, grupo_destino)  # logo abaixo do modo: sempre visível

        grupo_lote = QGroupBox("Lote e memória")  # valem em qualquer modo
        v = QVBoxLayout(grupo_lote)
        v.addWidget(QLabel("Fotos ao mesmo tempo:"))
        maximo = paralelismo_maximo()
        self.paralelismo = _combo([(n, "1 (recomendado)" if n == 1 else str(n)) for n in range(1, maximo + 1)])
        _escolher(self.paralelismo, min(config.paralelismo, maximo))
        self.paralelismo.setAccessibleName("Fotos ao mesmo tempo")
        v.addWidget(self.paralelismo)
        v.addWidget(_rotulo("Mais de uma usa várias vezes mais memória; só entram juntas as fotos que a "
                            "memória livre comportar. Os pixels são os mesmos."))
        self.pouca_memoria = QCheckBox("Aceitar pouca memória (lento)")
        self.pouca_memoria.setToolTip("Converte mesmo com pouca memória livre, usando o arquivo de paginação do "
                                      "Windows. Vale só até fechar o programa.")
        v.addWidget(self.pouca_memoria)
        raiz.addWidget(grupo_lote)
        raiz.addStretch(1)

        (self.outra_pasta if config.pasta_destino else self.mesma_pasta).setChecked(True)
        self.botoes_modo[Modo(config.modo)].setChecked(True)
        self._modo_atual = Modo(config.modo)
        self._mostrar()
        self.ajustes.abrir(self._modo_atual is Modo.PERSONALIZADO)
        self.modos.idClicked.connect(self._trocar_modo)
        self.compressao.valueChanged.connect(lambda n: self.valor_compressao.setText(str(n)))
        self.metadados.toggled.connect(self._habilitar_pessoais)
        # quem mostra um resumo das opções acompanha qualquer mudança
        for combo in (self.algoritmo, self.balanco, self.espaco, self.altas_luzes, self.area, self.duplicados):
            combo.currentIndexChanged.connect(self._mudou)
        for sinal in (self.compressao.valueChanged, self.metadados.toggled, self.sem_pessoais.toggled,
                      self.mesma_pasta.toggled, self.pasta.textChanged):
            sinal.connect(self._mudou)
        self._mudou()

    # ------------------------------------------------------------------ resumos
    def _saida_do_modo(self, modo: Modo) -> str:
        espaco = opcoes_do_modo(modo, self._personalizado).espaco.nome.split(" (")[0]  # "ProPhoto RGB", sem "(ROMM)"
        return f"PNG de 16 bits · {espaco}"

    def _mudou(self, *_: object) -> None:
        if self._mostrando:
            return  # um aviso só, no fim da troca de modo
        if self.modo() is Modo.PERSONALIZADO:
            self._guardar_personalizado()
            self.botoes_modo[Modo.PERSONALIZADO].definir_resultado(self._saida_do_modo(Modo.PERSONALIZADO))
        metadados = ("sem metadados" if not self.metadados.isChecked() else
                     "metadados sem dados pessoais" if self.sem_pessoais.isChecked() else "metadados preservados")
        partes = (f"Demosaicing {self.algoritmo.currentText()}", f"balanço: {self.balanco.currentText().lower()}",
                  f"compressão {self.compressao.value()}", metadados)
        self.ajustes.resumo.setText("\u00a0· ".join(partes))  # o ponto nunca começa uma linha
        self.alterado.emit()

    def resumo_da_saida(self) -> str:
        """Uma linha: o que será gerado e onde."""
        pasta = self.opcoes_gravacao().pasta_destino
        onde = f"na pasta “{Path(pasta).name or pasta}”" if pasta else "na pasta do original"
        return f"Saída: {self._saida_do_modo(self.modo())}, {onde}"

    # ------------------------------------------------------------------ estado
    @staticmethod
    def _de_config(c: Configuracoes) -> OpcoesRevelacao:
        return OpcoesRevelacao(algoritmo=c.algoritmo, balanco=Balanco(c.balanco), espaco=EspacoCor[c.espaco],
                               altas_luzes=AltasLuzes(c.altas_luzes), area=Area(c.area))

    def modo(self) -> Modo:
        return _MODOS[self.modos.checkedId()][0]

    def definir_modo(self, modo: Modo) -> None:
        self.botoes_modo[modo].setChecked(True)
        self._trocar_modo()

    def _guardar_personalizado(self) -> None:
        self._personalizado = OpcoesRevelacao(
            algoritmo=self.algoritmo.currentData(), balanco=Balanco(self.balanco.currentData()),
            espaco=EspacoCor[self.espaco.currentData()], altas_luzes=AltasLuzes(self.altas_luzes.currentData()),
            area=Area(self.area.currentData()))
        self._compressao = self.compressao.value()
        self._metadados = self.metadados.isChecked()
        self._sem_pessoais = self.sem_pessoais.isChecked()

    def _habilitar_pessoais(self, *_: object) -> None:
        # Sem metadados não há o que remover: a caixa fica desativada (e o valor guardado, intacto).
        self.sem_pessoais.setEnabled(self.modo() is Modo.PERSONALIZADO and self.metadados.isChecked())

    def _trocar_modo(self, *_: object) -> None:
        if self._modo_atual is Modo.PERSONALIZADO:
            self._guardar_personalizado()  # preserva as escolhas antes de mostrar um modo fixo
        self._modo_atual = self.modo()
        self._mostrar()
        self.ajustes.abrir(self._modo_atual is Modo.PERSONALIZADO)
        self._mudou()

    def _mostrar(self) -> None:
        self._mostrando = True
        try:
            self._preencher_controles()
        finally:
            self._mostrando = False

    def _preencher_controles(self) -> None:
        modo = self.modo()
        o = opcoes_do_modo(modo, self._personalizado)
        personalizado = modo is Modo.PERSONALIZADO
        _escolher(self.algoritmo, o.algoritmo)
        _escolher(self.balanco, o.balanco.value)
        _escolher(self.espaco, o.espaco.name)
        _escolher(self.altas_luzes, o.altas_luzes.value)
        _escolher(self.area, o.area.value)
        self.compressao.setValue(self._compressao if personalizado else NIVEL_PADRAO)
        self.valor_compressao.setText(str(self.compressao.value()))
        self.metadados.setChecked(self._metadados if personalizado else True)
        self.sem_pessoais.setChecked(self._sem_pessoais if personalizado else False)
        for controle in (self.algoritmo, self.balanco, self.espaco, self.altas_luzes, self.area,
                         self.compressao, self.metadados):
            controle.setEnabled(personalizado)
        self._habilitar_pessoais()

    def _escolher_pasta(self) -> None:
        pasta = QFileDialog.getExistingDirectory(self, "Pasta de destino dos PNG", self.pasta.text())
        if pasta:
            self.definir_pasta(pasta)

    def definir_pasta(self, pasta: str) -> None:
        self.pasta.setText(pasta)
        (self.outra_pasta if pasta else self.mesma_pasta).setChecked(True)

    # ------------------------------------------------------------------ resultado
    def opcoes_revelacao(self) -> OpcoesRevelacao:
        if self.modo() is Modo.PERSONALIZADO:
            self._guardar_personalizado()
        return replace(opcoes_do_modo(self.modo(), self._personalizado),
                       ignorar_limite_memoria=self.pouca_memoria.isChecked())

    def opcoes_gravacao(self) -> OpcoesGravacao:
        if self.modo() is Modo.PERSONALIZADO:
            self._guardar_personalizado()
        personalizado = self.modo() is Modo.PERSONALIZADO
        pasta = self.pasta.text() if self.outra_pasta.isChecked() and self.pasta.text() else None
        return OpcoesGravacao(
            pasta_destino=pasta,
            compressao=self._compressao if personalizado else NIVEL_PADRAO,
            metadados=self._metadados if personalizado else True,
            duplicados=PoliticaDuplicados(self.duplicados.currentData()),
            # só vale com metadados: sem eles o PNG já não leva dado pessoal nenhum
            remover_dados_pessoais=personalizado and self._metadados and self._sem_pessoais,
        )

    def exportar(self, config: Configuracoes) -> None:
        if self.modo() is Modo.PERSONALIZADO:
            self._guardar_personalizado()
        p = self._personalizado
        config.modo = self.modo().value
        config.algoritmo, config.balanco, config.espaco = p.algoritmo, p.balanco.value, p.espaco.name
        config.altas_luzes, config.area = p.altas_luzes.value, p.area.value
        config.compressao, config.metadados = self._compressao, self._metadados
        config.remover_dados_pessoais = self._sem_pessoais
        config.pasta_destino = self.pasta.text() if self.outra_pasta.isChecked() else ""
        config.duplicados = self.duplicados.currentData()
        config.paralelismo = self.paralelismo.currentData()
