import struct

import pytest
from conftest import montar_cr2_sintetico

from aeroraw.core.cr2_structure import verificar_estrutura_cr2
from aeroraw.core.errors import ArquivoCorrompido, ArquivoNaoEncontrado, FormatoInvalido


def gravar(tmp_path, dados):
    p = tmp_path / "t.CR2"
    p.write_bytes(dados)
    return p


def test_sintetico_valido(tmp_path):
    verificar_estrutura_cr2(gravar(tmp_path, montar_cr2_sintetico()))


@pytest.mark.parametrize("dados", [
    b"", b"abc", b"texto qualquer " * 100, b"\xff\xd8\xff\xe0" + bytes(100),
    b"II*\x00" + bytes(100),  # TIFF sem a marca CR
])
def test_nao_cr2(tmp_path, dados):
    with pytest.raises(FormatoInvalido):
        verificar_estrutura_cr2(gravar(tmp_path, dados))


@pytest.mark.parametrize("cortar", [1, 2, 50, 200])
def test_truncado(tmp_path, cortar):
    with pytest.raises(ArquivoCorrompido):
        verificar_estrutura_cr2(gravar(tmp_path, montar_cr2_sintetico()[:-cortar]))


def test_final_zerado_como_copia_interrompida(tmp_path):
    dados = montar_cr2_sintetico()
    with pytest.raises(ArquivoCorrompido):
        verificar_estrutura_cr2(gravar(tmp_path, dados[:-100] + bytes(100)))


def test_inicio_do_raw_destruido(tmp_path):
    with pytest.raises(ArquivoCorrompido):
        verificar_estrutura_cr2(gravar(tmp_path, montar_cr2_sintetico(b"\x00" * 50 + b"\xff\xd9")))


def test_ifd_em_ciclo(tmp_path):
    dados = bytearray(montar_cr2_sintetico())
    struct.pack_into("<I", dados, 16 + 2 + 24, 16)  # "próximo IFD" aponta para si mesmo
    with pytest.raises(ArquivoCorrompido):
        verificar_estrutura_cr2(gravar(tmp_path, bytes(dados)))


def test_ifd_fora_do_arquivo(tmp_path):
    dados = bytearray(montar_cr2_sintetico())
    struct.pack_into("<I", dados, 4, 10**9)
    with pytest.raises(ArquivoCorrompido):
        verificar_estrutura_cr2(gravar(tmp_path, bytes(dados)))


def test_inexistente(tmp_path):
    with pytest.raises(ArquivoNaoEncontrado):
        verificar_estrutura_cr2(tmp_path / "nada.CR2")


def test_bytes_aleatorios_so_geram_erros_tipados(tmp_path):
    """Fuzzing leve: nenhuma exceção crua (struct.error, IndexError…) pode escapar."""
    import random

    sorteio = random.Random(1234)
    base = montar_cr2_sintetico()
    for _ in range(300):
        dados = bytearray(base)
        for _ in range(sorteio.randint(1, 8)):
            dados[sorteio.randrange(16, 16 + 30)] = sorteio.randrange(256)
        try:
            verificar_estrutura_cr2(gravar(tmp_path, bytes(dados)))
        except (ArquivoCorrompido, FormatoInvalido):
            pass
