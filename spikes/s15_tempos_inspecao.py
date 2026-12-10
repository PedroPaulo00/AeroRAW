"""Spike 15 — Tempo da inspeção (rápida x completa) pelo processo de trabalho e pico de memória do filho."""
import glob, os, sys, time
sys.path.insert(0, "src")
import psutil
from aeroraw.jobs.tasks import inspecionar_arquivo
from aeroraw.jobs.worker import ProcessoTrabalho
from aeroraw.core.raw_decoder import ler_info_sensor, ler_dimensoes

if __name__ == "__main__":
    for p in sorted(glob.glob("tests/corpus/*.CR2")):
        with ProcessoTrabalho() as t:
            ini = time.perf_counter(); t.executar(os.getpid); partida = time.perf_counter() - ini
            ini = time.perf_counter(); t.executar(ler_dimensoes, p); sr = time.perf_counter() - ini
            ini = time.perf_counter(); t.executar(ler_info_sensor, p); sc = time.perf_counter() - ini
            ini = time.perf_counter(); t.executar(inspecionar_arquivo, p); tot = time.perf_counter() - ini
            pico = psutil.Process(t.pid).memory_info().peak_wset / 2**20
        print(f"{os.path.basename(p)[:30]:30s} partida={partida:.2f}s cabeçalho={sr:.3f}s completo={sc:.2f}s inspeção_total={tot:.2f}s pico_filho={pico:.0f}MB")
    print("processos filhos restantes:", len(psutil.Process().children(recursive=True)))
