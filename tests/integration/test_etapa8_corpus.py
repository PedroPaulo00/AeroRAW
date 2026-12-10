"""Etapa 8 com CR2 reais: lista em grupo, dados pessoais, cancelamento rápido, núcleos e retratos reais.

As fotos de ``tests/corpus_usuario`` são do usuário (não CC0, não distribuídas): os testes que as
usam são pulados quando a pasta não existe. Nenhum valor pessoal é escrito aqui; as mensagens de
falha mostram só os NOMES das tags.
"""
import json
import os
import shutil
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from conftest import RAIZ, arquivo_do_corpus

from aeroraw.config.modes import OpcoesGravacao
from aeroraw.core.errors import ConversaoCancelada, FalhaMetadados
from aeroraw.core.hashing import sha256_arquivo, sha256_pixels
from aeroraw.core.metadata import MetadadosCamera, executar_exiftool, ler_metadados_varios
from aeroraw.core.pipeline import planejar, revelar
from aeroraw.core.png_writer import ler_chunks
from aeroraw.core.raw_decoder import ler_dimensoes
from aeroraw.core.validator import decodificar_libpng
from aeroraw.jobs.previa import itens_da_lista
from aeroraw.jobs.tasks import converter_arquivo
from aeroraw.jobs.worker import ProcessoTrabalho

pytestmark = pytest.mark.corpus

PEQUENO = "EOS_350D__IMG_1707.CR2"      # dono e número de série só nas notas do fabricante
COMPLETO = "EOS_80D__IMG_0096.CR2"      # autor, direitos autorais, dono e séries no EXIF
GRANDE = "EOS_5DS_R___DSR2002.CR2"      # 50 MP: a revelação mais longa do acervo
USUARIO = RAIZ / "tests" / "corpus_usuario"
FOTOS_USUARIO = sorted(USUARIO.glob("*.CR2")) if USUARIO.is_dir() else []
RAPIDA = OpcoesGravacao(compressao=1)

_TAGS_PESSOAIS = ("-IFD0:Artist", "-IFD0:Copyright", "-ExifIFD:OwnerName", "-ExifIFD:SerialNumber",
                  "-ExifIFD:LensSerialNumber", "-Canon:OwnerName", "-Canon:SerialNumber",
                  "-Canon:InternalSerialNumber", "-Canon:LensSerialNumber")


@pytest.fixture(scope="module")
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


def _ler(caminho, *argumentos) -> dict:
    return json.loads(executar_exiftool(["-j", "-G1", "-a", *argumentos, os.path.abspath(caminho)]).decode("utf-8"))[0]


# ------------------------------------------------------------------ lista em grupo
def test_metadados_de_varios_arquivos_numa_chamada(tmp_path):
    original = arquivo_do_corpus(PEQUENO)
    acentuado = tmp_path / "Férias ção 日本" / "-x foto.CR2"  # acentos e um nome que começa com hífen
    acentuado.parent.mkdir()
    shutil.copyfile(original, acentuado)
    quebrada = tmp_path / "quebrada.CR2"
    quebrada.write_bytes(b"lixo" * 10)
    caminhos = [str(original), str(acentuado), str(tmp_path / "nao_existe.CR2"), str(quebrada)]
    r = ler_metadados_varios(caminhos)
    chave = lambda c: os.path.normcase(os.path.abspath(c))  # noqa: E731
    assert list(r) == [chave(c) for c in caminhos]
    assert r[chave(original)].modelo == r[chave(acentuado)].modelo == "Canon EOS 350D DIGITAL"
    assert isinstance(r[chave(caminhos[2])], FalhaMetadados)  # só o que falta falha
    assert isinstance(r[chave(quebrada)], MetadadosCamera) and r[chave(quebrada)].modelo is None


def test_itens_da_lista_um_resultado_por_foto(tmp_path):
    bons = [arquivo_do_corpus(PEQUENO), arquivo_do_corpus(COMPLETO)]
    quebrada = tmp_path / "quebrada.CR2"
    quebrada.write_bytes(b"lixo" * 10)
    caminhos = [str(bons[0]), str(tmp_path / "nao_existe.CR2"), str(quebrada), str(bons[1])]
    r = itens_da_lista(caminhos)
    assert len(r) == 4
    (a, ea), (b, eb), (c, ec), (d, ed) = r
    assert ea is None and ed is None and a.miniatura is not None and d.miniatura is not None
    assert eb["codigo"] == "arquivo_nao_encontrado" and ec["codigo"] == "formato_invalido" and b is None is c
    for item, cr2 in ((a, bons[0]), (d, bons[1])):
        assert item.inspecao.dimensoes == ler_dimensoes(str(cr2))
        assert item.inspecao.sha256 is None  # a lista não lê o arquivo inteiro
        assert item.inspecao.tamanho_bytes == cr2.stat().st_size and item.inspecao.metadados is not None
    assert d.inspecao.metadados.qualidade_sraw == 2  # o 80D do acervo é sRAW: a fila estima pelo tipo


# ------------------------------------------------------------------ dados pessoais
def _pessoais_no_cr2(cr2) -> dict[str, str]:
    """Valores pessoais (texto com 4+ caracteres) que o CR2 tem, pelo nome da tag."""
    lidos = _ler(cr2, *_TAGS_PESSOAIS)
    lidos.pop("SourceFile")
    return {k: str(v).strip() for k, v in lidos.items() if len(str(v).strip()) >= 4}


def _presentes(png, valores: dict[str, str]) -> list[str]:
    dados = Path(png).read_bytes()
    return sorted(tag for tag, valor in valores.items() if valor.encode("utf-8") in dados)


_CASOS = [PEQUENO, COMPLETO] + (["usuario"] if FOTOS_USUARIO else [])


@pytest.mark.parametrize("caso", _CASOS)
def test_remover_dados_pessoais(trabalho, tmp_path, caso):
    cr2 = FOTOS_USUARIO[0] if caso == "usuario" else arquivo_do_corpus(caso)
    pessoais = _pessoais_no_cr2(cr2)
    assert pessoais, "o CR2 escolhido precisa ter dados pessoais para o teste valer"
    sha_antes = sha256_arquivo(cr2)
    normal = trabalho.executar(converter_arquivo, str(cr2), None,
                               OpcoesGravacao(pasta_destino=str(tmp_path / "normal"), compressao=1), tempo_limite=600)
    sem = trabalho.executar(converter_arquivo, str(cr2), None,
                            OpcoesGravacao(pasta_destino=str(tmp_path / "sem"), compressao=1,
                                           remover_dados_pessoais=True), tempo_limite=600)
    # contraprova: na conversão normal os campos pessoais estão nos bytes do PNG (a busca funciona)
    achados_normal = _presentes(normal.caminho_png, pessoais)
    assert achados_normal
    # com a opção, nenhum deles aparece nos bytes do arquivo, e o ExifTool não enxerga nenhum
    assert _presentes(sem.caminho_png, pessoais) == []
    lido = _ler(sem.caminho_png)
    proibidos = sorted(k for k in lido if k.split(":")[0].startswith(("GPS", "Canon", "MakerNotes"))
                       or k.split(":")[-1] in ("Artist", "Copyright", "XPAuthor", "OwnerName", "SerialNumber",
                                               "LensSerialNumber", "ImageUniqueID", "InternalSerialNumber"))
    assert proibidos == []
    # o que não é pessoal continua: câmera, data, exposição (e a lente quando está no EXIF)
    completo = _ler(normal.caminho_png)
    for tag in ("IFD0:Make", "IFD0:Model", "ExifIFD:DateTimeOriginal", "ExifIFD:ExposureTime", "ExifIFD:FNumber",
                "ExifIFD:ISO", "ExifIFD:LensModel", "IFD0:Orientation"):
        assert lido.get(tag) == completo.get(tag), tag
    # a conferência virou um item do relatório, aprovado com evidência
    item = [i for i in sem.itens if i.nome == "Dados pessoais removidos"]
    assert len(item) == 1 and item[0].aprovado and item[0].evidencia
    assert not [i for i in normal.itens if i.nome == "Dados pessoais removidos"]
    # os pixels não mudam e o original fica intacto
    assert sem.sha256_pixels == normal.sha256_pixels and sha256_arquivo(cr2) == sha_antes


# ------------------------------------------------------------------ cancelamento rápido
def test_cancelar_dentro_da_libraw_e_rapido(tmp_path):
    """Durante a revelação a LibRaw não consulta o cancelamento: o processo é encerrado (D-36)."""
    cr2 = str(arquivo_do_corpus(GRANDE))
    destino = tmp_path / "saida"
    marcos: dict[str, float] = {}
    with ProcessoTrabalho() as t:
        t.executar(divmod, 1, 1)  # processo já iniciado: a medida não inclui a partida

        def progrediu(etapa, _fracao):
            if etapa == "Revelando o RAW" and "disparado" not in marcos:
                marcos["disparado"] = 1

                def cancelar():
                    time.sleep(1.5)  # já dentro da LibRaw (a revelação do 5DS R leva ~5 s)
                    marcos["pedido"] = time.monotonic()
                    t.pedir_cancelamento()

                threading.Thread(target=cancelar, daemon=True).start()

        with pytest.raises(ConversaoCancelada) as erro:
            t.executar(converter_arquivo, cr2, None, OpcoesGravacao(pasta_destino=str(destino)), tempo_limite=300,
                       ao_progredir=progrediu)
        latencia = time.monotonic() - marcos["pedido"]
    assert latencia < 1.5, f"cancelamento levou {latencia:.2f} s"
    assert "nada gravado" in erro.value.detalhe
    assert not destino.exists() or list(destino.iterdir()) == []


# ------------------------------------------------------------------ núcleos e retratos reais
def test_resultado_nao_depende_dos_nucleos(tmp_path):
    cr2 = str(arquivo_do_corpus(PEQUENO))
    um = converter_arquivo(cr2, None, OpcoesGravacao(pasta_destino=str(tmp_path / "1")), nucleos=1)
    varios = converter_arquivo(cr2, None, OpcoesGravacao(pasta_destino=str(tmp_path / "8")), nucleos=8)
    assert um.sha256_pixels == varios.sha256_pixels and um.info.estatisticas == varios.info.estatisticas
    # a divisão em segmentos é fixa: os dados comprimidos (IDAT) são os mesmos, byte a byte
    idat = lambda png: b"".join(d for tipo, d in ler_chunks(png) if tipo == b"IDAT")  # noqa: E731
    assert idat(um.caminho_png) == idat(varios.caminho_png) and um.tamanho_png == varios.tamanho_png


@pytest.mark.skipif(not FOTOS_USUARIO, reason="sem tests/corpus_usuario (fotos locais do usuário)")
@pytest.mark.parametrize("cr2", FOTOS_USUARIO, ids=lambda p: p.stem)
def test_fotos_do_usuario(trabalho, tmp_path, cr2):
    """Fotos reais de 2025, quatro em retrato (Orientation 8): conversão completa aprovada."""
    orientacao = _ler(cr2, "-n", "-IFD0:Orientation")["IFD0:Orientation"]
    plano = planejar(str(cr2))
    r = trabalho.executar(converter_arquivo, str(cr2), None, OpcoesGravacao(pasta_destino=str(tmp_path)),
                          tempo_limite=600)
    assert all(i.aprovado in (True, None) for i in r.itens)
    assert (r.info.largura, r.info.altura) == (plano.largura, plano.altura)
    em_pe = orientacao in (5, 6, 7, 8)
    assert (r.info.altura > r.info.largura) is em_pe
    t = _ler(r.caminho_png, "-n", "-PNG:ImageWidth", "-PNG:ImageHeight", "-IFD0:Orientation",
             "-ExifIFD:ExifImageWidth", "-ExifIFD:ExifImageHeight")
    assert (t["PNG:ImageWidth"], t["PNG:ImageHeight"]) == (r.info.largura, r.info.altura)
    assert (t["ExifIFD:ExifImageWidth"], t["ExifIFD:ExifImageHeight"]) == (r.info.largura, r.info.altura)
    assert t["IFD0:Orientation"] == 1


@pytest.mark.skipif(not FOTOS_USUARIO, reason="sem tests/corpus_usuario (fotos locais do usuário)")
def test_retrato_real_ponto_a_ponto(tmp_path):
    """O PNG de um retrato real é a revelação, girada, elemento a elemento (não só o hash)."""
    cr2 = next(p for p in FOTOS_USUARIO if _ler(p, "-n", "-IFD0:Orientation")["IFD0:Orientation"] == 8)
    r = converter_arquivo(str(cr2), None, OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1))
    png = decodificar_libpng(r.caminho_png)
    um_nucleo = revelar(str(cr2), nucleos=1).imagem
    assert png.shape[0] > png.shape[1] and np.array_equal(png, um_nucleo)
    assert sha256_pixels(png) == r.sha256_pixels
