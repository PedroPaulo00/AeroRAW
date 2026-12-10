"""Codificador PNG 16 bits: tudo o que ele grava é decodificado pela libpng (independente)."""
import io
import struct
import zlib

import numpy as np
import pytest

from aeroraw.core.color import EspacoCor, perfil_icc
from aeroraw.core.errors import ConversaoCancelada, FalhaInesperada, FalhaVerificacao
from aeroraw.core.hashing import sha256_pixels
from aeroraw.core.png_writer import (
    ASSINATURA_PNG,
    TAMANHO_IDAT,
    Filtro,
    adler32_combinar,
    chunk_exif,
    chunk_iccp,
    chunk_texto,
    codificar_png16,
    extrair_iccp,
    ler_chunks,
    montar_chunk,
    tamanho_maximo_png,
)
from aeroraw.core.validator import decodificar_libpng

RNG = np.random.default_rng(2026)


def _gravar(tmp_path, imagem, nome="t.png", **kw):
    caminho = tmp_path / nome
    with open(caminho, "wb") as f:
        codificar_png16(f, imagem, **kw)
    return caminho


def _ida_e_volta(tmp_path, imagem, **kw):
    decodificada = decodificar_libpng(_gravar(tmp_path, imagem, **kw))
    assert decodificada.dtype == np.uint16 and decodificada.shape == imagem.shape
    assert np.array_equal(decodificada, imagem)
    assert sha256_pixels(decodificada) == sha256_pixels(imagem)


def _foto_sintetica(altura, largura):
    """Gradientes suaves + ruído: comprime como uma foto (dados aleatórios puros não comprimem)."""
    y, x = np.mgrid[0:altura, 0:largura]
    base = np.stack([x * 37 + y * 11, x * 5 + y * 53, (x + y) * 23], axis=2) % 60000
    return (base + RNG.integers(0, 2000, base.shape)).astype(np.uint16)


@pytest.mark.parametrize("filtro", list(Filtro))
@pytest.mark.parametrize("nivel", [0, 1, 6, 9])
def test_todos_os_filtros_e_niveis_sem_perdas(tmp_path, filtro, nivel):
    _ida_e_volta(tmp_path, RNG.integers(0, 65536, (23, 37, 3), dtype=np.uint16), nivel=nivel, filtro=filtro)


@pytest.mark.parametrize("forma", [(1, 1), (1, 513), (517, 1), (3, 2), (64, 1001)])
def test_dimensoes_extremas(tmp_path, forma):
    _ida_e_volta(tmp_path, RNG.integers(0, 65536, (*forma, 3), dtype=np.uint16), filtro=Filtro.ADAPTATIVO)


def test_valores_extremos_e_ordem_dos_bytes(tmp_path):
    img = np.zeros((4, 6, 3), dtype=np.uint16)
    img[0] = 65535
    img[1, :, 0], img[1, :, 1], img[1, :, 2] = 0x0102, 0xFF00, 0x00FF  # detecta troca de bytes
    img[2] = np.arange(18, dtype=np.uint16).reshape(6, 3) * 3641
    _ida_e_volta(tmp_path, img)
    _ida_e_volta(tmp_path, img, filtro=Filtro.PAETH)


def test_visoes_nao_contiguas_como_as_do_pipeline(tmp_path):
    base = _foto_sintetica(120, 90)
    recorte_girado = base[7:101, 3:85].transpose(1, 0, 2)[::-1]  # recorte + rotação de 90°
    assert not recorte_girado.flags.c_contiguous
    _ida_e_volta(tmp_path, recorte_girado, linhas_por_faixa=5)


def test_faixas_de_tamanhos_diferentes_dao_o_mesmo_arquivo(tmp_path):
    img = _foto_sintetica(50, 40)
    a = _gravar(tmp_path, img, "a.png", linhas_por_faixa=1).read_bytes()
    b = _gravar(tmp_path, img, "b.png", linhas_por_faixa=7).read_bytes()
    c = _gravar(tmp_path, img, "c.png").read_bytes()
    assert a == b == c  # determinístico e independente da divisão em faixas


@pytest.mark.parametrize("linhas_por_segmento", [1, 3, 16])
def test_numero_de_nucleos_nao_muda_o_arquivo(tmp_path, linhas_por_segmento):
    """Compressão paralela (D-36): a divisão em segmentos define o arquivo; os núcleos, não."""
    img = _foto_sintetica(50, 40)
    arquivos = {n: _gravar(tmp_path, img, f"n{n}.png", nucleos=n, linhas_por_segmento=linhas_por_segmento,
                           linhas_por_faixa=2).read_bytes() for n in (1, 2, 3, 8)}
    assert len(set(arquivos.values())) == 1
    _ida_e_volta(tmp_path, img, nucleos=8, linhas_por_segmento=linhas_por_segmento)


@pytest.mark.parametrize("filtro", list(Filtro))
@pytest.mark.parametrize("nivel", [0, 1, 6, 9])
def test_segmentos_pequenos_sem_perdas_e_fluxo_zlib_unico(tmp_path, filtro, nivel):
    """Segmentos de 1 a 7 linhas formam UM fluxo zlib válido, lido também pelo zlib do Python
    (que confere o Adler-32 combinado), e a libpng devolve os mesmos pixels."""
    img = _foto_sintetica(29, 17)
    for linhas in (1, 2, 7):
        caminho = _gravar(tmp_path, img, f"s{linhas}.png", nivel=nivel, filtro=filtro, nucleos=4,
                          linhas_por_segmento=linhas)
        fluxo = b"".join(d for t, d in ler_chunks(caminho, incluir_idat=True) if t == b"IDAT")
        assert len(zlib.decompress(fluxo)) == 29 * (1 + 17 * 6)
        assert fluxo[:2] == zlib.compress(b"", nivel)[:2]
        assert np.array_equal(decodificar_libpng(caminho), img)


def test_adler32_combinado_igual_ao_do_zlib():
    dados = RNG.integers(0, 256, 300_000, dtype=np.uint8).tobytes()
    for corte in (0, 1, 5551, 65520, 65521, 65522, 150_000, 299_999, 300_000):
        a, b = dados[:corte], dados[corte:]
        assert adler32_combinar(zlib.adler32(a), zlib.adler32(b), len(b)) == zlib.adler32(dados)
    # vários pedaços em sequência, como os segmentos
    total, inicio = 1, 0
    for fim in (7, 70_000, 70_001, 200_000, 300_000):
        pedaco = dados[inicio:fim]
        total, inicio = adler32_combinar(total, zlib.adler32(pedaco), len(pedaco)), fim
    assert total == zlib.adler32(dados)
    assert adler32_combinar(zlib.adler32(b"\xff" * 10), zlib.adler32(b""), 0) == zlib.adler32(b"\xff" * 10)


def test_varios_idat_com_no_maximo_1_mib(tmp_path):
    img = RNG.integers(0, 65536, (300, 700, 3), dtype=np.uint16)  # ~1,26 MB, incompressível
    caminho = _gravar(tmp_path, img, nivel=0, filtro=Filtro.NENHUM)
    idats = [d for t, d in ler_chunks(caminho, incluir_idat=True) if t == b"IDAT"]
    assert len(idats) == 2 and all(len(d) <= TAMANHO_IDAT for d in idats)
    assert np.array_equal(decodificar_libpng(caminho), img)
    assert caminho.stat().st_size <= tamanho_maximo_png(700, 300)


def test_ordem_dos_chunks_e_conteudo_dos_auxiliares(tmp_path):
    icc = perfil_icc(EspacoCor.PROPHOTO)
    exif = b"II*\x00" + struct.pack("<I", 8) + bytes(6)
    caminho = _gravar(tmp_path, _foto_sintetica(10, 10),
                      chunks_auxiliares=[chunk_iccp("ProPhoto-v4", icc), chunk_exif(exif), chunk_texto("Software", "AeroRAW")])
    chunks = ler_chunks(caminho)
    assert [t for t, _ in chunks] == [b"IHDR", b"iCCP", b"eXIf", b"tEXt", b"IDAT", b"IEND"]
    assert struct.unpack(">IIBBBBB", chunks[0][1]) == (10, 10, 16, 2, 0, 0, 0)
    assert extrair_iccp(chunks[1][1]) == ("ProPhoto-v4", icc)
    assert chunks[2][1] == exif
    assert chunks[3][1] == b"Software\x00AeroRAW"


def test_cancelamento_e_progresso(tmp_path):
    img = _foto_sintetica(40, 10)
    fracoes = []
    _gravar(tmp_path, img, linhas_por_segmento=10, progresso=fracoes.append)
    assert fracoes == [0.25, 0.5, 0.75, 1.0]
    chamadas = iter([False, False, True])  # antes de começar, depois do 1º e depois do 2º segmento
    with pytest.raises(ConversaoCancelada):
        _gravar(tmp_path, img, "c.png", linhas_por_segmento=10, nucleos=3, cancelado=lambda: next(chamadas))
    f = io.BytesIO()
    with pytest.raises(ConversaoCancelada):  # cancelado antes de começar: nada é gravado
        codificar_png16(f, img, cancelado=lambda: True)
    assert f.tell() == 0


def test_entradas_invalidas():
    f = io.BytesIO()
    with pytest.raises(FalhaInesperada):
        codificar_png16(f, np.zeros((2, 2, 3), dtype=np.uint8))       # 8 bits: nunca
    with pytest.raises(FalhaInesperada):
        codificar_png16(f, np.zeros((2, 2, 4), dtype=np.uint16))      # RGBA
    with pytest.raises(FalhaInesperada):
        codificar_png16(f, np.zeros((2, 2, 3), dtype=np.uint16), nivel=10)
    with pytest.raises(FalhaInesperada):
        chunk_iccp(" nome com espaço inicial", b"x")
    with pytest.raises(FalhaInesperada):
        chunk_exif(b"Exif\x00\x00II*\x00")  # o eXIf não leva o prefixo "Exif"


def _png_valido(tmp_path):
    return _gravar(tmp_path, _foto_sintetica(20, 20), "v.png").read_bytes()


def test_ler_chunks_detecta_danos(tmp_path):
    original = _png_valido(tmp_path)
    casos = {
        "crc": bytearray(original),
        "truncado": original[:-20],
        "lixo_no_fim": original + b"extra",
        "assinatura": b"\x00" + original[1:],
    }
    casos["crc"][40] ^= 0x01  # um bit dentro do IHDR/IDAT
    for nome, dados in casos.items():
        caminho = tmp_path / f"{nome}.png"
        caminho.write_bytes(bytes(dados))
        with pytest.raises(FalhaVerificacao):
            ler_chunks(caminho)


def test_libpng_recusa_dados_corrompidos_mesmo_com_crc_correto(tmp_path):
    """Dano nos dados comprimidos com CRC recalculado: a estrutura parece íntegra,
    mas a libpng (adler-32/inflate) recusa — por isso a verificação decodifica de verdade."""
    original = _png_valido(tmp_path)
    pos = original.index(b"IDAT")
    comprimento = struct.unpack(">I", original[pos - 4 : pos])[0]
    dados = bytearray(original[pos + 4 : pos + 4 + comprimento])
    dados[len(dados) // 2] ^= 0xFF
    novo = original[: pos - 4] + montar_chunk(b"IDAT", bytes(dados)) + original[pos + 8 + comprimento :]
    caminho = tmp_path / "corrompido.png"
    caminho.write_bytes(novo)
    ler_chunks(caminho)  # estrutura e CRCs válidos
    with pytest.raises(FalhaVerificacao):
        decodificar_libpng(caminho)


def test_tamanho_maximo_e_conservador(tmp_path):
    for forma in [(1, 1), (50, 333), (300, 700)]:
        img = RNG.integers(0, 65536, (*forma, 3), dtype=np.uint16)
        caminho = _gravar(tmp_path, img, nivel=0, filtro=Filtro.NENHUM)
        assert caminho.stat().st_size <= tamanho_maximo_png(forma[1], forma[0])


def test_ihdr_e_assinatura_crus(tmp_path):
    dados = _png_valido(tmp_path)
    assert dados[:8] == ASSINATURA_PNG
    assert dados[12:16] == b"IHDR" and zlib.crc32(dados[12:29]) == struct.unpack(">I", dados[29:33])[0]
