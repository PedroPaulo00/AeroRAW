"""Nível de branco (D-16) com dados sintéticos de comportamento conhecido.

Os casos reproduzem, em miniatura, as situações encontradas nos CR2 reais: corte exato
(5D III), corte "suave" espalhado por ~35 níveis (6D), pico pequeno sobre fundo denso
(60D/70D), pixels quentes, dados acima do branco de tabela (60D, 80D sRAW) e foto escura
sem áreas estouradas (onde um "branco pelo pixel mais claro" clarearia a imagem).
"""
import numpy as np
import pytest

from aeroraw.core.white_level import (
    NivelBranco,
    OrigemBranco,
    detectar_corte_canal,
    nivel_branco_bayer,
    nivel_branco_reduzido,
)

LADO = 200  # cada sítio do padrão 2x2 tem LADO x LADO pixels
PADRAO = np.array([[0, 1], [3, 2]], dtype=np.uint8)
PRETO = 2048


def _rng(semente=1234):
    return np.random.default_rng(semente)


def _uniforme(rng, inicio, fim, n=LADO * LADO):
    return rng.integers(inicio, fim, n)


def _com_acumulo(valores, rng, pixels, inicio, fim=None):
    """Substitui ``pixels`` valores aleatórios por um acúmulo em [inicio, fim] (fim=None: valor único)."""
    valores = valores.copy()
    idx = rng.choice(valores.size, pixels, replace=False)
    valores[idx] = inicio if fim is None else rng.integers(inicio, fim + 1, pixels)
    return valores


def _mosaico(sitios):
    """Monta o mosaico (2*LADO x 2*LADO) a partir dos valores de cada sítio do padrão 2x2."""
    bruto = np.empty((2 * LADO, 2 * LADO), dtype=np.uint16)
    for (dy, dx), valores in zip(((0, 0), (0, 1), (1, 0), (1, 1)), sitios):
        bruto[dy::2, dx::2] = np.asarray(valores).reshape(LADO, LADO)
    return bruto


def test_corte_exato_em_todos_os_sitios():
    rng = _rng()
    sitios = [_com_acumulo(_uniforme(rng, PRETO, 12000), rng, 2000, 15464) for _ in range(4)]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=15488, preto_max=PRETO)
    assert b.origem is OrigemBranco.CORTE_DETECTADO
    # o branco fica no início do acúmulo: nunca acima do corte, no máximo 3 níveis abaixo
    assert 15461 <= b.valor <= 15464
    assert b.tabela == 15488


def test_corte_suave_espalhado():
    rng = _rng()
    sitios = [_com_acumulo(_uniforme(rng, PRETO, 12000), rng, 2000, 15270, 15305) for _ in range(4)]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=16383, preto_max=PRETO)
    assert b.origem is OrigemBranco.CORTE_DETECTADO
    assert 15265 <= b.valor <= 15272  # início do acúmulo, não o topo (15305)


def test_pico_pequeno_sobre_fundo_denso():
    """Poucos pixels estourados com o fundo chegando até o corte (60D/70D)."""
    rng = _rng()
    sitios = [_com_acumulo(_uniforme(rng, PRETO, 13584), rng, 60, 13584) for _ in range(4)]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=12279, preto_max=PRETO)
    assert b.origem is OrigemBranco.CORTE_DETECTADO
    assert b.valor == 13584  # acima da tabela: a tabela cortaria dados reais


def test_menor_corte_entre_os_sitios():
    rng = _rng()
    cortes = (15464, 15464, 15470, 15480)
    sitios = [_com_acumulo(_uniforme(rng, PRETO, 12000), rng, 2000, c) for c in cortes]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=16383, preto_max=PRETO)
    assert b.origem is OrigemBranco.CORTE_DETECTADO
    assert 15461 <= b.valor <= 15464
    assert all(c is not None for c in b.cortes_por_canal)
    assert b.cortes_por_canal[3] > b.cortes_por_canal[0]


def test_pixels_quentes_nao_contam_como_corte_nem_como_dados():
    rng = _rng()
    sitios = []
    for _ in range(4):
        v = _uniforme(rng, PRETO, 12000)
        v[:3] = 16383  # 3 pixels quentes por sítio (12 no total)
        sitios.append(v)
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=15000, preto_max=PRETO)
    assert b.origem is OrigemBranco.TABELA
    assert b.valor == 15000
    assert b.cortes_por_canal == (None, None, None, None)


def test_dados_acima_da_tabela_sem_corte():
    rng = _rng()
    sitios = [np.clip(np.rint(rng.normal(9000, 1500, LADO * LADO)), PRETO, None) for _ in range(4)]
    bruto = _mosaico(sitios)
    b = nivel_branco_bayer(bruto, PADRAO, tabela=12279, preto_max=PRETO)
    assert b.origem is OrigemBranco.DADOS_ACIMA_TABELA
    assert 12279 < b.valor <= int(bruto.max())
    assert (bruto > b.valor).sum() <= 4  # quantil robusto: no máximo ~1 por milhão (mín. 4)


def test_foto_escura_nao_e_clareada():
    """Um acúmulo no topo de uma foto escura NÃO vira branco: isso seria exposição automática."""
    rng = _rng()
    sitios = [_com_acumulo(_uniforme(rng, PRETO, 4000), rng, 500, 4500) for _ in range(4)]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=16383, preto_max=PRETO)
    assert all(4497 <= c <= 4500 for c in b.cortes_por_canal)  # detectado...
    assert b.origem is OrigemBranco.TABELA                 # ...mas rejeitado (abaixo de meia escala)
    assert b.valor == 16383


def test_sem_corte_e_sem_dados_acima_usa_tabela():
    rng = _rng()
    sitios = [np.clip(np.rint(rng.normal(5000, 800, LADO * LADO)), PRETO, None) for _ in range(4)]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=16383, preto_max=PRETO)
    assert (b.valor, b.origem) == (16383, OrigemBranco.TABELA)


def test_imagem_vazia():
    assert detectar_corte_canal(np.zeros(65536, dtype=np.int64)) is None
    b = nivel_branco_bayer(np.zeros((8, 8), dtype=np.uint16), PADRAO, tabela=4095, preto_max=256)
    assert (b.valor, b.origem) == (4095, OrigemBranco.TABELA)


def test_user_sat_da_libraw_e_sem_preto():
    b = NivelBranco(15461, OrigemBranco.CORTE_DETECTADO, 15488, (15462, 15462, 15462, 15461))
    assert b.para_libraw(2047) == 13414


def _reduzido(verde, vermelho=None):
    img = np.zeros((LADO, LADO, 4), dtype=np.uint16)
    img[..., 1] = np.asarray(verde).reshape(LADO, LADO)
    if vermelho is not None:
        img[..., 0] = np.asarray(vermelho).reshape(LADO, LADO)
    return img


def test_sraw_usa_o_teto_do_verde():
    rng = _rng()
    verde = _com_acumulo(_uniforme(rng, 0, 15000), rng, 500, 17548)
    vermelho = _uniforme(rng, 0, 21000)  # R sem balanço pode passar do verde: ignorado
    b = nivel_branco_reduzido(_reduzido(verde, vermelho), tabela=16383)
    assert b.origem is OrigemBranco.CORTE_DETECTADO
    assert 17545 <= b.valor <= 17548  # acima da tabela 16383, que cortaria dados reais


def test_sraw_dados_acima_da_tabela():
    rng = _rng()
    verde = np.clip(np.rint(rng.normal(12000, 2500, LADO * LADO)), 0, None)
    b = nivel_branco_reduzido(_reduzido(verde), tabela=16383)
    assert b.origem is OrigemBranco.DADOS_ACIMA_TABELA
    assert b.valor > 16383


def test_sraw_corte_baixo_rejeitado():
    rng = _rng()
    verde = _com_acumulo(_uniforme(rng, 0, 5000), rng, 500, 6000)
    b = nivel_branco_reduzido(_reduzido(verde), tabela=16383)
    assert (b.valor, b.origem) == (16383, OrigemBranco.TABELA)


@pytest.mark.parametrize("semente", range(5))
def test_detector_estavel_com_outras_sementes(semente):
    rng = _rng(semente)
    sitios = [_com_acumulo(_uniforme(rng, PRETO, 13000), rng, 1500, 15464) for _ in range(4)]
    b = nivel_branco_bayer(_mosaico(sitios), PADRAO, tabela=16383, preto_max=PRETO)
    assert b.origem is OrigemBranco.CORTE_DETECTADO and 15461 <= b.valor <= 15464
