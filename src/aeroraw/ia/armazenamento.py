"""Avaliações guardadas na pasta de dados do programa (D-46). Leve: só a biblioteca padrão.

Um arquivo por foto, com o SHA-256 do CR2 no nome: a avaliação acompanha a foto mesmo que ela mude de
pasta, e não vale para um arquivo diferente com o mesmo nome. O que está no disco pode ter sido
alterado: é lido como dado de fora (tamanho limitado, mesma conferência da resposta do modelo) e
qualquer problema só faz a avaliação ser ignorada, com aviso no registro.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from ..config.paths import pasta_dados
from ..core.errors import IARespostaInvalida
from .resultado import Avaliacao, de_dados, para_dados, texto_seguro

log = logging.getLogger("aeroraw.ia")

VERSAO = 1
_LIMITE_ARQUIVO = 128 * 1024
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _caminho(sha256: str) -> Path:
    if not _SHA256.fullmatch(sha256):
        raise ValueError("SHA-256 inválido")
    return pasta_dados() / "avaliacoes" / f"{sha256}.json"


def salvar(sha256: str, nome_do_arquivo: str, avaliacao: Avaliacao) -> Path:
    """Substitui a avaliação anterior da mesma foto (é um dado do próprio programa)."""
    destino = _caminho(sha256)
    destino.parent.mkdir(parents=True, exist_ok=True)
    dados = {"versao": VERSAO, "arquivo": nome_do_arquivo, "data": avaliacao.data, "modelo": avaliacao.modelo,
             "finalidade": avaliacao.finalidade, "resposta": para_dados(avaliacao)}
    temporario = destino.with_name(f"{destino.stem}.{os.getpid()}.tmp")
    try:
        temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporario, destino)
    except OSError:
        temporario.unlink(missing_ok=True)  # não deixa o temporário para trás
        raise
    return destino


def carregar(sha256: str) -> Avaliacao | None:
    """Nunca falha: ausente, ilegível, grande demais ou fora do formato é ``None``."""
    caminho = _caminho(sha256)
    try:
        with caminho.open("rb") as f:
            bruto = f.read(_LIMITE_ARQUIVO + 1)
    except FileNotFoundError:
        return None
    except OSError as e:
        log.warning("Avaliação ilegível (%s): %s", e, caminho.name)
        return None
    try:
        if len(bruto) > _LIMITE_ARQUIVO:
            raise ValueError("arquivo grande demais")
        dados = json.loads(bruto.decode("utf-8"))
        if not isinstance(dados, dict) or dados.get("versao") != VERSAO:
            raise ValueError("versão desconhecida")
        extras = {c: texto_seguro(dados.get(c, ""), c, False) for c in ("modelo", "finalidade", "data")}
        return de_dados(dados.get("resposta"), **extras)
    except (ValueError, RecursionError, IARespostaInvalida) as e:
        log.warning("Avaliação ignorada (%s): %s", getattr(e, "detalhe", "") or e, caminho.name)
        return None
