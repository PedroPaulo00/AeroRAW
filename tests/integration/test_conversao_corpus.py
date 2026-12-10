"""Conversão completa CR2 -> PNG (Etapa 4) sobre CR2 reais, no processo de trabalho.

Cada PNG é conferido por ferramentas INDEPENDENTES do nosso codificador: libpng (pixels),
ExifTool (estrutura, -validate e tags) e LittleCMS via Pillow (perfil ICC; só em teste).
"""
import io
import json
from datetime import datetime

import numpy as np
import pytest
from conftest import arquivo_do_corpus

from aeroraw.config.modes import OpcoesGravacao, OpcoesRevelacao
from aeroraw.core import gravacao
from aeroraw.core.color import EspacoCor, perfil_icc
from aeroraw.core.errors import DestinoExistente, EspacoInsuficiente, FalhaVerificacao
from aeroraw.core.gravacao import PoliticaDuplicados
from aeroraw.core.hashing import sha256_arquivo, sha256_pixels
from aeroraw.core.metadata import executar_exiftool
from aeroraw.core.metricas import comparar
from aeroraw.core.png_writer import extrair_iccp, ler_chunks
from aeroraw.core.relatorio import montar_relatorio, salvar_relatorio, texto_relatorio
from aeroraw.core.validator import conferir_metadados, decodificar_libpng
from aeroraw.jobs import tasks
from aeroraw.jobs.tasks import converter_arquivo, revelar_resumo
from aeroraw.jobs.worker import ProcessoTrabalho

pytestmark = pytest.mark.corpus

PEQUENO = "EOS_350D__IMG_1707.CR2"
SHA_PEQUENO = "8cbb84e04d93b005fe082da9c954122a612b5281af00aa088d767850f343fd38"
SRAW = "EOS_5D_Mark_III__5G4A9396.CR2"
RAPIDA = OpcoesGravacao(compressao=1)


@pytest.fixture(scope="module")
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


def _tags(png, *nomes):
    saida = executar_exiftool(["-j", "-n", "-G1", *[f"-{n}" for n in nomes], str(png)])
    return json.loads(saida.decode("utf-8"))[0]


def _validar_exiftool(png):
    saida = executar_exiftool(["-validate", "-warning", "-error", "-a", "-s3", str(png)]).decode("utf-8")
    return saida.strip().splitlines()


@pytest.fixture(scope="module")
def convertido(trabalho, tmp_path_factory):
    pasta = tmp_path_factory.mktemp("saida") / "Fotos convertidas ção 日本"
    og = OpcoesGravacao(pasta_destino=str(pasta))
    r = trabalho.executar(converter_arquivo, str(arquivo_do_corpus(PEQUENO)), None, og, tempo_limite=600)
    return r, pasta


def test_conversao_padrao(convertido, trabalho):
    r, pasta = convertido
    png = pasta / "EOS_350D__IMG_1707.png"
    assert r.caminho_png == str(png) and not r.nome_alterado
    assert sorted(p.name for p in pasta.iterdir()) == [png.name]  # nenhum .partial deixado
    assert r.sha256_cr2 == SHA_PEQUENO == sha256_arquivo(arquivo_do_corpus(PEQUENO))
    # pixels: libpng == revelação (a mesma revelação, refeita no processo de trabalho)
    assert sha256_pixels(decodificar_libpng(png)) == r.sha256_pixels
    resumo = trabalho.executar(revelar_resumo, str(arquivo_do_corpus(PEQUENO)), tempo_limite=300)
    assert resumo.sha256_pixels == r.sha256_pixels
    assert r.verificacao.chunks == ("IHDR", "iCCP", "eXIf", "tEXt", "IDAT", "IEND")
    assert (r.info.largura, r.info.altura) == (3456, 2304)
    assert r.tamanho_png == png.stat().st_size
    assert r.memoria_pico is not None and set(r.tempos) == {"revelacao", "metadados", "gravacao", "verificacao", "total"}
    # Etapa 5: cada conferência registrada com a sua evidência
    assert [i.nome for i in r.itens] == [
        "Profundidade efetiva acima de 8 bits", "Estrutura PNG", "16 bits por canal, 3 canais", "Resolução",
        "Perfil ICC", "Bloco EXIF", "Decodificação independente", "Pixels idênticos à revelação", "PSNR / SSIM",
        "Metadados lidos de volta", "Original CR2 inalterado"]
    assert [i.aprovado for i in r.itens].count(None) == 1  # só PSNR/SSIM (não se aplica)
    assert all(i.aprovado in (True, None) and i.evidencia for i in r.itens)
    assert r.metadados_cr2.modelo == "Canon EOS 350D DIGITAL" and r.metadados_cr2.iso == 100
    assert r.metadados_png["IFD0:Orientation"] == 1 and r.metadados_png["PNG:BitDepth"] == 16
    assert r.tamanho_cr2 == arquivo_do_corpus(PEQUENO).stat().st_size
    inicio = datetime.fromisoformat(r.inicio)
    assert inicio.tzinfo is not None and abs((datetime.now(inicio.tzinfo) - inicio).total_seconds()) < 3600


def test_relatorio_da_conversao_real(convertido, monkeypatch, tmp_path):
    r, _ = convertido
    rel = montar_relatorio(r)
    json.dumps(rel, allow_nan=False)
    assert rel["resultado"] == "aprovado" and rel["original"]["sha256"] == SHA_PEQUENO
    assert rel["camera"]["modelo"] == "Canon EOS 350D DIGITAL" and rel["camera"]["abertura_f"] == 4.5
    assert rel["png"]["sha256_pixels"] == r.sha256_pixels and rel["png"]["bits_por_canal"] == 16
    assert rel["opcoes"]["revelacao"]["modo"] == "fidelidade_maxima"
    rv = rel["revelacao"]
    assert rv["nivel_branco"] == {"valor": 4069, "origem": "corte_detectado", "tabela_libraw": 4095,
                                  "cortes_por_canal": list(r.info.nivel_branco.cortes_por_canal)}
    assert rv["parametros_fixos_libraw"]["output_bps"] == 16 and rv["parametros_fixos_libraw"]["no_auto_bright"]
    assert rv["parametros_fixos_libraw"]["fbdd_noise_reduction"] == "Off"
    assert len(rel["verificacao"]) == 11 and rel["metadados_lidos_do_png"]["IFD0:Make"] == "Canon"
    import rawpy

    assert rel["ambiente"]["rawpy"] == rawpy.__version__ and rel["ambiente"]["ExifTool"] == "13.66"
    texto = texto_relatorio(rel)
    for trecho in ("APROVADA", "Não foi modificado", "Canon EOS 350D DIGITAL", "ISO 100", "1/30 s", "f/4.5",
                   "160 mm", "3456 x 2304", "[OK] Pixels idênticos à revelação", "[N/A] PSNR / SSIM",
                   "[OK] Metadados lidos de volta", "[OK] Original CR2 inalterado", "Nível de branco: 4069"):
        assert trecho in texto, trecho
    assert "Canon Canon" not in texto
    monkeypatch.setenv("AERORAW_DADOS", str(tmp_path))
    salvo = salvar_relatorio(rel)
    assert json.loads(salvo.read_text(encoding="utf-8")) == rel


def test_metadados_adulterados_sao_detectados(convertido, tmp_path):
    """Contraprova: o leitor externo enxerga uma tag diferente da do CR2 -> reprovado."""
    r, pasta = convertido
    copia = tmp_path / "adulterado.png"
    executar_exiftool(["-IFD0:Model=Canon EOS 5D", "-o", str(copia), str(pasta / "EOS_350D__IMG_1707.png")])
    with pytest.raises(FalhaVerificacao) as erro:
        conferir_metadados(copia, 3456, 2304, EspacoCor.PROPHOTO, r.metadados_cr2, True)
    assert "IFD0:Model" in erro.value.detalhe
    # o original segue aprovado
    assert conferir_metadados(pasta / "EOS_350D__IMG_1707.png", 3456, 2304, EspacoCor.PROPHOTO,
                              r.metadados_cr2, True)[0][0].aprovado


def test_comparacao_entre_duas_conversoes(convertido, trabalho, tmp_path):
    """PSNR/SSIM se aplicam entre DUAS conversões (aqui: AHD contra DHT), nunca RAW contra PNG."""
    r, _ = convertido
    dht = trabalho.executar(converter_arquivo, str(arquivo_do_corpus(PEQUENO)), OpcoesRevelacao(algoritmo="DHT"),
                            OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1), tempo_limite=600)
    c = comparar(decodificar_libpng(r.caminho_png), decodificar_libpng(dht.caminho_png))
    assert not c.identicas and 0.5 < c.fracao_diferente <= 1
    assert 30 < c.psnr_db < 80 and 0.9 < c.ssim < 1  # medidos: ver QUALITY_REPORT (Etapa 5)
    rel = montar_relatorio(dht)
    assert rel["opcoes"]["revelacao"]["modo"] == "personalizado" and rel["revelacao"]["algoritmo"] == "DHT"


def test_png_aprovado_pelo_exiftool(convertido):
    r, pasta = convertido
    png = pasta / "EOS_350D__IMG_1707.png"
    assert _validar_exiftool(png) == ["OK"]
    t = _tags(png, "ImageWidth", "ImageHeight", "BitDepth", "ColorType", "Make", "Model", "Orientation",
              "ExifImageWidth", "ExifImageHeight", "ColorSpace", "ProfileDescription", "Software",
              "DateTimeOriginal", "CanonModelID", "ThumbnailImage")
    assert (t["PNG:ImageWidth"], t["PNG:ImageHeight"], t["PNG:BitDepth"], t["PNG:ColorType"]) == (3456, 2304, 16, 2)
    assert t["IFD0:Make"] == "Canon" and t["IFD0:Model"] == "Canon EOS 350D DIGITAL"
    assert t["IFD0:Orientation"] == 1
    assert (t["ExifIFD:ExifImageWidth"], t["ExifIFD:ExifImageHeight"]) == (3456, 2304)
    assert t["ExifIFD:ColorSpace"] == 65535  # "não calibrado": o espaço é o do ICC (ProPhoto)
    assert t["ICC_Profile:ProfileDescription"] == "ROMM"
    assert t["PNG:Software"].startswith("AeroRAW Converter")
    assert t["ExifIFD:DateTimeOriginal"] == "2008:05:23 14:51:02"
    assert "Canon:CanonModelID" in t           # MakerNotes preservadas
    assert not any(k.endswith("ThumbnailImage") for k in t)  # sem miniatura JPEG


def test_perfil_icc_identico_e_aberto_pela_littlecms(convertido):
    from PIL import ImageCms

    _, pasta = convertido
    iccp = dict(ler_chunks(pasta / "EOS_350D__IMG_1707.png"))[b"iCCP"]
    nome, icc = extrair_iccp(iccp)
    assert nome == "ProPhoto-v4" and icc == perfil_icc(EspacoCor.PROPHOTO)
    assert ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc))).strip() == "ROMM"


def test_renomear_e_pular(convertido, trabalho):
    _, pasta = convertido
    png = pasta / "EOS_350D__IMG_1707.png"
    antes = sha256_arquivo(png)
    cr2 = str(arquivo_do_corpus(PEQUENO))
    with pytest.raises(DestinoExistente):
        trabalho.executar(converter_arquivo, cr2, None,
                          OpcoesGravacao(pasta_destino=str(pasta), duplicados=PoliticaDuplicados.PULAR), tempo_limite=600)
    r = trabalho.executar(converter_arquivo, cr2, None, OpcoesGravacao(pasta_destino=str(pasta), compressao=1),
                          tempo_limite=600)
    assert r.nome_alterado and r.caminho_png.endswith("EOS_350D__IMG_1707 (1).png")
    assert sha256_arquivo(png) == antes  # o existente ficou intacto
    assert sorted(p.name for p in pasta.iterdir()) == ["EOS_350D__IMG_1707 (1).png", "EOS_350D__IMG_1707.png"]


def test_compressao_nao_altera_os_pixels(trabalho, tmp_path):
    cr2 = str(arquivo_do_corpus(SRAW))
    resultados = {n: trabalho.executar(converter_arquivo, cr2, None,
                                       OpcoesGravacao(pasta_destino=str(tmp_path / f"n{n}"), compressao=n),
                                       tempo_limite=600) for n in (0, 9)}
    assert resultados[0].sha256_pixels == resultados[9].sha256_pixels
    assert resultados[9].tamanho_png < resultados[0].tamanho_png


def test_modo_compatibilidade_srgb(trabalho, tmp_path):
    r = trabalho.executar(converter_arquivo, str(arquivo_do_corpus(SRAW)), OpcoesRevelacao(espaco=EspacoCor.SRGB),
                          OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1), tempo_limite=600)
    t = _tags(r.caminho_png, "ColorSpace", "ProfileDescription", "Model")
    assert t["ExifIFD:ColorSpace"] == 1 and t["ICC_Profile:ProfileDescription"] == "sRGB"
    assert _validar_exiftool(r.caminho_png) == ["OK"]


def test_sem_metadados(trabalho, tmp_path):
    r = trabalho.executar(converter_arquivo, str(arquivo_do_corpus(SRAW)), None,
                          OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1, metadados=False), tempo_limite=600)
    assert r.tamanho_exif is None and r.verificacao.chunks == ("IHDR", "iCCP", "tEXt", "IDAT", "IEND")
    assert "IFD0:Make" not in _tags(r.caminho_png, "Make")


def test_foto_em_retrato(trabalho, tmp_path):
    copia = tmp_path / "retrato.CR2"
    executar_exiftool(["-n", "-IFD0:Orientation=6", "-o", str(copia), str(arquivo_do_corpus(PEQUENO))])
    r = trabalho.executar(converter_arquivo, str(copia), None, RAPIDA, tempo_limite=600)
    assert (r.info.largura, r.info.altura) == (2304, 3456)
    t = _tags(r.caminho_png, "ImageWidth", "ImageHeight", "Orientation", "ExifImageWidth", "ExifImageHeight")
    assert (t["PNG:ImageWidth"], t["PNG:ImageHeight"]) == (2304, 3456)
    assert t["IFD0:Orientation"] == 1  # os pixels já estão girados
    assert (t["ExifIFD:ExifImageWidth"], t["ExifIFD:ExifImageHeight"]) == (2304, 3456)


# ------------------------------------------------- falhas (no processo do teste, com substituições)

def test_sem_espaco_em_disco_nada_e_gravado(monkeypatch, tmp_path):
    monkeypatch.setattr(gravacao.shutil, "disk_usage", lambda _: type("U", (), {"free": 10 * 2**20})())
    with pytest.raises(EspacoInsuficiente):
        converter_arquivo(str(arquivo_do_corpus(SRAW)), None, OpcoesGravacao(pasta_destino=str(tmp_path)))
    assert list(tmp_path.iterdir()) == []


def test_falha_na_verificacao_nada_e_publicado(monkeypatch, tmp_path):
    def reprovar(*_args, **_kw):
        raise FalhaVerificacao(detalhe="simulada")

    monkeypatch.setattr(tasks, "verificar_png", reprovar)
    with pytest.raises(FalhaVerificacao):
        converter_arquivo(str(arquivo_do_corpus(SRAW)), None, OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1))
    assert list(tmp_path.iterdir()) == []


def test_divergencia_de_metadados_nada_e_publicado(monkeypatch, tmp_path):
    """Contraprova: a conferência dos metadados roda ANTES da publicação."""
    from aeroraw.core import validator

    lidos = []

    def leitor_adulterado(caminho, conferir_dados_pessoais=False):
        lidos.append(str(caminho))
        return {"PNG:ImageWidth": 1}

    monkeypatch.setattr(validator, "ler_metadados_png", leitor_adulterado)
    with pytest.raises(FalhaVerificacao) as erro:
        converter_arquivo(str(arquivo_do_corpus(SRAW)), None, OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1))
    assert "metadados lidos de volta divergem" in erro.value.detalhe
    assert lidos and lidos[0].endswith(".partial")  # leu o arquivo ainda sem o nome final
    assert list(tmp_path.iterdir()) == []


def test_pular_nao_revela(monkeypatch, tmp_path):
    (tmp_path / "EOS_5D_Mark_III__5G4A9396.png").write_bytes(b"existente")

    def nao_deveria_revelar(*_a, **_k):
        raise AssertionError("revelou um arquivo que seria pulado")

    monkeypatch.setattr(tasks, "revelar", nao_deveria_revelar)
    with pytest.raises(DestinoExistente):
        converter_arquivo(str(arquivo_do_corpus(SRAW)), None,
                          OpcoesGravacao(pasta_destino=str(tmp_path), duplicados=PoliticaDuplicados.PULAR))
    assert (tmp_path / "EOS_5D_Mark_III__5G4A9396.png").read_bytes() == b"existente"


def test_pixels_do_png_sao_os_da_revelacao_ponto_a_ponto(tmp_path):
    """Além do hash: comparação elemento a elemento com o array revelado (np.array_equal)."""
    from aeroraw.core.pipeline import revelar

    cr2 = str(arquivo_do_corpus(SRAW))
    r = converter_arquivo(cr2, None, OpcoesGravacao(pasta_destino=str(tmp_path), compressao=1))
    assert np.array_equal(decodificar_libpng(r.caminho_png), revelar(cr2).imagem)
