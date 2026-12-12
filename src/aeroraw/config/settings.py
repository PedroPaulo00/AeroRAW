"""Configurações persistidas em JSON (tema, modo e opções escolhidas na interface).

Regras:
- carregar nunca falha: valor ausente ou inválido volta ao padrão, campo a campo;
- "substituir" arquivos existentes NUNCA é lembrado entre sessões: é uma autorização que o
  usuário precisa dar de novo (D-30);
- "converter com pouca memória" também não é persistido (vale só para a sessão).
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Callable

from ..ia import endereco
from .paths import pasta_dados

log = logging.getLogger("aeroraw.config")

TEMAS = ("aero_claro", "aero_escuro", "simplificado")
VIDROS = ("desfoque", "translucido", "opaco")  # moldura da janela (D-39)


@dataclass
class Configuracoes:
    tempo_limite_inspecao_s: float = 120.0
    tempo_limite_metadados_s: float = 60.0
    # --- interface (Etapa 6) ---
    tema: str = "aero_claro"
    vidro: str = "desfoque"          # a ESCOLHA; a troca automática para opaco não é gravada
    modo: str = "fidelidade_maxima"
    # escolhas do modo Personalizado
    algoritmo: str = "AHD"
    balanco: str = "camera"
    espaco: str = "PROPHOTO"
    altas_luzes: str = "recortar"
    area: str = "recorte_da_camera"
    compressao: int = 6
    metadados: bool = True
    remover_dados_pessoais: bool = False   # Etapa 8 (D-09)
    # destino
    pasta_destino: str = ""          # "" = a mesma pasta do CR2
    duplicados: str = "renomear"
    pasta_ultima_abertura: str = ""
    # --- lote (Etapa 7) ---
    paralelismo: int = 1             # conversões simultâneas; 1 = o mais econômico (D-12)
    # --- triagem (Etapa 13) ---
    sensibilidade: str = "media"
    # --- avaliação por IA local (Etapa 14): desligada por padrão (D-46) ---
    ia_ativada: bool = False
    ia_endereco: str = endereco.PADRAO
    ia_modelo: str = ""


def _tempo(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0


def _um_de(*opcoes: str) -> Callable[[Any], bool]:
    return lambda v: isinstance(v, str) and v in opcoes


def _texto(v: Any) -> bool:
    return isinstance(v, str)


# Valores aceitos por campo (os mesmos dos enums de config/modes e core; há teste que confere)
_VALIDOS: dict[str, Callable[[Any], bool]] = {
    "tempo_limite_inspecao_s": _tempo,
    "tempo_limite_metadados_s": _tempo,
    "tema": _um_de(*TEMAS),
    "vidro": _um_de(*VIDROS),
    "modo": _um_de("fidelidade_maxima", "compatibilidade", "personalizado"),
    "algoritmo": _um_de("AHD", "DHT", "AAHD", "DCB", "PPG", "VNG", "LINEAR"),
    "balanco": _um_de("camera", "luz_do_dia", "automatico"),
    "espaco": _um_de("SRGB", "ADOBE_RGB", "PROPHOTO"),
    "altas_luzes": _um_de("recortar", "preservar_sinal"),
    "area": _um_de("recorte_da_camera", "area_visivel_total"),
    "compressao": lambda v: type(v) is int and 0 <= v <= 9,
    "metadados": lambda v: type(v) is bool,
    "remover_dados_pessoais": lambda v: type(v) is bool,
    "pasta_destino": _texto,
    "duplicados": _um_de("renomear", "pular"),  # "substituir" não é lembrado
    "pasta_ultima_abertura": _texto,
    "paralelismo": lambda v: type(v) is int and 1 <= v <= 4,
    "sensibilidade": _um_de("baixa", "media", "alta"),
    "ia_ativada": lambda v: type(v) is bool,
    "ia_endereco": endereco.valido,  # só este computador: um arquivo alterado volta ao padrão
    "ia_modelo": lambda v: isinstance(v, str) and len(v) <= 200 and v.isprintable(),
}


def caminho_configuracoes() -> Path:
    return pasta_dados() / "config.json"


def carregar(caminho: Path | None = None) -> Configuracoes:
    """Nunca falha: arquivo ausente, ilegível ou com valores inválidos usa os padrões."""
    caminho = caminho or caminho_configuracoes()
    config = Configuracoes()
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return config
    except (OSError, ValueError) as e:
        log.warning("Configurações ilegíveis (%s); usando padrões.", e)
        return config
    if not isinstance(dados, dict):
        return config
    for campo in fields(config):
        valor = dados.get(campo.name)
        if valor is not None and _VALIDOS[campo.name](valor):
            setattr(config, campo.name, float(valor) if _VALIDOS[campo.name] is _tempo else valor)
    return config


def salvar(config: Configuracoes, caminho: Path | None = None) -> None:
    """Grava de forma atômica para não deixar um JSON pela metade."""
    caminho = caminho or caminho_configuracoes()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = asdict(config)
    if dados["duplicados"] == "substituir":
        dados["duplicados"] = "renomear"
    temporario = caminho.with_suffix(".tmp")
    temporario.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporario, caminho)
