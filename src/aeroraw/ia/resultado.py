"""Conferência da resposta do modelo (D-46). Leve: só a biblioteca padrão.

A resposta é dado de fora: vem de um programa que o AeroRAW não controla. Tudo tem tipo, faixa e
tamanho conferidos; o que não bate vira ``IARespostaInvalida``, nunca um valor inventado ou ajustado.
Os textos são para mostrar como texto puro (nunca HTML).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

from ..core.errors import IARespostaInvalida
from .prompt import CRITERIOS, NIVEIS_DE_CONFIANCA

LIMITE_RESPOSTA = 64 * 1024  # caracteres do JSON inteiro
LIMITE_TEXTO = 800           # de cada campo; o excesso é cortado com reticências
_MINIMO_DE_CRITERIOS = 3     # com menos notas que isso, a média não representa a foto


@dataclass(frozen=True)
class ModeloIA:
    """Um modelo do servidor local. Aqui, e não no cliente: a janela o recebe sem carregar a rede."""

    nome: str
    visao: bool | None  # None: o servidor não informa
    motivo: str = ""    # por que não pode ser usado; vazio se pode

    @property
    def utilizavel(self) -> bool:
        return not self.motivo


@dataclass(frozen=True)
class Criterio:
    chave: str
    nome: str
    peso: int
    nota: float | None  # None: não se aplica (o peso é redistribuído)
    justificativa: str


@dataclass(frozen=True)
class Avaliacao:
    genero: str
    assunto: str
    intencao: str
    finalidade_presumida: str
    criterios: tuple[Criterio, ...]
    ponto_forte: str
    limitacao: str
    melhoria: str
    confianca: str               # "alta", "média" ou "baixa"
    confianca_explicacao: str
    # preenchidos por quem pediu a avaliação
    modelo: str = ""
    finalidade: str = ""         # a que o usuário informou
    data: str = ""               # ISO 8601, hora local

    @property
    def nota_geral(self) -> float:
        """Média ponderada dos critérios que se aplicam, com uma casa (metade arredonda para cima)."""
        usados = [(c.peso, c.nota) for c in self.criterios if c.nota is not None]
        media = sum(p * n for p, n in usados) / sum(p for p, _ in usados)
        return math.floor(media * 10 + 0.5 + 1e-9) / 10

    @property
    def redistribuidos(self) -> tuple[str, ...]:
        """Nomes dos critérios sem nota."""
        return tuple(c.nome for c in self.criterios if c.nota is None)


def _recusar(motivo: str) -> IARespostaInvalida:
    return IARespostaInvalida(detalhe=motivo)


def texto_seguro(valor: object, campo: str, obrigatorio: bool = True) -> str:
    if not isinstance(valor, str):
        raise _recusar(f"{campo}: não é texto")
    limpo = "".join(c if c.isprintable() or c == "\n" else " " for c in valor).strip()
    if obrigatorio and not limpo:
        raise _recusar(f"{campo}: vazio")
    return limpo if len(limpo) <= LIMITE_TEXTO else limpo[:LIMITE_TEXTO - 1].rstrip() + "…"


def texto_longo(valor: str, limite: int = 4000) -> str:
    """Texto livre do modelo (a comparação), limpo e com tamanho limitado."""
    limpo = "".join(c if c.isprintable() or c == "\n" else " " for c in valor).strip()
    if not limpo:
        raise _recusar("resposta vazia")
    return limpo if len(limpo) <= limite else limpo[:limite - 1].rstrip() + "…"


def _nota(valor: object, campo: str) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, str):  # "7" ou "7,5": modelos pequenos às vezes mandam o número como texto
        try:
            valor = float(valor.strip().replace(",", ".").removesuffix("/10"))
        except ValueError:
            raise _recusar(f"{campo}: nota não é número") from None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise _recusar(f"{campo}: nota não é número")
    if not 0 <= valor <= 10:  # também recusa NaN e infinito
        raise _recusar(f"{campo}: nota fora de 0 a 10")
    return round(float(valor), 1)


def _objeto(valor: object, campo: str) -> dict:
    if not isinstance(valor, dict):
        raise _recusar(f"{campo}: não é um objeto")
    return valor


def de_dados(dados: object, **extras: str) -> Avaliacao:
    """Valida o objeto já lido (da resposta do modelo ou de um arquivo guardado)."""
    d = _objeto(dados, "resposta")
    criterios_brutos = _objeto(d.get("criterios"), "criterios")
    criterios = []
    for chave, nome, peso in CRITERIOS:
        c = _objeto(criterios_brutos.get(chave), chave)
        if "nota" not in c:
            raise _recusar(f"{chave}: sem nota")
        criterios.append(Criterio(chave, nome, peso, _nota(c["nota"], chave),
                                  texto_seguro(c.get("justificativa"), f"{chave}.justificativa")))
    if sum(c.nota is not None for c in criterios) < _MINIMO_DE_CRITERIOS:
        raise _recusar("critérios com nota insuficientes")
    confianca = _objeto(d.get("confianca"), "confianca")
    nivel = texto_seguro(confianca.get("nivel"), "confianca.nivel").lower()
    nivel = "média" if nivel == "media" else nivel
    if nivel not in NIVEIS_DE_CONFIANCA:
        raise _recusar("confianca.nivel desconhecido")
    return Avaliacao(
        genero=texto_seguro(d.get("genero"), "genero"),
        assunto=texto_seguro(d.get("assunto"), "assunto"),
        intencao=texto_seguro(d.get("intencao"), "intencao"),
        finalidade_presumida=texto_seguro(d.get("finalidade_presumida"), "finalidade_presumida", False),
        criterios=tuple(criterios),
        ponto_forte=texto_seguro(d.get("ponto_forte"), "ponto_forte"),
        limitacao=texto_seguro(d.get("limitacao"), "limitacao"),
        melhoria=texto_seguro(d.get("melhoria"), "melhoria"),
        confianca=nivel,
        confianca_explicacao=texto_seguro(confianca.get("explicacao"), "confianca.explicacao", False),
        **extras,
    )


def para_dados(a: Avaliacao) -> dict:
    """O mesmo formato que ``de_dados`` lê. A nota geral não é guardada: é sempre recalculada."""
    return {
        "genero": a.genero, "assunto": a.assunto, "intencao": a.intencao,
        "finalidade_presumida": a.finalidade_presumida,
        "criterios": {c.chave: {"nota": c.nota, "justificativa": c.justificativa} for c in a.criterios},
        "ponto_forte": a.ponto_forte, "limitacao": a.limitacao, "melhoria": a.melhoria,
        "confianca": {"nivel": a.confianca, "explicacao": a.confianca_explicacao},
    }


def interpretar(resposta: str, **extras: str) -> Avaliacao:
    """Do texto que o modelo devolveu à avaliação conferida."""
    if len(resposta) > LIMITE_RESPOSTA:
        raise _recusar("resposta longa demais")
    inicio, fim = resposta.find("{"), resposta.rfind("}")  # alguns modelos cercam o JSON com ``` ou frases
    if inicio < 0 or fim < inicio:
        raise _recusar("sem JSON na resposta")
    try:
        dados = json.loads(resposta[inicio:fim + 1])
    except (ValueError, RecursionError) as e:
        raise _recusar(f"JSON inválido: {type(e).__name__}") from None
    return de_dados(dados, **extras)


def ordenar(avaliacoes: list[tuple[str, Avaliacao]]) -> list[tuple[str, Avaliacao]]:
    """Ranking pela nota geral (maior primeiro); empate pelo nome."""
    return sorted(avaliacoes, key=lambda par: (-par[1].nota_geral, par[0].lower()))
