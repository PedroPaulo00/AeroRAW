import hashlib

import pytest

from aeroraw.core import errors
from aeroraw.core.hashing import sha256_arquivo


def test_erros_atravessam_processos_como_dicionario():
    for classe in errors.ErroAeroRAW.__subclasses__():
        original = classe("msg", "det")
        copia = errors.ErroAeroRAW.de_dict(original.para_dict())
        assert type(copia) is classe
        assert (copia.mensagem, copia.detalhe) == ("msg", "det")


def test_codigos_sao_unicos():
    codigos = [c.codigo for c in errors.ErroAeroRAW.__subclasses__()]
    assert len(codigos) == len(set(codigos))


def test_codigo_desconhecido_vira_falha_inesperada():
    assert isinstance(errors.ErroAeroRAW.de_dict({"codigo": "xyz"}), errors.FalhaInesperada)


def test_erros_da_libraw_traduzidos():
    import rawpy

    from aeroraw.core.raw_decoder import _traduzir_libraw

    casos = {rawpy.LibRawDataError: errors.ArquivoCorrompido, rawpy.LibRawIOError: errors.ArquivoCorrompido,
             rawpy.LibRawFileUnsupportedError: errors.FormatoNaoSuportado,
             rawpy.LibRawUnsufficientMemoryError: errors.MemoriaInsuficiente,
             # Etapa 8: é assim que a LibRaw 0.22 relata a falta de memória na revelação (medido)
             rawpy.LibRawMemPoolOverflowError: errors.MemoriaInsuficiente,
             rawpy.LibRawRequestForNonexistentImageError: errors.FalhaDecodificacao}
    for erro_libraw, esperado in casos.items():
        traduzido = _traduzir_libraw(erro_libraw("x"))
        assert type(traduzido) is esperado and erro_libraw.__name__ in traduzido.detalhe


def test_sha256_maior_que_um_bloco(tmp_path):
    dados = bytes(range(256)) * 10_000  # ~2,5 MB
    p = tmp_path / "ação.bin"
    p.write_bytes(dados)
    assert sha256_arquivo(p) == hashlib.sha256(dados).hexdigest()


def test_sha256_arquivo_inexistente(tmp_path):
    with pytest.raises(errors.ArquivoNaoEncontrado):
        sha256_arquivo(tmp_path / "nada")


def test_sha256_de_pasta_e_inacessivel(tmp_path):
    with pytest.raises(errors.ArquivoInacessivel):
        sha256_arquivo(tmp_path)
