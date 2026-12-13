"""Medidas da triagem e a classificação delas (D-44). Leve: só a biblioteca padrão.

A análise (cara) mede uma vez; a classificação (barata) transforma as medidas em
"nítida / borrada / incerta" e "abertos / fechados / incerto / N/A" para a sensibilidade escolhida.
Trocar a sensibilidade na interface só reclassifica: não analisa de novo.

Por que existe "incerta": os limites foram calibrados em poucas fotos de uma câmera (Etapa 11) e a
nota de piscar muda com o enquadramento do rosto (até ±0,1 medido). Perto do limite, o programa diz
que não tem certeza em vez de forçar uma resposta: a foto vai para revisão e não some de nenhum filtro.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

# Versão do método de medida. Muda quando qualquer medida mudar, para que resultados guardados por
# versões anteriores sejam descartados em vez de comparados com limites que não valem para eles.
METODO = 1

# Rostos "relevantes": o maior da foto e os que têm pelo menos esta fração do tamanho dele (distância
# entre os olhos). Tira do julgamento a plateia e o fundo, que costumam estar desfocados de propósito.
PROPORCAO_RELEVANTE = 0.6


@dataclass(frozen=True)
class RostoMedido:
    """Um rosto confirmado pela malha (presença alta e tamanho suficiente para julgar)."""

    caixa: tuple[float, float, float, float]  # x, y, largura, altura em fração da imagem analisada (0 a 1)
    olhos: float      # distância entre os olhos, em pixels da imagem analisada
    presenca: float   # confiança da malha de que há um rosto ali (0 a 1)
    piscar: float     # média de eyeBlinkLeft e eyeBlinkRight (0 = aberto, 1 = fechado)
    crete: float      # nitidez do miolo do rosto pela medida de Crete et al. (0 = borrado, 1 = nítido)
    crete_olhos: float  # a mesma medida só na faixa dos olhos e sobrancelhas (pega tremido em rosto grande)


@dataclass(frozen=True)
class MedidasTriagem:
    metodo: int
    largura: int      # da imagem analisada (prévia da câmera, já girada)
    altura: int
    rostos: tuple[RostoMedido, ...]
    laplaciano: float  # variância do laplaciano por blocos, percentil 90, a 640 px (nitidez sem rosto)

    def relevantes(self) -> tuple[RostoMedido, ...]:
        if not self.rostos:
            return ()
        maior = max(r.olhos for r in self.rostos)
        return tuple(r for r in self.rostos if r.olhos >= PROPORCAO_RELEVANTE * maior)

    def principal(self) -> RostoMedido | None:
        return max(self.rostos, key=lambda r: r.olhos, default=None)


class Sensibilidade(str, Enum):
    BAIXA = "baixa"   # marca menos fotos (só os casos claros)
    MEDIA = "media"
    ALTA = "alta"     # marca mais fotos (mais rigor, mais falsos alarmes)


class Nitidez(str, Enum):
    NITIDA = "nitida"
    BORRADA = "borrada"
    INCERTA = "incerta"


class Olhos(str, Enum):
    ABERTOS = "abertos"
    FECHADOS = "fechados"
    INCERTO = "incerto"
    NA = "na"         # sem rosto relevante: não se aplica e não penaliza


@dataclass(frozen=True)
class Limites:
    """Cada par é (limite de baixo, limite de cima); entre os dois, o resultado é incerto.

    - crete, crete_olhos e laplaciano: abaixo do primeiro = borrada; a partir do segundo = nítida.
      Com rosto valem as DUAS medidas do rosto: borrada se qualquer uma estiver abaixo do limite de
      baixo; nítida só se as duas passarem do de cima.
    - piscar: abaixo do primeiro = abertos; a partir do segundo = fechados.
    """

    crete: tuple[float, float]
    crete_olhos: tuple[float, float]
    laplaciano: tuple[float, float]
    piscar: tuple[float, float]


# Calibração das Etapas 11, 12 e 17 (QUALITY_REPORT), com rótulos em poucas fotos (risco de sobreajuste).
# Na amostra, maior rosto: nítidas com Crete de 0,354 a 0,536 e faixa dos olhos de 0,368 a 0,524; borradas
# com Crete até 0,318 (e um rosto grande tremido com 0,409) e faixa dos olhos até 0,360. Piscar: abertos até
# 0,184, fechados a partir de 0,284. Sem rosto: borradas 5,3 e 64,2, nítidas do acervo a partir de 130.
# Etapa 17: apareceram borradas sem rosto com 87 e 97, que passavam como nítidas; o limite de cima do
# laplaciano subiu (Média 70 -> 110; Alta 100 -> 125). O de baixo não mudou: uma foto boa mede 61.
LIMITES: dict[Sensibilidade, Limites] = {
    Sensibilidade.BAIXA: Limites(crete=(0.29, 0.32), crete_olhos=(0.30, 0.34), laplaciano=(20.0, 30.0),
                                 piscar=(0.30, 0.40)),
    Sensibilidade.MEDIA: Limites(crete=(0.33, 0.35), crete_olhos=(0.33, 0.37), laplaciano=(35.0, 110.0),
                                 piscar=(0.22, 0.28)),
    Sensibilidade.ALTA: Limites(crete=(0.345, 0.37), crete_olhos=(0.35, 0.39), laplaciano=(50.0, 125.0),
                                piscar=(0.18, 0.24)),
}


@dataclass(frozen=True)
class Classificacao:
    nitidez: Nitidez
    olhos: Olhos
    nota: int          # 0 a 100, pela nitidez (independe da sensibilidade); 50 = no limite da "Média"
    fonte: str         # "rosto" (Crete no maior rosto) ou "imagem" (laplaciano da foto inteira)


def _faixa(valor: float, limites: tuple[float, float], abaixo: Enum, meio: Enum, acima: Enum) -> Enum:
    baixo, alto = limites
    return abaixo if valor < baixo else acima if valor >= alto else meio


def nota_nitidez(medidas: MedidasTriagem) -> int:
    """Pontuação de 0 a 100 para mostrar e ordenar. Não decide nada: quem decide são os limites.

    Com rosto: linear na PIOR das duas medidas do rosto, cada uma contada a partir do meio da sua faixa
    incerta na "Média" (0,34 e 0,35); 50 no meio, ±0,10 até 0 e 100.
    Sem rosto: logarítmica no laplaciano (a escala dele vai de 5 a 800 na amostra), 50 em 62 (média
    geométrica de 35 e 110) e 8 vezes menor ou maior até 0 e 100.
    """
    rosto = medidas.principal()
    if rosto is not None:
        nota = 50 + 50 * min(rosto.crete - 0.34, rosto.crete_olhos - 0.35) / 0.10
    else:
        nota = 50 + 50 * math.log(max(medidas.laplaciano, 1e-6) / 62.0) / math.log(8)
    return int(round(min(100.0, max(0.0, nota))))


def classificar(medidas: MedidasTriagem, sensibilidade: Sensibilidade = Sensibilidade.MEDIA) -> Classificacao:
    limites = LIMITES[sensibilidade]
    principal = medidas.principal()
    if principal is not None:
        # A nitidez vem do MAIOR rosto: é onde o fotógrafo quis o foco. O fundo desfocado de um retrato
        # não torna a foto "borrada".
        partes = (_faixa(principal.crete, limites.crete, Nitidez.BORRADA, Nitidez.INCERTA, Nitidez.NITIDA),
                  _faixa(principal.crete_olhos, limites.crete_olhos, Nitidez.BORRADA, Nitidez.INCERTA,
                         Nitidez.NITIDA))
        nitidez = (Nitidez.BORRADA if Nitidez.BORRADA in partes else
                   Nitidez.NITIDA if all(p is Nitidez.NITIDA for p in partes) else Nitidez.INCERTA)
        fonte = "rosto"
    else:
        nitidez = _faixa(medidas.laplaciano, limites.laplaciano, Nitidez.BORRADA, Nitidez.INCERTA, Nitidez.NITIDA)
        fonte = "imagem"
    # Olhos: basta UM rosto relevante de olhos fechados para a foto ser marcada (numa foto de grupo,
    # uma pessoa piscando estraga a foto); "incerto" só se nenhum estiver fechado com certeza.
    estados = [_faixa(r.piscar, limites.piscar, Olhos.ABERTOS, Olhos.INCERTO, Olhos.FECHADOS)
               for r in medidas.relevantes()]
    if not estados:
        olhos = Olhos.NA
    elif Olhos.FECHADOS in estados:
        olhos = Olhos.FECHADOS
    elif Olhos.INCERTO in estados:
        olhos = Olhos.INCERTO
    else:
        olhos = Olhos.ABERTOS
    return Classificacao(nitidez, olhos, nota_nitidez(medidas), fonte)
