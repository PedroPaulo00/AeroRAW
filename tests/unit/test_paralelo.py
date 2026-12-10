"""Etapa 8: paralelismo em linhas de execução (core/paralelo) e curva + estatísticas em paralelo."""
import threading
import time
from contextlib import closing

import numpy as np
import pytest

from aeroraw.core import paralelo
from aeroraw.core.color import EspacoCor, lut_codificacao
from aeroraw.core.errors import FalhaInesperada
from aeroraw.core.pipeline import _estatisticas, codificar_e_medir


# ------------------------------------------------------------------ paralelo
def test_resolver_limita_os_nucleos():
    assert paralelo.resolver(None) == paralelo.nucleos_padrao()
    assert 1 <= paralelo.nucleos_padrao() <= paralelo.NUCLEOS_MAXIMOS
    assert [paralelo.resolver(n) for n in (-3, 0, 1, 5, 99)] == [1, 1, 1, 5, paralelo.NUCLEOS_MAXIMOS]


@pytest.mark.parametrize("nucleos", [1, 2, 7])
def test_em_ordem_devolve_na_ordem_dos_itens(nucleos):
    def lento_no_comeco(i):
        time.sleep(0.02 if i < 3 else 0)  # os primeiros terminam por último
        return i * i

    with closing(paralelo.em_ordem(lento_no_comeco, range(20), nucleos)) as r:
        assert list(r) == [i * i for i in range(20)]


def test_em_ordem_limita_as_tarefas_em_andamento():
    trava = threading.Lock()
    agora = maximo = 0

    def tarefa(i):
        nonlocal agora, maximo
        with trava:
            agora += 1
            maximo = max(maximo, agora)
        time.sleep(0.01)
        with trava:
            agora -= 1
        return i

    with closing(paralelo.em_ordem(tarefa, range(40), nucleos=4, janela=4)) as r:
        for _ in r:
            time.sleep(0.005)  # consumidor mais lento que as tarefas
    assert 2 <= maximo <= 4


def test_erro_numa_tarefa_chega_ao_consumidor_e_cancela_o_resto():
    feitas = []

    def tarefa(i):
        if i == 3:
            raise ValueError("faixa ruim")
        time.sleep(0.01)
        feitas.append(i)
        return i

    with pytest.raises(ValueError, match="faixa ruim"):
        with closing(paralelo.em_ordem(tarefa, range(1000), nucleos=3)) as r:
            list(r)
    assert len(feitas) < 50  # as que não começaram foram canceladas


def test_interromper_o_consumo_espera_as_tarefas_em_curso():
    rodando = threading.Event()
    terminou = threading.Event()

    def tarefa(i):
        if i == 1:
            rodando.set()
            time.sleep(0.2)
            terminou.set()
        return i

    with closing(paralelo.em_ordem(tarefa, range(100), nucleos=2)) as r:
        next(r)
        assert rodando.wait(5)
    # ao sair do "closing" nenhuma linha continua mexendo nos dados de quem chamou
    assert terminou.is_set()


def test_em_segundo_plano_resultado_e_erro():
    assert paralelo.EmSegundoPlano(lambda a, b: a + b, 2, b=3).resultado() == 5
    falha = paralelo.EmSegundoPlano(int, "não é número")
    falha.esperar()  # esperar não relança
    with pytest.raises(ValueError):
        falha.resultado()


# ------------------------------------------------------------------ curva + estatísticas
def _imagem(altura=37, largura=53, semente=8):
    rng = np.random.default_rng(semente)
    img = rng.integers(0, 65536, size=(altura, largura, 3), dtype=np.uint16)
    img[0, 0] = 0
    img[1, 1] = 65535
    img[2, 2, 1] = 65535
    return img


@pytest.mark.parametrize("espaco", [EspacoCor.PROPHOTO, EspacoCor.SRGB])
@pytest.mark.parametrize("nucleos", [1, 3, 8])
@pytest.mark.parametrize("linhas", [1, 5, None])
def test_codificar_e_medir_igual_ao_sequencial(espaco, nucleos, linhas):
    lut = lut_codificacao(espaco)
    original = _imagem()
    esperado = lut[original]
    img = original.copy()
    est = codificar_e_medir(img, lut, nucleos=nucleos, linhas_por_faixa=linhas)
    assert np.array_equal(img, esperado)  # a curva é aplicada sobre a própria imagem
    assert est == _estatisticas(esperado)
    assert est.pixels == 37 * 53 and est.fracao_canal_no_maximo > 0 and est.fracao_canal_em_zero > 0


def test_codificar_e_medir_numa_vista_recortada():
    """Na revelação a imagem é um recorte (vista não contígua) do buffer da LibRaw."""
    lut = lut_codificacao(EspacoCor.PROPHOTO)
    buffer = _imagem(60, 80)
    fora = buffer.copy()
    vista = buffer[5:50, 7:71]
    esperado = lut[vista]
    est = codificar_e_medir(vista, lut, nucleos=4, linhas_por_faixa=3)
    assert np.array_equal(vista, esperado) and est == _estatisticas(esperado)
    # o que está fora do recorte não é tocado
    mascara = np.ones(buffer.shape[:2], bool)
    mascara[5:50, 7:71] = False
    assert np.array_equal(buffer[mascara], fora[mascara])


def test_codificar_e_medir_recusa_tipos_errados():
    with pytest.raises(FalhaInesperada):
        codificar_e_medir(np.zeros((2, 2, 3), np.uint8), lut_codificacao(EspacoCor.SRGB))
    with pytest.raises(FalhaInesperada):
        codificar_e_medir(np.zeros((2, 2, 3), np.uint16), np.zeros(256, np.uint16))
