"""Gravação atômica (nunca sobrescreve sem autorização) e verificação do PNG gravado."""
import errno
import hashlib
import os
import re
import struct
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from aeroraw.core import errors, gravacao, validator
from aeroraw.core.color import EspacoCor, perfil_icc
from aeroraw.core.errors import (
    ConversaoCancelada,
    DestinoExistente,
    EspacoInsuficiente,
    FalhaGravacao,
    FalhaMetadados,
    FalhaVerificacao,
)
from aeroraw.core.metadata import MetadadosCamera
from aeroraw.core.gravacao import (
    PoliticaDuplicados,
    caminho_destino,
    gravar_atomicamente,
    limpar_parciais,
    preparar_pasta,
    verificar_espaco,
)
from aeroraw.core.hashing import sha256_pixels
from aeroraw.core.png_writer import chunk_exif, chunk_iccp, codificar_png16, montar_chunk
from aeroraw.core.validator import conferir_metadados, verificar_png, versao_libpng

ICC = perfil_icc(EspacoCor.SRGB)
EXIF = b"II*\x00" + struct.pack("<I", 8) + bytes(6)
IMG = (np.arange(12 * 9 * 3, dtype=np.uint16).reshape(12, 9, 3) * 601)


def _sem_restos(pasta):
    return not list(pasta.glob("*.partial"))


def _escrever(dados=b"conteudo"):
    return lambda f: f.write(dados)


def _nada(_):
    return None


def _sha(caminho):
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


# ---------------------------------------------------------------- destino

def test_caminho_destino(tmp_path):
    cr2 = tmp_path / "Férias" / "IMG_0001.CR2"
    assert caminho_destino(cr2) == tmp_path / "Férias" / "IMG_0001.png"
    assert caminho_destino(cr2, tmp_path / "saída") == tmp_path / "saída" / "IMG_0001.png"


def test_preparar_pasta(tmp_path):
    pasta = tmp_path / "a" / "b ção" / "日本"
    preparar_pasta(pasta)
    assert pasta.is_dir()
    arquivo = tmp_path / "um_arquivo"
    arquivo.write_bytes(b"x")
    with pytest.raises(FalhaGravacao):
        preparar_pasta(arquivo)


def test_verificar_espaco(tmp_path, monkeypatch):
    monkeypatch.setattr(gravacao.shutil, "disk_usage", lambda _: SimpleNamespace(free=50 * 2**20))
    verificar_espaco(tmp_path, 10 * 2**20)
    with pytest.raises(EspacoInsuficiente) as e:
        verificar_espaco(tmp_path, 40 * 2**20)
    assert "MB livres" in e.value.mensagem


# ---------------------------------------------------------------- publicação

def test_grava_e_publica_sem_restos(tmp_path):
    final = tmp_path / "foto.png"
    assert gravar_atomicamente(final, _escrever(), _nada) == final
    assert final.read_bytes() == b"conteudo" and _sem_restos(tmp_path)


def test_renomear_nunca_sobrescreve(tmp_path):
    final = tmp_path / "foto.png"
    final.write_bytes(b"existente")
    antes = _sha(final)
    p1 = gravar_atomicamente(final, _escrever(b"novo1"), _nada, PoliticaDuplicados.RENOMEAR)
    p2 = gravar_atomicamente(final, _escrever(b"novo2"), _nada, PoliticaDuplicados.RENOMEAR)
    assert (p1.name, p2.name) == ("foto (1).png", "foto (2).png")
    assert _sha(final) == antes and p1.read_bytes() == b"novo1" and _sem_restos(tmp_path)


def test_pular_mantem_o_existente(tmp_path):
    final = tmp_path / "foto.png"
    final.write_bytes(b"existente")
    with pytest.raises(DestinoExistente):
        gravar_atomicamente(final, _escrever(), _nada, PoliticaDuplicados.PULAR)
    assert final.read_bytes() == b"existente" and _sem_restos(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["foto.png"]


def test_substituir_so_quando_pedido(tmp_path):
    final = tmp_path / "foto.png"
    final.write_bytes(b"existente")
    assert gravar_atomicamente(final, _escrever(b"novo"), _nada, PoliticaDuplicados.SUBSTITUIR) == final
    assert final.read_bytes() == b"novo" and _sem_restos(tmp_path)


def test_padrao_e_renomear():
    import inspect

    assert inspect.signature(gravar_atomicamente).parameters["politica"].default is PoliticaDuplicados.RENOMEAR


@pytest.mark.parametrize("falha", [
    FalhaVerificacao(detalhe="teste"), ConversaoCancelada(), KeyboardInterrupt(), RuntimeError("x"),
], ids=["verificacao", "cancelamento", "interrupcao", "erro_qualquer"])
def test_qualquer_falha_nao_deixa_nada(tmp_path, falha):
    final = tmp_path / "foto.png"

    def verificar(_):
        raise falha

    with pytest.raises(type(falha)):
        gravar_atomicamente(final, _escrever(), verificar)
    assert list(tmp_path.iterdir()) == []


def test_falha_no_meio_da_escrita(tmp_path):
    def escrever(f):
        f.write(b"metade")
        raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.raises(EspacoInsuficiente):
        gravar_atomicamente(tmp_path / "foto.png", escrever, _nada)
    assert list(tmp_path.iterdir()) == []


def test_limpar_parciais(tmp_path):
    final = tmp_path / "foto [1].png"  # colchetes não podem virar padrão do glob
    for nome in ("foto [1].png.123-ab12cd34.partial", "foto [1].png.1234-ab12cd34.partial",
                 "foto [1].png.9-ab12cd34.partial", "outra.png.123-ab12cd34.partial"):
        (tmp_path / nome).write_bytes(b"x")
    final.write_bytes(b"pronto")
    removidos = limpar_parciais(final, [123, 9, 123])
    assert sorted(p.name for p in removidos) == ["foto [1].png.123-ab12cd34.partial", "foto [1].png.9-ab12cd34.partial"]
    # o PID 1234 começa com 123, mas é outro processo; "outra.png" é outro destino
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "foto [1].png", "foto [1].png.1234-ab12cd34.partial", "outra.png.123-ab12cd34.partial"]
    assert limpar_parciais(final, []) == []


def test_parcial_leva_o_pid_de_quem_grava(tmp_path):
    vistos = []
    gravar_atomicamente(tmp_path / "foto.png", _escrever(), vistos.append)
    assert re.fullmatch(rf"foto\.png\.{os.getpid()}-[0-9a-f]{{8}}\.partial", vistos[0].name)


@pytest.mark.skipif(errors.caminhos_longos_ativos(), reason="o Windows desta máquina aceita caminhos longos")
def test_caminho_longo_demais_tem_mensagem_clara_e_e_recusado_cedo(tmp_path):
    """Etapa 9 (medido com LongPathsEnabled = 0): o Windows dizia 'arquivo não encontrado' para
    uma foto que existe, e um destino longo só falhava depois da revelação inteira."""
    pasta = tmp_path / ("x" * (errors.LIMITE_CAMINHO - len(str(tmp_path)) - 14))
    assert len(str(pasta)) < 248  # a pasta cabe (limite de pastas do Windows)...
    preparar_pasta(pasta)
    final = pasta / "IMG_0001.png"
    assert len(str(final)) <= errors.LIMITE_CAMINHO  # ...e o PNG também, mas o parcial não
    with pytest.raises(FalhaGravacao, match="limite do Windows") as e:
        gravacao.conferir_comprimento(final)
    assert "caracteres" in e.value.mensagem and ".partial" in e.value.detalhe
    gravacao.conferir_comprimento(tmp_path / "curto.png")  # caminho curto: nada a recusar
    longa = tmp_path / ("y" * 150) / ("z" * 150)
    with pytest.raises(FalhaGravacao, match="pasta de destino de caminho mais curto"):
        preparar_pasta(longa)
    erro = errors.traduzir_oserror(FileNotFoundError(2, "x"), str(longa / "foto.CR2"))
    assert isinstance(erro, errors.ArquivoInacessivel) and "Mova a foto" in erro.mensagem
    curto = errors.traduzir_oserror(FileNotFoundError(2, "x"), str(tmp_path / "foto.CR2"))
    assert isinstance(curto, errors.ArquivoNaoEncontrado)  # contraprova: caminho curto segue igual


# ---------------------------------------------------------------- verificador

def _png(tmp_path, img=IMG, auxiliares=None, nome="v.png"):
    caminho = tmp_path / nome
    with open(caminho, "wb") as f:
        codificar_png16(f, img, chunks_auxiliares=auxiliares if auxiliares is not None
                        else [chunk_iccp("sRGB-v4", ICC), chunk_exif(EXIF)])
    return caminho


def test_verificacao_aprovada(tmp_path):
    r = verificar_png(_png(tmp_path), 9, 12, sha256_pixels(IMG), ICC, EXIF)
    assert r.chunks == ("IHDR", "iCCP", "eXIf", "IDAT", "IEND")
    assert r.icc_identico and r.exif_identico and r.sha256_pixels == sha256_pixels(IMG)


def test_verificacao_sem_exif_por_opcao(tmp_path):
    caminho = _png(tmp_path, auxiliares=[chunk_iccp("sRGB-v4", ICC)])
    assert verificar_png(caminho, 9, 12, sha256_pixels(IMG), ICC, None).exif_identico is None
    with pytest.raises(FalhaVerificacao):
        verificar_png(_png(tmp_path, nome="com.png"), 9, 12, sha256_pixels(IMG), ICC, None)


@pytest.mark.parametrize("caso", ["dimensoes", "icc", "sem_icc", "exif", "pixels", "icc_depois_dos_dados"])
def test_verificacao_reprova(tmp_path, caso):
    sha, icc, exif, largura = sha256_pixels(IMG), ICC, EXIF, 9
    caminho = _png(tmp_path)
    if caso == "dimensoes":
        largura = 10
    elif caso == "icc":
        icc = perfil_icc(EspacoCor.PROPHOTO)
    elif caso == "sem_icc":
        caminho = _png(tmp_path, auxiliares=[chunk_exif(EXIF)], nome="s.png")
    elif caso == "exif":
        exif = EXIF + b"\x00"
    elif caso == "pixels":
        outra = IMG.copy()
        outra[5, 5, 1] += 1  # um único nível em um único canal
        sha = sha256_pixels(outra)
    elif caso == "icc_depois_dos_dados":
        dados = caminho.read_bytes()
        iccp = chunk_iccp("sRGB-v4", ICC)
        sem = dados.replace(iccp, b"")
        fim = sem.rindex(b"IEND") - 4
        caminho.write_bytes(sem[:fim] + iccp + sem[fim:])
    with pytest.raises(FalhaVerificacao):
        verificar_png(caminho, largura, 12, sha, icc, exif)


def test_verificacao_registra_itens_com_evidencia(tmp_path):
    r = verificar_png(_png(tmp_path), 9, 12, sha256_pixels(IMG), ICC, EXIF)
    nomes = [i.nome for i in r.itens]
    assert nomes == ["Estrutura PNG", "16 bits por canal, 3 canais", "Resolução", "Perfil ICC", "Bloco EXIF",
                     "Decodificação independente", "Pixels idênticos à revelação", "PSNR / SSIM"]
    assert all(i.aprovado for i in r.itens[:-1]) and r.itens[-1].aprovado is None  # PSNR/SSIM: não se aplica
    assert all(i.evidencia for i in r.itens)
    assert "libpng" in r.itens[5].evidencia and sha256_pixels(IMG)[:16] in r.itens[6].evidencia
    sem = verificar_png(_png(tmp_path, auxiliares=[chunk_iccp("sRGB-v4", ICC)], nome="s.png"),
                        9, 12, sha256_pixels(IMG), ICC, None)
    assert [i.aprovado for i in sem.itens if i.nome == "Bloco EXIF"] == [None]


def test_decodificacao_por_mapeamento_solta_o_arquivo(tmp_path):
    """Etapa 8: a libpng lê o PNG mapeado na memória (sem cópia); o mapa fecha antes da publicação."""
    import os

    png = _png(tmp_path, nome="mapeado.png.partial")
    assert np.array_equal(validator.decodificar_libpng(png), IMG)
    os.replace(png, tmp_path / "mapeado.png")  # no Windows, um mapa aberto impediria isto
    assert not png.exists()


def test_png_vazio_ou_truncado_vira_falha_de_verificacao(tmp_path):
    vazio = tmp_path / "vazio.png"
    vazio.write_bytes(b"")
    truncado = tmp_path / "truncado.png"
    truncado.write_bytes(_png(tmp_path).read_bytes()[:60])
    for caminho in (vazio, truncado):
        with pytest.raises(FalhaVerificacao):
            validator.decodificar_libpng(caminho)


def test_versao_libpng():
    assert re.fullmatch(r"OpenCV [\d.]+, libpng [\d.]+", versao_libpng())


# ------------------------------------------------- metadados lidos de volta (leitor externo simulado)

MD_CR2 = MetadadosCamera("Canon", "Canon EOS 350D DIGITAL", None, 1, "2008:05:23 14:51:02", None,
                         None, None, None, False)
LIDO_OK = {
    "PNG:ImageWidth": 9, "PNG:ImageHeight": 12, "PNG:BitDepth": 16, "PNG:ColorType": 2,
    "ICC_Profile:ProfileDescription": "ROMM", "IFD0:Orientation": 1, "ExifIFD:ExifImageWidth": 9,
    "ExifIFD:ExifImageHeight": 12, "ExifIFD:ColorSpace": 65535, "IFD0:Make": "Canon",
    "IFD0:Model": "Canon EOS 350D DIGITAL", "ExifIFD:DateTimeOriginal": "2008:05:23 14:51:02",
}


def _conferir(monkeypatch, lido, espaco=EspacoCor.PROPHOTO, com_exif=True, md=MD_CR2, sem_pessoais=False):
    pedidos = []

    def ler(_c, conferir_dados_pessoais=False):
        pedidos.append(conferir_dados_pessoais)
        return dict(lido)

    monkeypatch.setattr(validator, "ler_metadados_png", ler)
    resultado = conferir_metadados("x.png", 9, 12, espaco, md, com_exif, sem_pessoais)
    assert pedidos == [com_exif and sem_pessoais]  # só pede os campos pessoais quando vai conferi-los
    return resultado


def test_metadados_conferidos(monkeypatch):
    itens, lido = _conferir(monkeypatch, LIDO_OK)
    assert [(i.nome, i.aprovado) for i in itens] == [("Metadados lidos de volta", True)]
    assert "ROMM" in itens[0].evidencia and "Orientation 1" in itens[0].evidencia
    assert lido == LIDO_OK


@pytest.mark.parametrize("chave,valor", [
    ("PNG:ImageWidth", 10), ("PNG:BitDepth", 8), ("PNG:ColorType", 6),
    ("ICC_Profile:ProfileDescription", "sRGB"), ("IFD0:Orientation", 6), ("ExifIFD:ExifImageHeight", 13),
    ("ExifIFD:ColorSpace", 1), ("IFD0:Model", "Canon EOS 5D"), ("ExifIFD:DateTimeOriginal", "2001:01:01 00:00:00"),
    ("IFD0:Make", None), ("ExifIFD:DateTimeOriginal", None),  # data VÁLIDA no CR2 que some do PNG
])
def test_cada_divergencia_de_metadados_reprova(monkeypatch, chave, valor):
    lido = dict(LIDO_OK)
    if valor is None:
        del lido[chave]
    else:
        lido[chave] = valor
    with pytest.raises(FalhaVerificacao) as erro:
        _conferir(monkeypatch, lido)
    assert chave in erro.value.detalhe


def test_metadados_srgb_e_sem_exif(monkeypatch):
    srgb = dict(LIDO_OK, **{"ICC_Profile:ProfileDescription": "sRGB", "ExifIFD:ColorSpace": 1})
    assert _conferir(monkeypatch, srgb, EspacoCor.SRGB)[0][0].aprovado
    so_png = {k: v for k, v in LIDO_OK.items() if k.startswith(("PNG:", "ICC_Profile:"))}
    assert _conferir(monkeypatch, so_png, com_exif=False)[0][0].aprovado
    with pytest.raises(FalhaVerificacao) as erro:
        _conferir(monkeypatch, LIDO_OK, com_exif=False)  # EXIF num PNG que deveria estar sem
    assert "sem metadados" in erro.value.detalhe


def test_metadados_do_cr2_indisponiveis_nao_impedem_a_conferencia(monkeypatch):
    assert _conferir(monkeypatch, dict(LIDO_OK, **{"IFD0:Model": "qualquer"}), md=None)[0][0].aprovado


# O que o ExifTool 13.66 fez com cada data danificada (medido na Etapa 9 com CR2 adulterados)
@pytest.mark.parametrize("data_cr2,data_png", [
    ("0000:00:00 00:00:00", None),                       # relógio nunca ajustado: some do PNG
    (":  :     :  :", None),                             # data em branco (como o ExifTool a lê)
    ("2008:05:23 14:51?02", "2008:05:23 14:51:02"),      # separador danificado: consertado
    ("2008:05:2X 14:51:02", "2008:05:02 14:51:02"),      # dígito danificado: o ExifTool inventa o dia
    ("2008:02:30 10:00:00", "2008:02:30 10:00:00"),      # dia que não existe no calendário
], ids=["zeros", "em_branco", "separador", "digito", "dia_inexistente"])
def test_data_invalida_do_cr2_nao_reprova_e_fica_registrada(monkeypatch, data_cr2, data_png):
    lido = dict(LIDO_OK)
    if data_png is None:
        del lido["ExifIFD:DateTimeOriginal"]
    else:
        lido["ExifIFD:DateTimeOriginal"] = data_png
    itens, _ = _conferir(monkeypatch, lido, md=replace(MD_CR2, data_hora_original=data_cr2))
    assert itens[0].aprovado
    assert "inválida ou desconhecida" in itens[0].evidencia and repr(data_cr2) in itens[0].evidencia
    assert f"no PNG: {data_png!r}" in itens[0].evidencia


def test_dados_pessoais_removidos_conferidos(monkeypatch):
    itens, _ = _conferir(monkeypatch, dict(LIDO_OK, **{"PNG:Software": "AeroRAW"}), sem_pessoais=True)
    assert [(i.nome, i.aprovado) for i in itens] == [("Metadados lidos de volta", True),
                                                      ("Dados pessoais removidos", True)]
    # sem EXIF não há o que remover: nada é pedido nem acrescentado
    so_png = {k: v for k, v in LIDO_OK.items() if k.startswith(("PNG:", "ICC_Profile:"))}
    assert [i.nome for i in _conferir(monkeypatch, so_png, com_exif=False, sem_pessoais=True)[0]] == [
        "Metadados lidos de volta"]


@pytest.mark.parametrize("chave", ["IFD0:Artist", "ExifIFD:SerialNumber", "GPS:GPSLatitude",
                                   "MakerNotes:InternalSerialNumber", "Canon:OwnerName"])
def test_dado_pessoal_presente_reprova(monkeypatch, chave):
    with pytest.raises(FalhaVerificacao) as erro:
        _conferir(monkeypatch, dict(LIDO_OK, **{chave: "x"}), sem_pessoais=True)
    assert chave in erro.value.detalhe and "dados pessoais" in erro.value.detalhe
    # sem a opção, os mesmos campos são esperados (vêm do CR2) e não reprovam
    assert _conferir(monkeypatch, dict(LIDO_OK, **{chave: "x"}))[0][0].aprovado


def test_falha_do_leitor_externo_vira_falha_de_verificacao(monkeypatch):
    def falhar(_c, conferir_dados_pessoais=False):
        raise FalhaMetadados(detalhe="simulada")

    monkeypatch.setattr(validator, "ler_metadados_png", falhar)
    with pytest.raises(FalhaVerificacao) as erro:
        conferir_metadados("x.png", 9, 12, EspacoCor.SRGB, None, True)
    assert "ExifTool" in erro.value.detalhe


def test_verificacao_recusa_8_bits(tmp_path):
    """Um PNG de 8 bits (como o que o Pillow gravaria) nunca passa."""
    import zlib

    linhas = b"".join(b"\x00" + bytes(9 * 3) for _ in range(12))
    png = (b"\x89PNG\r\n\x1a\n" + montar_chunk(b"IHDR", struct.pack(">IIBBBBB", 9, 12, 8, 2, 0, 0, 0))
           + chunk_iccp("sRGB-v4", ICC) + montar_chunk(b"IDAT", zlib.compress(linhas)) + montar_chunk(b"IEND", b""))
    caminho = tmp_path / "oito.png"
    caminho.write_bytes(png)
    with pytest.raises(FalhaVerificacao):
        verificar_png(caminho, 9, 12, sha256_pixels(IMG), ICC, None)
