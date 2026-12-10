"""Histórico local de conversões em SQLite (D-35). Nada sai do computador.

Guarda um resumo por conversão tentada; o relatório completo continua no JSON apontado pela linha.
Fotos canceladas antes de começar não são conversões e não entram.

Uma falha no histórico nunca transforma uma conversão boa em falha: ``registrar`` só anota no
registro de erros. Um banco ilegível não é apagado nem substituído automaticamente.
"""
from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from ..config.paths import pasta_dados
from ..core.errors import FalhaInesperada

log = logging.getLogger("aeroraw.historico")

LIMITE_LISTAGEM = 500

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS conversoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data_hora TEXT NOT NULL,
    resultado TEXT NOT NULL,
    cr2 TEXT NOT NULL,
    png TEXT,
    largura INTEGER,
    altura INTEGER,
    tamanho_cr2 INTEGER,
    tamanho_png INTEGER,
    espaco TEXT,
    tempo_s REAL,
    mensagem TEXT,
    relatorio TEXT
)
"""


@dataclass(frozen=True)
class Registro:
    id: int
    data_hora: str
    resultado: str                 # aprovado | pulado | cancelado | falha
    cr2: str
    png: str | None
    largura: int | None
    altura: int | None
    tamanho_cr2: int | None
    tamanho_png: int | None
    espaco: str | None
    tempo_s: float | None
    mensagem: str | None
    relatorio: str | None          # caminho do JSON completo


_COLUNAS = tuple(f.name for f in fields(Registro))[1:]


def caminho_historico() -> Path:
    return pasta_dados() / "historico.db"


def _abrir(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho, timeout=10)  # conversões simultâneas esperam a vez
    try:
        conexao.execute(_ESQUEMA)
    except BaseException:
        conexao.close()
        raise
    return conexao


def registrar(relatorio: dict[str, Any], caminho_relatorio: str | None, caminho: Path | None = None) -> bool:
    """Acrescenta a linha resumida de um relatório (aprovado, pulado, cancelado ou falha)."""
    try:
        png = relatorio.get("png", {})
        valores = {
            "data_hora": relatorio["data_hora"],
            "resultado": relatorio["resultado"],
            "cr2": relatorio["original"]["caminho"],
            "png": png.get("caminho"),
            "largura": png.get("largura"),
            "altura": png.get("altura"),
            "tamanho_cr2": relatorio["original"].get("tamanho_bytes"),
            "tamanho_png": png.get("tamanho_bytes"),
            "espaco": relatorio.get("revelacao", {}).get("espaco_cor"),
            "tempo_s": relatorio.get("desempenho", {}).get("tempos_s", {}).get("total"),
            "mensagem": relatorio.get("erro", {}).get("mensagem"),
            "relatorio": caminho_relatorio,
        }
        sql = (f"INSERT INTO conversoes ({', '.join(_COLUNAS)}) "
               f"VALUES ({', '.join(':' + c for c in _COLUNAS)})")
        with closing(_abrir(caminho or caminho_historico())) as conexao, conexao:
            conexao.execute(sql, valores)
        return True
    except (sqlite3.Error, OSError, KeyError, AttributeError):
        log.exception("Não foi possível registrar a conversão no histórico")
        return False


def listar(limite: int = LIMITE_LISTAGEM, caminho: Path | None = None) -> list[Registro]:
    """As conversões mais recentes primeiro, pela data e hora mostradas (a do início).

    A ordem de gravação não serve: em paralelo, uma foto pode começar depois e terminar antes.
    """
    caminho = caminho or caminho_historico()
    if not caminho.exists():
        return []
    try:
        with closing(_abrir(caminho)) as conexao:
            linhas = conexao.execute(
                f"SELECT id, {', '.join(_COLUNAS)} FROM conversoes ORDER BY data_hora DESC, id DESC LIMIT ?", (limite,)).fetchall()
    except (sqlite3.Error, OSError) as e:
        raise FalhaInesperada("Não foi possível ler o histórico local.", f"{caminho}: {e}") from e
    return [Registro(*linha) for linha in linhas]


def limpar(caminho: Path | None = None) -> int:
    """Apaga as linhas do histórico (não apaga PNGs, CR2 nem os relatórios JSON)."""
    caminho = caminho or caminho_historico()
    if not caminho.exists():
        return 0
    try:
        with closing(_abrir(caminho)) as conexao, conexao:
            return conexao.execute("DELETE FROM conversoes").rowcount
    except (sqlite3.Error, OSError) as e:
        raise FalhaInesperada("Não foi possível limpar o histórico local.", f"{caminho}: {e}") from e
