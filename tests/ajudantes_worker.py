"""Funções de módulo usadas para testar o processo de trabalho (precisam ser importáveis)."""
import faulthandler
import os
import time

from aeroraw.core.errors import ArquivoCorrompido


def somar(a, b=0):
    return a + b


def pid():
    return os.getpid()


def lancar_erro_tipado():
    raise ArquivoCorrompido("mensagem de teste", "detalhe de teste")


def lancar_erro_comum():
    raise ValueError("estourou")


def sair_abruptamente():
    os._exit(7)


def violar_memoria():
    faulthandler.disable()
    faulthandler._sigsegv()  # falha de segmentação real, como a de um decodificador com defeito


def dormir(segundos):
    time.sleep(segundos)
    return "acordou"


def nao_serializavel():
    return lambda: None


# Eventos de auditoria do Python (PEP 578) que indicariam rede, outros programas ou mudança no
# registro do Windows (inicialização automática). "_winapi.CreateProcess" pega qualquer processo
# criado, inclusive o processo de trabalho (multiprocessing) e o ExifTool (subprocess).
EVENTOS_VIGIADOS = (
    "socket.", "subprocess.Popen", "_winapi.CreateProcess", "os.system", "os.startfile", "os.spawn",
    "os.exec", "os.posix_spawn", "urllib.Request", "http.client.", "ftplib.", "smtplib.", "poplib.", "imaplib.",
    "nntplib.", "telnetlib.", "webbrowser.", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey",
    "winreg.DeleteValue", "winreg.ConnectRegistry",
)


def registro_evento(evento: str, args) -> tuple[str, str | None, tuple]:
    """(evento, programa iniciado ou None, três primeiros argumentos encurtados).

    O 4.º argumento do subprocess é o ambiente inteiro: fica de fora. O programa vem do nome da
    aplicação ou do primeiro item da linha de comando (com ou sem aspas).
    """
    programa = None
    if evento == "subprocess.Popen":
        # no Windows (Python 3.12) os argumentos já chegam montados numa linha de comando
        executavel, argumentos = args[0], args[1]
        if executavel:
            programa = str(executavel)
        elif isinstance(argumentos, (list, tuple)):
            programa = str(argumentos[0])
        elif str(argumentos).startswith('"'):
            programa = str(argumentos)[1:].split('"', 1)[0]
        else:
            programa = str(argumentos).split(" ", 1)[0]
    # "_winapi.CreateProcess": no Python 3.12 os argumentos deste evento chegam corrompidos (visto na
    # Etapa 9: '\x04' no lugar da linha de comando); quem confere usa o subprocess.Popen anterior.
    return evento, programa, tuple(str(a)[:300] for a in tuple(args)[:3])


def converter_sob_auditoria(cr2: str, destino: str):
    """Lista e converte uma foto com um gancho de auditoria NESTE processo (o de trabalho).

    O gancho não pode ser removido: quem chama descarta o processo de trabalho depois.
    """
    import sys

    from aeroraw.config.modes import OpcoesGravacao
    from aeroraw.jobs.previa import itens_da_lista
    from aeroraw.jobs.tasks import converter_arquivo

    eventos = []

    def gancho(evento, args):
        if evento.startswith(EVENTOS_VIGIADOS):
            eventos.append(registro_evento(evento, args))

    sys.addaudithook(gancho)
    itens_da_lista([cr2])
    r = converter_arquivo(cr2, None, OpcoesGravacao(pasta_destino=destino, compressao=1))
    return eventos, r.caminho_png


def triar_sob_auditoria(caminhos: list[str]):
    """Triagem (D-44) com um gancho de auditoria NESTE processo (o de trabalho): devolve os eventos e o resultado.

    A triagem não usa rede nem inicia programa algum (nem o ExifTool). Quem chama descarta o processo.
    """
    import sys

    from aeroraw.jobs.triagem import analisar_fotos

    eventos = []

    def gancho(evento, args):
        if evento.startswith(EVENTOS_VIGIADOS):
            eventos.append(registro_evento(evento, args))

    sys.addaudithook(gancho)
    return eventos, analisar_fotos(caminhos)


def triar_com_linhas(linhas: int, caminhos: list[str]):
    """Triagem com o OpenCV limitado a ``linhas`` linhas de execução (o resultado não pode depender disso)."""
    import cv2

    from aeroraw.jobs.triagem import analisar_fotos

    cv2.setNumThreads(linhas)
    return analisar_fotos(caminhos)


def avaliar_sob_auditoria(caminho: str, opcoes):
    """Avaliação por IA (D-46) com um gancho de auditoria NESTE processo: eventos (com o endereço) e resultado.

    Quem chama descarta o processo. ``salvar=False``: o teste não grava na pasta de dados.
    """
    import sys

    from aeroraw.core.errors import IADesativada
    from aeroraw.jobs.avaliacao import OpcoesIA, avaliar_foto

    eventos = []

    def gancho(evento, args):
        if evento.startswith(EVENTOS_VIGIADOS):
            eventos.append(registro_evento(evento, args))

    sys.addaudithook(gancho)
    try:
        avaliar_foto(caminho, OpcoesIA(modelo=opcoes.modelo, endereco=opcoes.endereco), salvar=False)
    except IADesativada:
        desligada = list(eventos)  # o que aconteceu com a avaliação desligada
    else:
        raise AssertionError("desligada deveria recusar")
    avaliacao = avaliar_foto(caminho, opcoes, salvar=False)
    return desligada, eventos, avaliacao


_PRESOS = []  # mantém o ExifTool vivo (e com a entrada aberta) enquanto o processo existir


def exiftool_preso():
    """Inicia um ExifTool OCUPADO por 60 s (como num arquivo que o trava); devolve os PIDs dele e dos filhos.

    Ocupado de verdade: um ExifTool que só espera a entrada sairia sozinho quando ela fecha, e o teste
    não provaria nada (contraprova da Etapa 8). O exiftool.exe do Windows inicia um perl.exe: os dois
    precisam morrer com o processo de trabalho.
    """
    import subprocess

    import psutil

    from aeroraw.config.paths import caminho_exiftool

    exe = str(caminho_exiftool())
    p = subprocess.Popen([exe, "-q", "-if", "sleep(60)", exe], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _PRESOS.append(p)
    fim = time.monotonic() + 10
    filhos = []
    while time.monotonic() < fim and not filhos:  # o perl.exe aparece logo depois
        filhos = psutil.Process(p.pid).children(recursive=True)
        time.sleep(0.05)
    return [p.pid, *(f.pid for f in filhos)]
