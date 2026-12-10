"""Nível de branco (ponto de saturação) usado na normalização da revelação — decisão D-16.

Por que não usar diretamente os valores disponíveis (evidência nos spikes s20–s25):

- **Branco de tabela da LibRaw** (``white_level``): em várias câmeras fica ACIMA do corte
  real do sensor (5DS R 15510 vs 14733; 2000D 16383 vs 15302; 7D a ISO 1250 13584 vs 12651).
  Áreas estouradas saem magenta (verde ~12% abaixo de R/B). Em outras fica ABAIXO
  (60D 12279 vs 13584) e corta dados reais.
- **Branco da câmera** (``SpecularWhiteLevel``/``linear_max``): sempre ABAIXO do corte real
  nas 6 câmeras com corte observável; usá-lo cortaria até ~15% das altas luzes.
- **Ajuste automático da LibRaw** (``adjust_maximum_thr=0,75``): usa o pixel mais claro da
  foto como branco — numa foto sem áreas estouradas, clareia a imagem com base em UM
  pixel (6D Mark II: +20%). É uma exposição automática; o AeroRAW a desativa.

Regra adotada (determinística, baseada apenas nos dados do próprio arquivo):

1. Se há **evidência de corte** — um acúmulo de pixels estreito no topo do histograma
   (exato, como 5D III em 15464, ou "suave", como 6D em 15270–15300) — o branco é o início
   desse acúmulo. Assim, áreas estouradas ficam brancas e neutras.
2. Sem evidência de corte, usa o **branco de tabela**; se houver uma quantidade relevante de
   pixels acima dele (não apenas pixels quentes isolados), sobe o branco até eles, para
   não cortar dados reais. Nunca é usado para clarear a imagem.

Em Bayer todos os canais compartilham o mesmo corte (usa-se o menor acúmulo entre eles).
Em sRAW/mRAW os canais vêm em RGB da câmera sem balanço; o teto relevante é o do verde
(canal de multiplicador 1), que corresponde ao Y saturado do formato.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np

# Parâmetros do detector (validados em 28 CR2 de 23 câmeras — ver DECISIONS.md D-16)
_LARGURA_BANDA = 64        # largura (em níveis) da faixa do topo examinada
_LARGURA_REF = 256         # faixa logo abaixo, usada como densidade de referência
_MIN_PIXELS_CORTE = 16     # menos que isso não é área estourada (pode ser pixel quente)
_RAZAO_DENSIDADE = 8.0     # acúmulo precisa ser >= 8x mais denso que a faixa abaixo
_FRACAO_BORDA = 0.25       # início do acúmulo: densidade >= 25% do pico da banda
_PIXELS_TOPO_ROBUSTO = 4   # ignora até 4 pixels isolados acima do topo (ruído/quentes)
_FRACAO_ACIMA_TABELA = 1e-5  # dados acima da tabela só contam se >= 0,001% dos pixels
_MIN_ACIMA_TABELA = 64


class OrigemBranco(str, Enum):
    CORTE_DETECTADO = "corte_detectado"
    TABELA = "tabela_libraw"
    DADOS_ACIMA_TABELA = "dados_acima_da_tabela"


@dataclass(frozen=True)
class NivelBranco:
    valor: int                    # em unidades do arquivo bruto (inclui o nível de preto)
    origem: OrigemBranco
    tabela: int                   # branco de tabela da LibRaw, para o relatório
    cortes_por_canal: tuple[int | None, ...]

    def para_libraw(self, preto_comum: int) -> int:
        """``user_sat`` da LibRaw é interpretado JÁ SEM o nível de preto (spike s21)."""
        return int(self.valor - preto_comum)


def _histograma(valores: np.ndarray) -> np.ndarray:
    return np.bincount(valores.ravel(), minlength=65536).astype(np.int64)


def _topo_robusto(h: np.ndarray) -> int:
    """Maior valor v com pelo menos _PIXELS_TOPO_ROBUSTO pixels >= v."""
    acumulado_de_cima = np.cumsum(h[::-1])[::-1]
    candidatos = np.nonzero(acumulado_de_cima >= _PIXELS_TOPO_ROBUSTO)[0]
    return int(candidatos[-1]) if len(candidatos) else 0


def _acumulo_em_banda(h: np.ndarray, topo: int) -> int | None:
    """Corte "suave" (ex.: 6D, valores espalhados ~35 níveis): faixa do topo muito mais densa
    que a faixa logo abaixo. O ruído fotônico nesse nível de sinal é bem mais largo (60–110
    níveis), então uma faixa estreita e densa só aparece quando há saturação."""
    ini_banda = topo - _LARGURA_BANDA + 1
    ini_ref = ini_banda - _LARGURA_REF
    if ini_ref < 0:
        return None
    banda = h[ini_banda : topo + 1]
    n_banda = int(banda.sum())
    densidade_ref = h[ini_ref:ini_banda].sum() / _LARGURA_REF
    if n_banda < _MIN_PIXELS_CORTE or n_banda / _LARGURA_BANDA < _RAZAO_DENSIDADE * (densidade_ref + 0.05):
        return None
    suave = np.convolve(banda, np.ones(5) / 5, mode="same")
    limiar = _FRACAO_BORDA * suave.max()
    return int(ini_banda + np.nonzero(suave >= limiar)[0][0])


def _pico_isolado(h: np.ndarray, topo: int) -> int | None:
    """Corte "exato" (ex.: 70D, 20 pixels em 13583; 60D sobre fundo denso): um único valor
    muito mais frequente que os vizinhos logo abaixo, com quase nada acima dele."""
    for v in range(topo, max(topo - 8, 40), -1):
        if h[v] < _MIN_PIXELS_CORTE:
            continue
        vizinhanca = h[v - 40 : v - 3].mean()
        if h[v] >= _RAZAO_DENSIDADE * (vizinhanca + 1) and h[v + 3 :].sum() < 0.1 * h[v]:
            return int(v)
    return None


def detectar_corte_canal(h: np.ndarray) -> int | None:
    """Início do acúmulo de saturação no topo do histograma de um canal, ou None."""
    topo = _topo_robusto(h)
    candidatos = [c for c in (_acumulo_em_banda(h, topo), _pico_isolado(h, topo)) if c is not None]
    return min(candidatos) if candidatos else None


def _branco_sem_corte(histogramas: list[np.ndarray], tabela: int) -> tuple[int, OrigemBranco]:
    total = sum(int(h.sum()) for h in histogramas)
    acima = sum(int(h[tabela + 1 :].sum()) for h in histogramas)
    if acima >= max(_MIN_ACIMA_TABELA, _FRACAO_ACIMA_TABELA * total):
        # quantil alto robusto: deixa no máximo ~1 por milhão de pixels acima
        limite = max(_PIXELS_TOPO_ROBUSTO, int(total * 1e-6))
        h_total = np.sum(histogramas, axis=0)
        acumulado_de_cima = np.cumsum(h_total[::-1])[::-1]
        valor = int(np.nonzero(acumulado_de_cima > limite)[0][-1])
        if valor > tabela:
            return valor, OrigemBranco.DADOS_ACIMA_TABELA
    return tabela, OrigemBranco.TABELA


def nivel_branco_bayer(bruto_visivel: np.ndarray, padrao: np.ndarray, tabela: int, preto_max: int) -> NivelBranco:
    """``bruto_visivel``: área visível do sensor (uint16); ``padrao``: raw_pattern 2x2."""
    histogramas = [_histograma(bruto_visivel[dy::2, dx::2]) for dy in (0, 1) for dx in (0, 1)]
    # agrupa os 4 sítios do padrão pela cor (dois verdes podem ter cortes diferentes)
    cortes = tuple(detectar_corte_canal(h) for h in histogramas)
    validos = [c for c in cortes if c is not None and c > preto_max + (tabela - preto_max) // 2]
    if validos:
        return NivelBranco(min(validos), OrigemBranco.CORTE_DETECTADO, tabela, cortes)
    valor, origem = _branco_sem_corte(histogramas, tabela)
    return NivelBranco(valor, origem, tabela, cortes)


def nivel_branco_reduzido(bruto_visivel: np.ndarray, tabela: int) -> NivelBranco:
    """sRAW/mRAW: ``bruto_visivel`` tem forma (H, W, 4); canal 1 = verde."""
    h_verde = _histograma(bruto_visivel[..., 1])
    corte = detectar_corte_canal(h_verde)
    if corte is not None and corte > tabela // 2:
        return NivelBranco(corte, OrigemBranco.CORTE_DETECTADO, tabela, (None, corte, None))
    valor, origem = _branco_sem_corte([h_verde], tabela)
    return NivelBranco(valor, origem, tabela, (None, None, None))
