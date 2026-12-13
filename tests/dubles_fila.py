"""Conversões falsas para testar a fila. Rodam no processo de trabalho (funções de módulo).

O comportamento vem do começo do nome do arquivo. Cada execução anota início e fim em
``eventos.log`` na pasta do "CR2", para os testes conferirem ordem e simultaneidade.
"""
from __future__ import annotations

import msvcrt
import os
import time
from pathlib import Path
from types import SimpleNamespace

from aeroraw.core import progresso
from aeroraw.core.errors import ConversaoCancelada, MemoriaInsuficiente
from aeroraw.core.gravacao import caminho_destino
from aeroraw.jobs.tasks import SaidaConversao


def _anotar(cr2: str, texto: str) -> None:
    # No Windows, o modo "a" do Python vai ao fim do arquivo e só depois escreve: dois processos de trabalho
    # anotando juntos sobrescreviam a linha um do outro (medido na Etapa 16: 4 processos, 8000 linhas, ~2700
    # perdidas), e a falta de um "inicio" reprovava o teste de vez em quando. A trava no byte 0 põe as anotações
    # em fila; `LK_LOCK` tenta de novo por até 10 s antes de desistir.
    with open(Path(cr2).parent / "eventos.log", "ab") as f:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        try:
            f.seek(0, os.SEEK_END)
            f.write(f"{time.time():.4f} {texto} {Path(cr2).name}\n".encode("utf-8"))
            f.flush()
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def _saida(cr2, og, resultado, erro=None, png=None) -> SaidaConversao:
    relatorio = {"resultado": resultado, "data_hora": "2026-01-02T03:04:05",
                 "original": {"caminho": str(cr2)}, "politica": og.duplicados.value}
    if erro is not None:
        relatorio["erro"] = erro
    publicado = SimpleNamespace(caminho_png=str(png)) if png else None
    return SaidaConversao(publicado, relatorio, None, erro)


def converter(cr2, orv, og, nucleos=None) -> SaidaConversao:
    nome = Path(cr2).name
    _anotar(cr2, "inicio")
    (Path(cr2).parent / (nome + ".nucleos")).write_text(str(nucleos))
    try:
        if nome.startswith("queda"):
            os._exit(7)
        if nome.startswith("teimoso"):  # ignora o cancelamento e deixa um parcial para trás
            final = caminho_destino(cr2, og.pasta_destino)
            final.with_name(f"{final.name}.{os.getpid()}-abc.partial").write_bytes(b"x")
            time.sleep(60)
        if nome.startswith("caido"):  # deixa um parcial com o PID deste processo e cai
            final = caminho_destino(cr2, og.pasta_destino)
            final.with_name(f"{final.name}.{os.getpid()}-abc.partial").write_bytes(b"x")
            os._exit(7)
        if nome.startswith("lento"):
            for passo in range(200):
                progresso.informar("Trabalhando", passo / 200)
                if progresso.cancelamento_pedido():
                    erro = ConversaoCancelada().para_dict()
                    return _saida(cr2, og, "cancelado", erro)
                time.sleep(0.05)
        if nome.startswith("memoria") and not (Path(cr2).parent / (nome + ".ja")).exists():
            (Path(cr2).parent / (nome + ".ja")).write_text("")
            time.sleep(0.5)
            return _saida(cr2, og, "falha", MemoriaInsuficiente().para_dict())
        if nome.startswith("falha"):
            return _saida(cr2, og, "falha", {"codigo": "falha_decodificacao", "mensagem": "x", "detalhe": ""})
        time.sleep(0.4)
        progresso.informar("Publicando", 0.99)
        return _saida(cr2, og, "aprovado", png=caminho_destino(cr2, og.pasta_destino))
    finally:
        _anotar(cr2, "fim")


def passos(quantidade: int, pausa: float = 0.0) -> str:
    for i in range(quantidade):
        progresso.informar("Passo", (i + 1) / quantidade)
        time.sleep(pausa)
    return "pronto"


def esperar_cancelamento(limite_s: float = 20.0) -> str:
    fim = time.monotonic() + limite_s
    progresso.informar("Esperando", 0.5)
    while time.monotonic() < fim:
        progresso.verificar_cancelamento()
        time.sleep(0.02)
    return "ninguém cancelou"
