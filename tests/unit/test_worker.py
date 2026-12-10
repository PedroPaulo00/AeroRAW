import pytest
import ajudantes_worker as aj

from aeroraw.core.errors import ArquivoCorrompido, FalhaInesperada, FalhaProcessoTrabalho, TempoEsgotado
from aeroraw.jobs.worker import ProcessoTrabalho


@pytest.fixture
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


def test_roda_em_outro_processo_e_reutiliza(trabalho):
    import os

    assert trabalho.executar(aj.somar, 2, b=3) == 5
    primeiro = trabalho.executar(aj.pid)
    assert primeiro != os.getpid()
    assert trabalho.executar(aj.pid) == primeiro


def test_erro_tipado_chega_intacto(trabalho):
    with pytest.raises(ArquivoCorrompido) as info:
        trabalho.executar(aj.lancar_erro_tipado)
    assert (info.value.mensagem, info.value.detalhe) == ("mensagem de teste", "detalhe de teste")


def test_erro_comum_vira_falha_inesperada_com_rastreamento(trabalho):
    with pytest.raises(FalhaInesperada) as info:
        trabalho.executar(aj.lancar_erro_comum)
    assert "ValueError: estourou" in info.value.detalhe
    assert trabalho.executar(aj.somar, 1) == 1


@pytest.mark.parametrize("funcao", [aj.sair_abruptamente, aj.violar_memoria])
def test_queda_do_filho_nao_derruba_o_principal(trabalho, funcao):
    anterior = trabalho.executar(aj.pid)
    with pytest.raises(FalhaProcessoTrabalho):
        trabalho.executar(funcao, tempo_limite=60)
    novo = trabalho.executar(aj.pid)
    assert novo != anterior  # processo novo, funcionando
    assert trabalho.pids == [anterior, novo]  # os dois ficam registrados (limpeza de parciais)
    assert trabalho.pid == novo


def test_tempo_limite_mata_o_filho_sem_vazar_resposta(trabalho):
    anterior = trabalho.executar(aj.pid)
    with pytest.raises(TempoEsgotado):
        trabalho.executar(aj.dormir, 30, tempo_limite=1)
    assert trabalho.executar(aj.somar, 10) == 10
    assert trabalho.executar(aj.pid) != anterior


def test_resultado_nao_serializavel(trabalho):
    with pytest.raises(FalhaInesperada):
        trabalho.executar(aj.nao_serializavel)
    assert trabalho.executar(aj.somar, 1) == 1


def test_pedido_nao_serializavel(trabalho):
    with pytest.raises(Exception):
        trabalho.executar(lambda: 1)
    assert trabalho.executar(aj.somar, 1) == 1


def test_encerrar_termina_o_processo():
    import psutil

    t = ProcessoTrabalho()
    pid_filho = t.executar(aj.pid)
    t.encerrar()
    assert t.pid is None
    assert not psutil.pid_exists(pid_filho) or not psutil.Process(pid_filho).is_running()


def _vivos(pids):
    import psutil

    vivos = []
    for p in pids:
        try:
            if psutil.Process(p).status() != psutil.STATUS_ZOMBIE:
                vivos.append(p)
        except psutil.NoSuchProcess:  # pode sumir entre a busca e a consulta
            pass
    return vivos


def test_exiftool_morre_com_o_processo_de_trabalho(trabalho):
    """Etapa 8 (Job Object): encerrado à força, o processo de trabalho não deixa ExifTool para trás."""
    import time

    pids = trabalho.executar(aj.exiftool_preso, tempo_limite=30)
    assert len(pids) >= 2 and _vivos(pids) == pids  # exiftool.exe e o perl.exe que ele inicia
    trabalho.interromper()  # como no cancelamento sem resposta ou no tempo esgotado
    fim = time.monotonic() + 10
    while _vivos(pids) and time.monotonic() < fim:
        time.sleep(0.05)
    assert _vivos(pids) == []


def test_processo_de_trabalho_roda_abaixo_do_normal(trabalho):
    import psutil

    pid = trabalho.executar(aj.pid)
    assert psutil.Process(pid).nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS  # a interface segue fluida


def test_uma_linha_blas_por_processo(trabalho):
    """OPENBLAS_NUM_THREADS=1 antes de o NumPy carregar: ~363 MB a menos por processo (Etapa 8)."""
    import os

    assert trabalho.executar(os.getenv, "OPENBLAS_NUM_THREADS") == "1"
