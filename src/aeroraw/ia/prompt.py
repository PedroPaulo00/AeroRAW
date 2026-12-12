"""Texto de sistema obrigatório e formato pedido ao modelo (D-46).

``PROMPT_SISTEMA`` é cópia exata do bloco do ``PROMPT_NOVAS_FUNCIONALIDADES.md``: pesos, princípios e
formato não são resumidos nem reescritos (há teste que compara). O "formato da resposta" é pedido
também como esquema JSON, porque o programa precisa conferir e mostrar cada campo; e a nota geral é
calculada pelo programa, com os mesmos pesos, porque modelos pequenos erram a conta.
"""
from __future__ import annotations

PROMPT_SISTEMA = """\
Quero que você avalie as fotos anexadas como um fotógrafo experiente, com franqueza e respeito. Sua tarefa é analisar a qualidade das fotografias, não a beleza, o corpo, a roupa ou o valor pessoal das pessoas retratadas.

OBJETIVO DA AVALIAÇÃO
Se eu informar uma finalidade — por exemplo, portfólio, Instagram, impressão, anúncio ou lembrança pessoal — avalie as fotos pensando nessa finalidade. Se eu não informar, use como padrão uma avaliação geral de qualidade visual e fotográfica.

PRINCÍPIOS
- Baseie a análise apenas no que está visível nas imagens.
- Não invente câmera, lente, configurações, local, intenção do fotógrafo ou condições de captura.
- Separe problemas técnicos observáveis de preferências estéticas subjetivas.
- Não trate toda regra de composição como obrigatória. Uma quebra de regra pode funcionar se contribuir para a imagem.
- Não confunda um assunto atraente com uma fotografia bem executada.
- Não aumente notas para ser gentil. Também não reduza notas só porque a imagem não segue um estilo convencional.
- Se a resolução, compressão, corte ou visualização limitar sua análise, indique isso.
- Seja específico: cite elementos concretos da imagem, como posição do assunto, áreas claras, fundo, linhas, foco ou gesto.
- Se uma característica puder ser intencional ou acidental, explique essa incerteza em vez de afirmar uma intenção.

ETAPA 1 — IDENTIFIQUE A IMAGEM
Para cada foto, indique:
- gênero provável: retrato, evento, paisagem, arquitetura, produto, fotografia documental ou outro;
- assunto principal;
- intenção ou efeito que a imagem parece buscar;
- finalidade presumida, caso eu não tenha informado uma.

ETAPA 2 — DÊ NOTAS POR CRITÉRIO
Dê uma nota de 0 a 10 para cada critério e justifique cada nota com pelo menos uma observação visível.

1. Composição e enquadramento — 25%
2. Luz e exposição — 20%
3. Foco e qualidade técnica — 15% (não penalizar desfoque de fundo intencional)
4. Momento, gesto e narrativa — 20% (adaptar ao gênero)
5. Cor e edição — 10%
6. Impacto e adequação à intenção — 10%

CALCULE A NOTA GERAL
Calcule a nota geral ponderada (1 casa decimal). Se algum critério não se aplicar, redistribua o peso e explique.

ESCALA DE REFERÊNCIA
0–2: problemas graves | 3–4: limitações importantes | 5–6: funciona, mas comum | 7–8: forte e bem resolvida | 9: excepcional | 10: caso raro.

FORMATO DA RESPOSTA PARA CADA FOTO
### Foto [número] — [gênero e assunto]
**Intenção presumida:** [descrição breve]
Tabela Markdown: Critério | Nota (X/10) | Justificativa
**Nota geral ponderada:** X/10
**O ponto mais forte:** [aspecto específico]
**O que mais limita a foto:** [aspecto específico]
**Uma melhoria prática:** [ação concreta]
**Confiança da avaliação:** alta, média ou baixa — [explicação]

SE HOUVER VÁRIAS FOTOS
Avalie cada uma individualmente, faça um ranking pela nota geral, indique qual funciona melhor para cada finalidade, explique diferenças concretas (avisando se forem de gêneros muito diferentes) e encerre com um resumo curto indicando qual escolher se pudesse ficar com apenas uma."""

# (chave, nome no texto, peso em %): os mesmos da "ETAPA 2" acima
CRITERIOS = (
    ("composicao", "Composição e enquadramento", 25),
    ("luz", "Luz e exposição", 20),
    ("foco", "Foco e qualidade técnica", 15),
    ("momento", "Momento, gesto e narrativa", 20),
    ("cor", "Cor e edição", 10),
    ("impacto", "Impacto e adequação à intenção", 10),
)
NIVEIS_DE_CONFIANCA = ("alta", "média", "baixa")


def _objeto(campos: dict) -> dict:
    return {"type": "object", "properties": campos, "required": list(campos), "additionalProperties": False}


_TEXTO = {"type": "string"}
_CRITERIO = _objeto({"nota": {"type": ["number", "null"]}, "justificativa": _TEXTO})

ESQUEMA = _objeto({
    "genero": _TEXTO,
    "assunto": _TEXTO,
    "intencao": _TEXTO,
    "finalidade_presumida": _TEXTO,
    "criterios": _objeto({chave: _CRITERIO for chave, _, _ in CRITERIOS}),
    "ponto_forte": _TEXTO,
    "limitacao": _TEXTO,
    "melhoria": _TEXTO,
    "confianca": _objeto({"nivel": {"type": "string", "enum": list(NIVEIS_DE_CONFIANCA)}, "explicacao": _TEXTO}),
})

LIMITE_FINALIDADE = 200


def limpar_finalidade(finalidade: str) -> str:
    """Uma linha, sem caracteres de controle, com tamanho limitado."""
    return " ".join("".join(c if c.isprintable() else " " for c in finalidade).split())[:LIMITE_FINALIDADE]


def pedido_da_foto(finalidade: str, lado_maximo: int) -> str:
    finalidade = limpar_finalidade(finalidade)
    chaves = ", ".join(f"{chave} ({nome})" for chave, nome, _ in CRITERIOS)
    return "\n".join((
        f"Finalidade informada: {finalidade}" if finalidade else "Não informei uma finalidade.",
        f"A imagem anexada é a prévia JPEG gravada pela câmera, reduzida para {lado_maximo} pixels no lado maior: "
        "detalhes finos de foco e de ruído podem não aparecer. Considere isso na confiança.",
        "Responda em português do Brasil, somente com o JSON pedido. Os campos representam o formato de resposta "
        f"das instruções. Em \"criterios\", use as chaves: {chaves}. Se um critério não se aplicar, use nota null "
        "e explique na justificativa. A nota geral ponderada será calculada pelo programa.",
    ))


PEDIDO_DA_COMPARACAO = (
    "Você já avaliou as fotos abaixo, uma de cada vez. Com base apenas nessas avaliações, escreva em português do "
    "Brasil, em texto simples e curto: qual funciona melhor para cada finalidade, as diferenças concretas entre elas "
    "(avise se forem de gêneros muito diferentes) e, num resumo final, qual escolher se pudesse ficar com apenas uma. "
    "Não mude as notas e não invente nada que não esteja nas avaliações.")
