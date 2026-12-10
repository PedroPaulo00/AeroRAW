"""Recursos compartilhados dos testes."""
from __future__ import annotations

import os
import struct
import sys
import time
import traceback
from pathlib import Path

import pytest

# Testes da interface sem abrir janelas na tela (precisa vir antes de qualquer uso do Qt)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RAIZ = Path(__file__).resolve().parent.parent
CORPUS = RAIZ / "tests" / "corpus"


def arquivo_do_corpus(nome: str) -> Path:
    caminho = CORPUS / nome
    if not caminho.exists():
        pytest.skip(f"{nome} ausente: rode python tools/baixar_corpus.py")
    return caminho


def montar_cr2_sintetico(fluxo_raw: bytes = b"\xff\xd8\xff\xc4" + bytes(200) + b"\xff\xd9") -> bytes:
    """Contêiner CR2 mínimo e válido (um IFD com o bloco RAW). Não contém imagem real."""
    pos_ifd, n = 16, 2
    pos_dados = pos_ifd + 2 + 12 * n + 4
    cabecalho = b"II*\x00" + struct.pack("<I", pos_ifd) + b"CR\x02\x00" + struct.pack("<I", pos_ifd)
    ifd = (
        struct.pack("<H", n)
        + struct.pack("<HHII", 0x0111, 4, 1, pos_dados)
        + struct.pack("<HHII", 0x0117, 4, 1, len(fluxo_raw))
        + struct.pack("<I", 0)
    )
    return cabecalho + ifd + fluxo_raw


@pytest.fixture(autouse=True)
def sem_excecoes_nos_eventos(monkeypatch):
    """O Qt só IMPRIME exceções ocorridas em eventos e sinais; aqui elas reprovam o teste."""
    ocorridas: list[str] = []
    monkeypatch.setattr(sys, "excepthook",
                        lambda tipo, valor, rastro: ocorridas.append("".join(
                            traceback.format_exception(tipo, valor, rastro))))
    yield
    assert not ocorridas, f"exceção num evento do Qt: {ocorridas[0]}"


@pytest.fixture(scope="session", autouse=True)
def dados_da_sessao(tmp_path_factory):
    """Vale também para os preparos de módulo, que rodam ANTES do desvio feito a cada teste.

    Sem isto, a conversão preparada por ``test_interface_corpus`` ia para o histórico real (Etapa U5).
    """
    with pytest.MonkeyPatch.context() as m:
        m.setenv("AERORAW_DADOS", str(tmp_path_factory.mktemp("dados_da_sessao")))
        yield


@pytest.fixture(autouse=True)
def dados_isolados(tmp_path_factory, monkeypatch):
    """Nenhum teste escreve nas configurações/logs reais do usuário."""
    monkeypatch.setenv("AERORAW_DADOS", str(tmp_path_factory.mktemp("dados")))


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def esperar(condicao, limite=60.0):
    """Processa os eventos do Qt até a condição valer (ou falha após ``limite`` segundos)."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    fim = time.monotonic() + limite
    while True:
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        if condicao():
            return
        assert time.monotonic() < fim, "tempo esgotado esperando a interface"
        time.sleep(0.01)
