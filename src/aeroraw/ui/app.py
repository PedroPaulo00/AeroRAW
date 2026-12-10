"""Inicialização da interface."""
from __future__ import annotations

import logging
import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

from ..logging_setup import configurar_logs
from .auxiliares import avisar
from .janela import JanelaPrincipal

log = logging.getLogger("aeroraw.interface")


def _registrar_falhas() -> None:
    """Erro inesperado na interface: vai para o registro local e é mostrado (nada é enviado)."""
    mostrando = False

    def tratar(tipo, valor, rastro) -> None:
        log.error("Erro não tratado:\n%s", "".join(traceback.format_exception(tipo, valor, rastro)))
        nonlocal mostrando
        if QApplication.instance() is None or mostrando:
            return  # um erro por vez: um defeito que se repete não empilha janelas
        mostrando = True
        texto = f"{valor}\n\nDetalhes no arquivo de registro (logs)."
        try:
            avisar(QApplication.activeWindow(), "Ocorreu um erro inesperado", texto)
        except Exception:  # o defeito pode estar justamente na nossa janela: a do Qt não depende dela
            log.exception("A mensagem de erro não pôde ser mostrada")
            QMessageBox.critical(None, "AeroRAW Converter", f"Ocorreu um erro inesperado: {texto}")
        finally:
            mostrando = False

    sys.excepthook = tratar


def executar(argv: list[str]) -> int:
    configurar_logs()
    app = QApplication(["AeroRAW", *argv])
    app.setApplicationName("AeroRAW Converter")
    _registrar_falhas()
    janela = JanelaPrincipal()
    janela.show()
    if argv:
        janela.adicionar(argv)  # arquivos passados na linha de comando
    codigo = app.exec()
    janela.encerrar()
    return codigo
