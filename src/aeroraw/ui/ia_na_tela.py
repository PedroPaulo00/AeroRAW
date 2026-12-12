"""IA local na tela (D-47): textos e decisões, sem componentes do Qt. A janela é ``dialogo_ia``.

- A avaliação é opcional e desligada: sem a caixa marcada não há conexão alguma.
- O AeroRAW não traz nem baixa o programa de IA (decisão do usuário): aqui se explica o que instalar.
- Só entra em "Avaliar" o que ainda não tem avaliação; repetir é um pedido à parte.
"""
from __future__ import annotations

import math

from ..core.errors import ErroAeroRAW
from ..ia.resultado import Avaliacao

FINALIDADES = (("", "Não informar"), ("portfólio", "Portfólio"), ("Instagram", "Instagram"),
               ("impressão", "Impressão"), ("anúncio", "Anúncio"), ("recordação", "Recordação"))
ORDENS = (("lista", "Ordem da lista"), ("nota", "Maior nota primeiro"))
MINIMOS = ((0, "Todas as fotos"), (5, "Nota 5 ou mais"), (6, "Nota 6 ou mais"), (7, "Nota 7 ou mais"),
           (8, "Nota 8 ou mais"))

# Medido neste projeto com qwen3.5:4b, sem placa de vídeo dedicada: 104 a 185 s por foto (D-46)
_SEGUNDOS_POR_FOTO = (120, 180)
CONFIRMAR_ACIMA_DE = 3  # fotos: a partir daqui o tempo total é perguntado antes

# Com estes erros as outras fotos falhariam do mesmo jeito: a avaliação para na primeira
ERROS_QUE_PARAM = frozenset({"ia_desativada", "ia_endereco_recusado", "ia_indisponivel", "ia_modelo_remoto",
                             "ia_modelo_inadequado"})

APRESENTACAO = (
    "A avaliação por IA é opcional: um modelo de inteligência artificial deste computador olha a prévia de cada "
    "foto e dá notas, um ponto forte, uma limitação e uma sugestão. Desligada, o AeroRAW não faz conexão alguma.")

COMO_INSTALAR = (
    "O AeroRAW não traz o programa de IA. Para usar a avaliação, instale uma vez, por conta própria:\n\n"
    "1. O Ollama, gratuito, baixado de ollama.com (cerca de 2 GB).\n"
    "2. Um modelo que enxergue imagens. No Prompt de Comando, rode:\n"
    "        ollama pull qwen3.5:4b\n"
    "    (cerca de 3,3 GB; é o modelo com que o AeroRAW foi testado).\n"
    "3. Volte aqui e use “Procurar de novo”.\n\n"
    "Conte com uns 4 GB de memória livre e 2 a 3 minutos por foto sem placa de vídeo dedicada. O Ollama passa a "
    "iniciar junto com o Windows; dá para desligar isso no Gerenciador de Tarefas, em Aplicativos de "
    "inicialização. Também servem outros programas compatíveis com a API da OpenAI neste computador (não testados).")

SEM_MODELO = ("O programa de IA respondeu, mas não há um modelo neste computador que enxergue imagens. Modelos "
              "que rodam na nuvem não são usados: a foto sairia do computador.\n\n")


def nota_por_extenso(nota: float | None) -> str:
    return "—" if nota is None else f"{nota:.1f}".replace(".", ",")


def duracao(segundos: float) -> str:
    segundos = round(segundos)
    if segundos < 60:
        return f"{segundos} s"
    minutos, resto = divmod(segundos, 60)
    return f"{minutos} min {resto:02d} s"


def previsao(quantas: int, medidos: list[float]) -> str:
    """Quanto tempo ``quantas`` fotos devem levar: pela média já medida nesta janela ou pela referência."""
    fotos = f"{quantas} {'foto' if quantas == 1 else 'fotos'}"
    if medidos:
        total = quantas * sum(medidos) / len(medidos)
        return f"{fotos}: cerca de {max(1, math.ceil(total / 60))} min, pelo ritmo medido agora."
    menor, maior = (math.ceil(quantas * s / 60) for s in _SEGUNDOS_POR_FOTO)
    return f"{fotos}: de {menor} a {maior} min num computador sem placa de vídeo dedicada."


def linhas_visiveis(notas: list[float | None], ordem: str, minimo: float) -> list[int]:
    """Índices das fotos a mostrar. Com nota mínima, as sem avaliação ficam de fora."""
    indices = [i for i, n in enumerate(notas) if not minimo or (n is not None and n >= minimo)]
    if ordem == "nota":  # sem nota vão para o fim; empate mantém a ordem da lista
        indices.sort(key=lambda i: (notas[i] is None, -(notas[i] or 0)))
    return indices


def resumo_da_falha(erro: ErroAeroRAW) -> str:
    return erro.mensagem


def procedencia(a: Avaliacao) -> str:
    """Quem avaliou, para quê e quando."""
    partes = [f"Modelo {a.modelo}" if a.modelo else "",
              f"finalidade: {a.finalidade}" if a.finalidade else "sem finalidade informada",
              f"{a.data[8:10]}/{a.data[5:7]}/{a.data[:4]} {a.data[11:16]}" if len(a.data) >= 16 else ""]
    return " · ".join(p for p in partes if p)
