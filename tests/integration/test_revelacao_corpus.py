"""Revelação (Etapa 3) sobre CR2 reais (CC0).

Comprovações principais:
- nível de branco por arquivo (regressão de D-16) e seus efeitos visíveis: altas luzes
  neutras (2000D, 7D), nenhum dado real cortado (60D, 80D sRAW), nenhum clareamento
  automático (6D Mark II);
- recorte = tamanho declarado pela câmera, nos 11 arquivos;
- a saída é exatamente a saída LINEAR da LibRaw recortada, codificada com a LUT do perfil e
  girada — nenhum outro ajuste;
- orientação igual à da própria LibRaw nos 8 códigos;
- determinismo, opções do modo Personalizado, matrizes coerentes com os perfis ICC,
  estimativa de memória conservadora e original intacto.
"""
import numpy as np
import pytest
import rawpy
from conftest import arquivo_do_corpus

from aeroraw.config.modes import AltasLuzes, Area, Balanco, OpcoesRevelacao
from aeroraw.core import pipeline
from aeroraw.core.color import EspacoCor, lut_codificacao
from aeroraw.core.errors import MemoriaInsuficiente
from aeroraw.core.geometry import OrigemRecorte, orientar, recorte_oficial
from aeroraw.core.hashing import sha256_arquivo, sha256_pixels
from aeroraw.core.metadata import executar_exiftool, ler_metadados
from aeroraw.core.pipeline import _PARAMETROS_FIXOS, niveis_do_raw, revelar, tipo_do_raw
from aeroraw.core.raw_decoder import TipoRaw, abrir_raw, ler_dimensoes
from aeroraw.core.white_level import OrigemBranco
from aeroraw.jobs.tasks import revelar_resumo
from aeroraw.jobs.worker import ProcessoTrabalho

pytestmark = pytest.mark.corpus

PEQUENO = "EOS_350D__IMG_1707.CR2"
SHA_PEQUENO = "8cbb84e04d93b005fe082da9c954122a612b5281af00aa088d767850f343fd38"
SRAW = "EOS_5D_Mark_III__5G4A9396.CR2"

CORTE, TABELA, ACIMA = OrigemBranco.CORTE_DETECTADO, OrigemBranco.TABELA, OrigemBranco.DADOS_ACIMA_TABELA
# Valores medidos na Etapa 3 (tools/revelar.py). Mudança aqui = mudança de brilho na saída.
BRANCOS = [
    ("EOS_350D__IMG_1707.CR2", 4069, CORTE),
    ("EOS_5D_Mark_III__5G4A9394.CR2", 15461, CORTE),
    ("EOS_5D_Mark_III__5G4A9395.CR2", 17545, CORTE),        # mRAW: verde acima da tabela 16383
    ("EOS_5D_Mark_III__5G4A9396.CR2", 17548, CORTE),        # sRAW
    ("EOS_5DS_R___DSR2002.CR2", 14731, CORTE),              # tabela 15510
    ("EOS_5D_Mark_IV__B13A0729.CR2", 16381, CORTE),
    ("EOS_80D__IMG_0096.CR2", 19262, ACIMA),                # sRAW sem acúmulo; tabela 16383
    ("EOS_2000D.CR2", 15300, CORTE),                        # tabela 16383
    ("EOS_7D_ISO1250.CR2", 12646, CORTE),                   # tabela 13584
    ("EOS_60D.CR2", 13583, CORTE),                          # tabela 12279 (abaixo do corte)
    ("EOS_6D_Mark_II.CR2", 14558, TABELA),                  # sem áreas estouradas
]


def _meia_resolucao(raw, **extra):
    """Revelação rápida (blocos 2x2, sem demosaicing) com os parâmetros fixos do pipeline."""
    p = dict(_PARAMETROS_FIXOS, half_size=True, use_camera_wb=True, output_color=rawpy.ColorSpace.ProPhoto)
    p.update(extra)
    return raw.postprocess(**p)


def _copia_com_orientacao(origem, destino, orientacao):
    executar_exiftool(["-n", f"-IFD0:Orientation={orientacao}", "-o", str(destino), str(origem)])
    return destino


# ------------------------------------------------------------------ nível de branco (D-16)

@pytest.mark.parametrize("nome,valor,origem", BRANCOS, ids=[b[0] for b in BRANCOS])
def test_nivel_branco_por_arquivo(nome, valor, origem):
    with abrir_raw(arquivo_do_corpus(nome)) as raw:
        _, branco = niveis_do_raw(raw, tipo_do_raw(raw))
    assert (branco.valor, branco.origem) == (valor, origem)


@pytest.mark.parametrize("nome", ["EOS_2000D.CR2", "EOS_7D_ISO1250.CR2"])
def test_altas_luzes_estouradas_ficam_neutras(nome):
    """Branco de tabela acima do corte real deixa o estourado magenta; o detectado, neutro."""
    with abrir_raw(arquivo_do_corpus(nome)) as raw:
        pretos, branco = niveis_do_raw(raw, TipoRaw.BAYER)
        bruto = raw.raw_image_visible
        h2, w2 = bruto.shape[0] // 2, bruto.shape[1] // 2
        # blocos 2x2 com os 4 fotossítios no corte = saturados no próprio sensor
        saturado = bruto[: 2 * h2, : 2 * w2].reshape(h2, 2, w2, 2).min(axis=(1, 3)) >= branco.valor
        nosso = _meia_resolucao(raw, user_sat=branco.para_libraw(min(pretos)))[:h2, :w2]
        tabela = _meia_resolucao(raw, user_sat=None)[:h2, :w2]

    def razao_min_max(imagem):
        px = imagem[saturado].astype(np.float64)
        return px.min(axis=1) / px.max(axis=1)

    assert saturado.sum() >= 50
    assert razao_min_max(nosso).min() >= 0.999         # medido: 1,0000 nos dois arquivos
    assert np.median(razao_min_max(tabela)) <= 0.95    # medido: 0,898 (2000D) e 0,885 (7D)


def test_branco_acima_da_tabela_nao_corta_dados_reais_60d():
    with abrir_raw(arquivo_do_corpus("EOS_60D.CR2")) as raw:
        pretos, branco = niveis_do_raw(raw, TipoRaw.BAYER)
        nosso = _meia_resolucao(raw, user_sat=branco.para_libraw(min(pretos)))
        tabela = _meia_resolucao(raw, user_sat=None)

    def fracao_no_maximo(imagem):
        return (imagem == 65535).any(axis=2).mean()

    assert branco.valor > branco.tabela
    assert fracao_no_maximo(tabela) >= 2 * fracao_no_maximo(nosso)  # medido: 0,0709% contra 0,0197%


def test_sraw_sem_corte_nao_perde_dados_acima_da_tabela_80d():
    with abrir_raw(arquivo_do_corpus("EOS_80D__IMG_0096.CR2")) as raw:
        pretos, branco = niveis_do_raw(raw, TipoRaw.REDUZIDO)
        nosso = _meia_resolucao(raw, user_sat=branco.para_libraw(min(pretos)))
        tabela = _meia_resolucao(raw, user_sat=None)

    def fracao_no_maximo(imagem):
        return (imagem == 65535).any(axis=2).mean()

    assert fracao_no_maximo(tabela) >= 5 * fracao_no_maximo(nosso)  # medido: 3,18% contra 0,235%


def test_sem_clareamento_automatico_6d_mark_ii():
    """Sem áreas estouradas: o branco é o de tabela. O ajuste padrão da LibRaw
    (adjust_maximum_thr=0,75, desativado no AeroRAW) clarearia esta foto."""
    with abrir_raw(arquivo_do_corpus("EOS_6D_Mark_II.CR2")) as raw:
        pretos, branco = niveis_do_raw(raw, TipoRaw.BAYER)
        maximo = int(raw.raw_image_visible.max())
        nosso = _meia_resolucao(raw, user_sat=branco.para_libraw(min(pretos)))
        parametros_padrao = dict(_PARAMETROS_FIXOS, half_size=True, use_camera_wb=True,
                                 output_color=rawpy.ColorSpace.ProPhoto)
        del parametros_padrao["adjust_maximum_thr"]
        padrao_libraw = raw.postprocess(**parametros_padrao)
    assert (branco.valor, branco.origem) == (14558, TABELA)
    assert maximo < 0.9 * branco.tabela
    assert padrao_libraw.mean() / nosso.mean() >= 1.15  # medido: +19,9%


# ------------------------------------------------------------------ recorte e orientação

@pytest.mark.parametrize("nome", [b[0] for b in BRANCOS])
def test_recorte_tem_o_tamanho_declarado_pela_camera(nome):
    caminho = arquivo_do_corpus(nome)
    m = ler_metadados(caminho)
    recorte, avisos = recorte_oficial(ler_dimensoes(caminho), m.bordas_sensor)
    assert recorte.origem is OrigemRecorte.BORDAS_CANON and avisos == []
    assert (recorte.largura, recorte.altura) == (m.largura_exif, m.altura_exif)


def test_orientacao_igual_a_da_libraw_nos_8_codigos(tmp_path):
    original = arquivo_do_corpus(PEQUENO)
    codigos = set()
    for orientacao in range(1, 9):
        copia = _copia_com_orientacao(original, tmp_path / f"o{orientacao}.CR2", orientacao)
        with abrir_raw(copia) as raw:
            flip = int(raw.sizes.flip)
            girada_pela_libraw = raw.postprocess(half_size=True, output_bps=16, no_auto_bright=True, user_flip=None)
            sem_giro = raw.postprocess(half_size=True, output_bps=16, no_auto_bright=True, user_flip=0)
        assert np.array_equal(orientar(sem_giro, flip), girada_pela_libraw), f"Orientation={orientacao} flip={flip}"
        codigos.add(flip)
    assert codigos == set(range(8))


# ------------------------------------------------------------------ pipeline completo (350D)

@pytest.fixture(scope="module")
def base():
    return revelar(arquivo_do_corpus(PEQUENO))


def test_revelacao_padrao(base):
    i = base.info
    assert base.imagem.dtype == np.uint16 and base.imagem.shape == (2304, 3456, 3)
    assert (i.tipo, i.algoritmo, i.espaco, i.balanco, i.altas_luzes) == (
        TipoRaw.BAYER, "AHD", EspacoCor.PROPHOTO, Balanco.CAMERA, AltasLuzes.RECORTAR)
    r = i.recorte
    assert (r.x, r.y, r.largura, r.altura, r.origem) == (10, 5, 3456, 2304, OrigemRecorte.BORDAS_CANON)
    assert (i.largura, i.altura, i.rotacao_libraw) == (3456, 2304, 0)
    assert i.nivel_branco.valor == 4069 and i.niveis_preto == (256, 256, 256, 256)
    assert min(i.estatisticas.niveis_distintos_por_canal) > 1024  # muito além de 8 bits
    assert i.avisos == ()


def test_saida_e_a_libraw_linear_codificada_pelo_perfil(base):
    """Pixel a pixel: LibRaw linear (mesmos parâmetros) -> recorte -> LUT do perfil. Nada mais."""
    i = base.info
    with abrir_raw(arquivo_do_corpus(PEQUENO)) as raw:
        linear = raw.postprocess(**dict(
            _PARAMETROS_FIXOS, demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
            output_color=rawpy.ColorSpace.ProPhoto, user_sat=i.nivel_branco.para_libraw(min(i.niveis_preto)),
            highlight_mode=rawpy.HighlightMode.Clip, use_camera_wb=True, use_auto_wb=False))
    esperado = lut_codificacao(EspacoCor.PROPHOTO)[i.recorte.aplicar(linear)]
    assert np.array_equal(base.imagem, esperado)


def test_rotacao_aplicada_depois_do_recorte(base, tmp_path):
    copia = _copia_com_orientacao(arquivo_do_corpus(PEQUENO), tmp_path / "retrato.CR2", 6)
    girada = revelar(copia)
    assert (girada.info.rotacao_libraw, girada.info.largura, girada.info.altura) == (6, 2304, 3456)
    assert girada.info.recorte == base.info.recorte
    assert np.array_equal(girada.imagem, orientar(base.imagem, 6))


def test_preservar_sinal_escurece_e_nao_satura(base):
    p = revelar(arquivo_do_corpus(PEQUENO), OpcoesRevelacao(altas_luzes=AltasLuzes.PRESERVAR_SINAL))
    assert p.imagem.mean() < 0.8 * base.imagem.mean()  # medido: 0,663 (codificado) ≈ −1 EV linear
    assert p.info.estatisticas.fracao_canal_no_maximo < base.info.estatisticas.fracao_canal_no_maximo / 5


def test_srgb_corta_mais_cores_que_prophoto(base):
    s = revelar(arquivo_do_corpus(PEQUENO), OpcoesRevelacao(espaco=EspacoCor.SRGB))
    assert s.info.espaco is EspacoCor.SRGB
    assert s.info.estatisticas.fracao_canal_no_maximo > base.info.estatisticas.fracao_canal_no_maximo


@pytest.mark.parametrize("balanco", [Balanco.LUZ_DO_DIA, Balanco.AUTOMATICO])
def test_balancos_de_branco(base, balanco):
    r = revelar(arquivo_do_corpus(PEQUENO), OpcoesRevelacao(balanco=balanco))
    assert r.info.balanco is balanco
    if balanco is Balanco.AUTOMATICO:
        assert r.info.multiplicadores_balanco is None  # calculado pela LibRaw a partir da imagem
    else:
        assert r.info.multiplicadores_balanco != base.info.multiplicadores_balanco
    assert sha256_pixels(r.imagem) != sha256_pixels(base.imagem)


def test_algoritmo_escolhido_e_aplicado(base):
    r = revelar(arquivo_do_corpus(PEQUENO), OpcoesRevelacao(algoritmo="LINEAR"))
    assert r.info.algoritmo == "LINEAR"
    assert sha256_pixels(r.imagem) != sha256_pixels(base.imagem)


def test_area_visivel_completa():
    r = revelar(arquivo_do_corpus(PEQUENO), OpcoesRevelacao(area=Area.SENSOR_COMPLETO))
    assert (r.info.largura, r.info.altura) == (3474, 2314)
    assert r.info.recorte.origem is OrigemRecorte.AREA_VISIVEL


def test_memoria_insuficiente_interrompe_a_revelacao(monkeypatch):
    caminho = arquivo_do_corpus(PEQUENO)
    monkeypatch.setattr(pipeline.psutil, "virtual_memory", lambda: type("M", (), {"available": 1 << 20})())
    # A conta desconta o que o processo já ocupa; o do pytest cresce com os testes anteriores.
    ocupado = type("I", (), {"rss": 0})()
    monkeypatch.setattr(pipeline.psutil, "Process", lambda: type("P", (), {"memory_info": lambda _s: ocupado})())
    with pytest.raises(MemoriaInsuficiente) as e:
        revelar(caminho)
    assert "Memória livre insuficiente" in e.value.mensagem
    assert sha256_arquivo(caminho) == SHA_PEQUENO


def test_matrizes_da_libraw_coerentes_com_os_perfis_icc():
    """sRGB -> Adobe/ProPhoto ajustado nos pixels da LibRaw == matriz derivada dos colorantes ICC (s29)."""
    import struct

    from aeroraw.core.color import perfil_icc

    def matriz_icc(espaco):
        icc = perfil_icc(espaco)
        n = struct.unpack(">I", icc[128:132])[0]
        tags = {}
        for k in range(n):
            sig, pos, tam = struct.unpack(">4sII", icc[132 + 12 * k : 144 + 12 * k])
            tags[sig] = icc[pos : pos + tam]
        coluna = lambda t: [struct.unpack(">i", tags[t][8 + 4 * j : 12 + 4 * j])[0] / 65536 for j in range(3)]  # noqa: E731
        return np.array([coluna(b"rXYZ"), coluna(b"gXYZ"), coluna(b"bXYZ")]).T

    saidas = {}
    with abrir_raw(arquivo_do_corpus(PEQUENO)) as raw:
        for espaco in EspacoCor:
            saidas[espaco] = _meia_resolucao(raw, output_color=espaco.libraw).reshape(-1, 3).astype(np.float64)
    s = saidas[EspacoCor.SRGB]
    for espaco in (EspacoCor.ADOBE_RGB, EspacoCor.PROPHOTO):
        x = saidas[espaco]
        validos = (s.min(1) > 300) & (s.max(1) < 60000) & (x.min(1) > 300) & (x.max(1) < 60000)
        assert validos.sum() > 100_000
        medida, *_ = np.linalg.lstsq(s[validos], x[validos], rcond=None)
        esperada = np.linalg.inv(matriz_icc(espaco)) @ matriz_icc(EspacoCor.SRGB)
        assert np.abs(medida.T - esperada).max() < 1e-3
        discrepancia = np.abs(s[validos] @ medida - s[validos] @ esperada.T).max(1) / 65535
        assert np.percentile(discrepancia, 99) < 5e-4  # < 0,05% do fundo de escala


# ------------------------------------------------------------------ processo de trabalho

@pytest.fixture(scope="module")
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


def test_revelacao_no_processo_de_trabalho_e_deterministica(trabalho, base):
    caminho = str(arquivo_do_corpus(PEQUENO))
    a = trabalho.executar(revelar_resumo, caminho, tempo_limite=300)
    b = trabalho.executar(revelar_resumo, caminho, tempo_limite=300)
    assert a.sha256_pixels == b.sha256_pixels == sha256_pixels(base.imagem)  # mesmo resultado no teste
    assert a.sha256_original == SHA_PEQUENO == sha256_arquivo(caminho)
    assert a.info.nivel_branco == base.info.nivel_branco


def test_sraw_nao_usa_demosaicing(trabalho):
    caminho = str(arquivo_do_corpus(SRAW))
    ahd = trabalho.executar(revelar_resumo, caminho, OpcoesRevelacao(algoritmo="AHD"), tempo_limite=300)
    linear = trabalho.executar(revelar_resumo, caminho, OpcoesRevelacao(algoritmo="LINEAR"), tempo_limite=300)
    assert ahd.info.tipo is TipoRaw.REDUZIDO and ahd.info.algoritmo is None
    assert ahd.sha256_pixels == linear.sha256_pixels


@pytest.mark.parametrize("nome", [
    "EOS_5D_Mark_III__5G4A9395.CR2",
    pytest.param("EOS_5DS_R___DSR2002.CR2", marks=pytest.mark.lento),
])
def test_estimativa_de_memoria_e_conservadora(nome):
    with ProcessoTrabalho() as novo:  # processo novo: o pico medido é só desta revelação
        r = novo.executar(revelar_resumo, str(arquivo_do_corpus(nome)), tempo_limite=600)
    assert r.memoria_pico is not None
    assert r.memoria_pico <= r.info.memoria_estimada
