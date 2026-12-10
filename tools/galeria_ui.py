"""Galeria dos componentes visuais (``aeroraw/ui/aero``): inspeção e capturas, sem CR2.

Uso:
    .venv\\Scripts\\python -X utf8 tools\\galeria_ui.py                      # abre a janela
    .venv\\Scripts\\python -X utf8 tools\\galeria_ui.py --captura PASTA [--escala 1.5]   # um PNG por tema

As capturas são feitas sem mostrar a janela na tela. ``--escala`` simula a escala do Windows
(1 = 100%, 2 = 200%), ignorando a do monitor.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def montar():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
        QListWidget, QListWidgetItem, QProgressBar, QPushButton, QRadioButton, QSlider, QTableWidget,
        QTableWidgetItem, QVBoxLayout, QWidget,
    )

    from aeroraw.ui import icones, temas
    from aeroraw.ui.aero import orbes
    from aeroraw.ui.aero.botoes import BotaoOrbe

    temas.aplicar_tema(QApplication.instance(), "aero_claro")  # a fonte vem antes dos componentes
    janela = QWidget()
    janela.setObjectName("fundo")
    janela.setWindowTitle("Galeria — AeroRAW")
    raiz = QVBoxLayout(janela)
    raiz.setContentsMargins(0, 0, 0, 12)

    topo = QFrame()
    topo.setObjectName("cabecalho")
    h = QHBoxLayout(topo)
    logo = QLabel()
    titulo = QLabel("AeroRAW Converter")
    titulo.setObjectName("titulo")
    tema = QComboBox()
    for t in temas.TEMAS.values():
        tema.addItem(t.nome, t.chave)
    for w in (logo, titulo):
        h.addWidget(w)
    h.addStretch(1)
    h.addWidget(tema)
    raiz.addWidget(topo)

    def grupo(nome: str) -> tuple[QGroupBox, QVBoxLayout]:
        g = QGroupBox(nome)
        return g, QVBoxLayout(g)

    grade = QGridLayout()
    grade.setContentsMargins(12, 0, 12, 0)
    raiz.addLayout(grade, 1)

    g, v = grupo("Orbes (72) e logo")
    h = QHBoxLayout()
    for material, simbolo in zip(orbes.MATERIAIS, ("adicionar", "converter", "cancelar", "comparar")):
        b = BotaoOrbe(material.capitalize(), material, simbolo, 72, abaixo=True)
        h.addWidget(b)
    grandes = QLabel()
    h.addWidget(grandes)
    v.addLayout(h)
    grade.addWidget(g, 0, 0)

    g, v = grupo("BotaoOrbe (40): normal, desativado, foco pelo teclado")
    acoes = (("Adicionar fotos", orbes.SAFIRA, "foto"), ("Pasta", orbes.SAFIRA, "pasta"),
             ("Converter todas", orbes.LIMA, "converter"), ("Cancelar", orbes.AMBAR, "cancelar"),
             ("Comparar", orbes.OBSIDIANA, "comparar"), ("Relatório", orbes.OBSIDIANA, "relatorio"),
             ("Histórico", orbes.OBSIDIANA, "historico"), ("Remover", orbes.OBSIDIANA, "remover"))
    em_orbes = QGridLayout()
    janela.com_foco = None
    for i, (texto, material, simbolo) in enumerate(acoes):
        b = BotaoOrbe(texto, material, simbolo, 40)
        b.setEnabled(texto not in ("Comparar", "Cancelar"))
        if texto == "Converter todas":
            janela.com_foco = b
        em_orbes.addWidget(b, i // 4, i % 4, Qt.AlignmentFlag.AlignLeft)
    v.addLayout(em_orbes)
    grade.addWidget(g, 0, 1, 1, 2)

    g, v = grupo("Botões convencionais")
    linha = QHBoxLayout()
    janela.icones_nos_botoes = []
    for texto, nome, objeto, ativo in (("Escolher…", "pasta", "", True), ("Relatório", "relatorio", "", True),
                                       ("Desativado", "comparar", "", False),
                                       ("Converter", "converter", "primario", True),
                                       ("Converter", "converter", "primario", False)):
        b = QPushButton(texto)
        b.setObjectName(objeto)
        b.setEnabled(ativo)
        janela.icones_nos_botoes.append((b, nome))
        linha.addWidget(b)
    linha.addStretch(1)
    v.addLayout(linha)
    v.addWidget(QLabel("Ícones a 16, 24, 32 e 48:"))
    janela.faixa = QLabel()
    v.addWidget(janela.faixa)
    grade.addWidget(g, 1, 0, 1, 2)

    g, v = grupo("Campos")
    for texto, ativo, leitura in (("IMG_0001.png", True, False), ("", True, False), (r"D:\Fotos\PNG", True, True),
                                  ("Desativado", False, False)):
        campo = QLineEdit(texto)
        campo.setPlaceholderText("nenhuma pasta escolhida")
        campo.setEnabled(ativo)
        campo.setReadOnly(leitura)
        v.addWidget(campo)
    linha = QHBoxLayout()
    for ativo in (True, False):
        c = QComboBox()
        c.addItems(["ProPhoto RGB (ROMM)", "Adobe RGB", "sRGB"])
        c.setEnabled(ativo)
        linha.addWidget(c)
    v.addLayout(linha)
    for ativo in (True, False):
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(0, 9)
        s.setValue(6)
        s.setEnabled(ativo)
        v.addWidget(s)
    grade.addWidget(g, 1, 2, 2, 1)

    g, v = grupo("Escolhas e andamento")
    linhas = QGridLayout()
    for i, (tipo, texto) in enumerate(((QRadioButton, "Fidelidade Máxima"), (QRadioButton, "Compatibilidade"),
                                       (QCheckBox, "Preservar metadados"), (QCheckBox, "Remover dados pessoais"))):
        for j, (ativo, marcado) in enumerate(((True, i % 2 == 0), (False, i % 2 == 0))):
            w = tipo(texto)
            w.setAutoExclusive(False)
            w.setChecked(marcado)
            w.setEnabled(ativo)
            linhas.addWidget(w, i, j)
    v.addLayout(linhas)
    for valor in (0, 38, 100):
        p = QProgressBar()
        p.setValue(valor)
        p.setTextVisible(False)
        v.addWidget(p)
    for situacao, texto in (("ok", "Convertida e verificada"), ("aviso", "Cancelada antes de começar"),
                            ("erro", "O arquivo está corrompido"), (None, "Texto comum")):
        r = QLabel(texto)
        r.setProperty("situacao", situacao)
        v.addWidget(r)
    r = QLabel("Texto secundário: a compressão muda só o tamanho do arquivo.")
    r.setProperty("fraco", True)
    v.addWidget(r)
    grade.addWidget(g, 2, 0)

    g, v = grupo("Lista, tabela e visor")
    janela.lista = QListWidget()
    for i in range(12):
        janela.lista.addItem(QListWidgetItem(f"IMG_{i:04d}.CR2"))
    janela.lista.setCurrentRow(1)
    janela.lista.setMaximumHeight(120)
    v.addWidget(janela.lista)
    tabela = QTableWidget(3, 3)
    tabela.setHorizontalHeaderLabels(["Data", "Foto", "Resultado"])
    tabela.setAlternatingRowColors(True)
    tabela.verticalHeader().hide()
    for i in range(3):
        for j, t in enumerate(("10/12/2026", f"IMG_{i:04d}.CR2", "Convertida")):
            tabela.setItem(i, j, QTableWidgetItem(t))
    tabela.selectRow(1)
    tabela.setMaximumHeight(130)
    v.addWidget(tabela)
    visor = QLabel("Visor: cinza neutro")
    visor.setObjectName("visor")
    visor.setAlignment(Qt.AlignmentFlag.AlignCenter)
    visor.setMinimumHeight(60)
    v.addWidget(visor)
    grade.addWidget(g, 2, 1)

    def aplicar(chave: str) -> None:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainter, QPixmap

        from aeroraw.ui.aero import marca

        temas.aplicar_tema(QApplication.instance(), chave)
        tema.blockSignals(True)
        tema.setCurrentIndex(tema.findData(chave))
        tema.blockSignals(False)
        lustro, dens = temas.TEMAS[chave].lustro, janela.devicePixelRatioF()
        logo.setPixmap(marca.pixmap(40, dens))
        grandes.setPixmap(marca.pixmap(96, dens))
        for b, nome in janela.icones_nos_botoes:
            b.setIcon(icones.icone(nome, lustro))
        nomes = ("app", *icones.MATERIAL, "erro")
        faixa = QPixmap(round(54 * len(nomes) * dens), round(130 * dens))
        faixa.fill(Qt.GlobalColor.transparent)
        p = QPainter(faixa)
        y = 0
        for t in (16, 24, 32, 48):
            lado = round(t * dens)
            for i, nome in enumerate(nomes):
                x = round(i * max(t + 6, 22) * dens)
                p.drawPixmap(QRectF(x, y, lado, lado).toRect(), icones.pixmap(nome, lado, lustro))
            y += round((t + 3) * dens)
        p.end()
        faixa.setDevicePixelRatio(dens)
        janela.faixa.setPixmap(faixa)

    tema.currentIndexChanged.connect(lambda _: aplicar(tema.currentData()))
    janela.aplicar = aplicar
    aplicar("aero_claro")
    return janela


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--captura", type=Path)
    a.add_argument("--escala", type=float)
    args = a.parse_args()
    if args.escala:
        os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
        os.environ["QT_SCALE_FACTOR"] = str(args.escala)
        os.environ["QT_FONT_DPI"] = "96"

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    janela = montar()
    if args.captura is None:
        janela.show()
        return app.exec()
    args.captura.mkdir(parents=True, exist_ok=True)
    janela.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    janela.resize(1180, 820)
    janela.show()
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFocusEvent

    from aeroraw.ui.temas import TEMAS

    for chave in TEMAS:
        janela.aplicar(chave)
        app.sendEvent(janela.com_foco, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
        app.processEvents()
        destino = args.captura / f"galeria_{chave}_{round(janela.devicePixelRatioF() * 100)}.png"
        janela.grab().save(str(destino))
        print(destino, janela.size().toTuple())
    return 0


if __name__ == "__main__":
    sys.exit(main())
