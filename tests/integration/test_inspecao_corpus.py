"""Testes sobre CR2 reais (CC0). Arquivos danificados são cópias geradas em pasta temporária."""
import random
import shutil

import pytest
from conftest import arquivo_do_corpus

from aeroraw.core.errors import (
    ArquivoCorrompido,
    ErroAeroRAW,
    FalhaMetadados,
    FormatoInvalido,
    FormatoNaoSuportado,
)
from aeroraw.core.hashing import sha256_arquivo
from aeroraw.core.metadata import executar_exiftool, ler_metadados
from aeroraw.core.raw_decoder import TipoRaw, abrir_raw, ler_dimensoes, ler_info_sensor
from aeroraw.jobs.tasks import inspecionar_arquivo
from aeroraw.jobs.worker import ProcessoTrabalho

pytestmark = pytest.mark.corpus

# nome, modelo, tipo, área visível, SHA-256 publicado pelo raw.pixls.us
CASOS = [
    ("EOS_350D__IMG_1707.CR2", "Canon EOS 350D DIGITAL", TipoRaw.BAYER, (3474, 2314),
     "8cbb84e04d93b005fe082da9c954122a612b5281af00aa088d767850f343fd38"),
    ("EOS_5D_Mark_III__5G4A9394.CR2", "Canon EOS 5D Mark III", TipoRaw.BAYER, (5796, 3870),
     "ec069b178b9383d80c72f8cdc1b79bd54ca451e7c20793b109d8ad73bef6bdf6"),
    ("EOS_5D_Mark_III__5G4A9395.CR2", "Canon EOS 5D Mark III", TipoRaw.REDUZIDO, (3960, 2640),
     "bca87871cd91523e0ff4450a51a1a677de9241c3110b213b99198b9ed3751f66"),
    ("EOS_5D_Mark_III__5G4A9396.CR2", "Canon EOS 5D Mark III", TipoRaw.REDUZIDO, (2880, 1920),
     "a79065e78a6c5bdbc8726e786ade02d54a7d496cc3cb4504d804c924a3d999da"),
    ("EOS_5DS_R___DSR2002.CR2", "Canon EOS 5DS R", TipoRaw.BAYER, (8736, 5856),
     "01b94b0586419d64894ccdf2e7b9f1defeedc7b51dfcd306c622fe784181a9b8"),
    ("EOS_5D_Mark_IV__B13A0729.CR2", "Canon EOS 5D Mark IV", TipoRaw.BAYER, (6744, 4502),
     "85bfec149261ffbae90797e45caae5e204e1e61ac62b92783925b5ee0f267d76"),
    ("EOS_80D__IMG_0096.CR2", "Canon EOS 80D", TipoRaw.REDUZIDO, (3000, 2000),
     "f9c5404b57248c21e9b269721aa0d721c3b1281c94ebdee3c50bf32db42613a8"),
]
PEQUENO = "EOS_350D__IMG_1707.CR2"


@pytest.fixture(scope="module")
def trabalho():
    with ProcessoTrabalho() as t:
        yield t


@pytest.mark.parametrize("nome,modelo,tipo,dims,sha", CASOS, ids=[c[0] for c in CASOS])
def test_inspecao_dos_arquivos_reais(trabalho, nome, modelo, tipo, dims, sha):
    caminho = arquivo_do_corpus(nome)
    r = trabalho.executar(inspecionar_arquivo, str(caminho), tempo_limite=120)
    assert r.sha256 == sha
    assert sha256_arquivo(caminho) == sha, "o original foi alterado"
    assert r.avisos == ()
    assert r.metadados.modelo == modelo
    s, d = r.sensor, r.dimensoes
    assert s.tipo is tipo
    assert (d.largura_visivel, d.altura_visivel) == dims
    assert (d.largura_saida, d.altura_saida) == dims  # acervo é todo em paisagem
    assert (s.padrao_cfa is None) == (tipo is TipoRaw.REDUZIDO)
    assert len(s.balanco_camera) == 4 and s.balanco_camera[1] > 0
    assert s.nivel_branco > max(s.niveis_preto)
    esquerda, topo, largura, altura = d.recorte_camera
    assert esquerda + largura <= d.largura_sensor and topo + altura <= d.altura_sensor
    # o cabeçalho sozinho (sem descompactar) informa exatamente as mesmas dimensões
    assert ler_dimensoes(caminho) == d


def test_leitura_rapida_nao_descompacta_o_sensor(monkeypatch):
    """Garante que ninguém reintroduza um acesso que descompacte o sensor às escondidas."""
    import rawpy

    from aeroraw.core import raw_decoder

    abertos = []
    imread = rawpy.imread

    class SemFechar:
        """Repassa tudo ao objeto real, mas adia o close() para inspecionarmos o estado."""

        def __init__(self, raw):
            self.raw = raw

        def __getattr__(self, nome):
            return getattr(self.raw, nome)

        def close(self):
            pass

    def espiar(arquivo):
        abertos.append(imread(arquivo))
        return SemFechar(abertos[-1])

    monkeypatch.setattr(raw_decoder.rawpy, "imread", espiar)
    ler_dimensoes(arquivo_do_corpus(PEQUENO))
    try:
        abertos[0].unpack()  # só funciona se o sensor ainda NÃO tiver sido descompactado
    finally:
        abertos[0].close()


def test_inspecao_rapida():
    r = inspecionar_arquivo(str(arquivo_do_corpus(PEQUENO)), verificar_dados=False)
    assert r.sensor is None
    assert (r.dimensoes.largura_saida, r.dimensoes.altura_saida) == (3474, 2314)
    assert r.metadados.modelo == "Canon EOS 350D DIGITAL"


def test_abrir_raw_entrega_dados_16_bits():
    with abrir_raw(arquivo_do_corpus(PEQUENO)) as raw:
        assert str(raw.raw_image_visible.dtype) == "uint16"


@pytest.mark.parametrize("orientacao,flip,saida", [
    (1, 0, (3474, 2314)), (3, 3, (3474, 2314)), (6, 6, (2314, 3474)), (8, 5, (2314, 3474)),
])
def test_orientacao_em_copia_modificada(tmp_path, orientacao, flip, saida):
    """O acervo não tem foto em retrato: alteramos a tag numa CÓPIA."""
    original = arquivo_do_corpus(PEQUENO)
    copia = tmp_path / "retrato.CR2"
    shutil.copy(original, copia)
    executar_exiftool(["-overwrite_original", "-n", f"-IFD0:Orientation={orientacao}", str(copia)])
    d = ler_info_sensor(copia).dimensoes
    assert d.rotacao_libraw == flip
    assert (d.largura_saida, d.altura_saida) == saida
    assert ler_dimensoes(copia) == d
    assert ler_metadados(copia).orientacao_exif == orientacao
    with abrir_raw(copia) as raw:  # a revelação real confirma as dimensões previstas
        img = raw.postprocess(half_size=True, output_bps=16)
    assert (img.shape[1], img.shape[0]) == (saida[0] // 2, saida[1] // 2)


def test_caminho_com_acentos_e_outros_alfabetos(tmp_path, trabalho):
    pasta = tmp_path / "Fotos São João — 写真 & (férias) [1]"
    pasta.mkdir()
    copia = pasta / "ação 夏 #1.CR2"
    shutil.copy(arquivo_do_corpus(PEQUENO), copia)
    r = trabalho.executar(inspecionar_arquivo, str(copia), tempo_limite=120)
    assert r.metadados.modelo == "Canon EOS 350D DIGITAL" and r.avisos == ()


def test_arquivo_somente_leitura(tmp_path):
    import stat

    copia = tmp_path / "ro.CR2"
    shutil.copy(arquivo_do_corpus(PEQUENO), copia)
    copia.chmod(stat.S_IREAD)
    try:
        assert inspecionar_arquivo(str(copia)).sensor is not None
    finally:
        copia.chmod(stat.S_IWRITE)


def test_falha_de_metadados_vira_aviso(monkeypatch):
    import aeroraw.jobs.tasks as tarefas

    def falhar(*_):
        raise FalhaMetadados(detalhe="simulada")

    monkeypatch.setattr(tarefas, "ler_metadados", falhar)
    r = tarefas.inspecionar_arquivo(str(arquivo_do_corpus(PEQUENO)))
    assert r.metadados is None and "simulada" in r.avisos[0]


INICIO_RAW = 3656146  # início do bloco RAW do arquivo 350D (spike s11)


def _alterar(dados: bytes, posicao: int, novo: bytes) -> bytes:
    return dados[:posicao] + novo + dados[posicao + len(novo):]


DANOS = {
    "sem_os_2_ultimos_bytes": (lambda d: d[:-2], ArquivoCorrompido),  # a LibRaw sozinha aceita
    "truncado_99": (lambda d: d[: len(d) * 99 // 100], ArquivoCorrompido),
    "truncado_50": (lambda d: d[: len(d) // 2], ArquivoCorrompido),
    "truncado_10": (lambda d: d[: len(d) // 10], ArquivoCorrompido),
    "so_cabecalho": (lambda d: d[:16], ArquivoCorrompido),
    "vazio": (lambda d: b"", FormatoInvalido),
    "jpeg_renomeado": (lambda d: d[9728:3352208], FormatoInvalido),
    "final_zerado": (lambda d: d[:-200_000] + bytes(200_000), ArquivoCorrompido),
    "zeros_no_meio": (lambda d: _alterar(d, 7_000_000, bytes(65536)), ArquivoCorrompido),
    "lixo_no_meio": (lambda d: _alterar(d, 7_000_000, random.Random(5).randbytes(65536)), ArquivoCorrompido),
    "huffman_destruido": (lambda d: _alterar(d, INICIO_RAW + 4, random.Random(6).randbytes(200)),
                          (FormatoNaoSuportado, ArquivoCorrompido)),
}


@pytest.mark.parametrize("nome", DANOS)
def test_arquivos_danificados_geram_erro_tipado(tmp_path, trabalho, nome):
    estragar, esperado = DANOS[nome]
    p = tmp_path / f"{nome}.CR2"
    p.write_bytes(estragar(arquivo_do_corpus(PEQUENO).read_bytes()))
    with pytest.raises(esperado) as info:
        trabalho.executar(inspecionar_arquivo, str(p), tempo_limite=120)
    assert info.value.mensagem


def test_fuzzing_nunca_derruba_o_processo_principal(tmp_path, trabalho):
    """Corrompe cabeçalho/IFDs ao acaso: só podem sair resultados ou erros tipados."""
    original = arquivo_do_corpus(PEQUENO).read_bytes()
    sorteio = random.Random(2026)
    p = tmp_path / "fuzz.CR2"
    erros: dict[str, int] = {}
    for _ in range(40):
        dados = bytearray(original)
        for _ in range(sorteio.randint(1, 20)):
            dados[sorteio.randrange(0, 10_000)] = sorteio.randrange(256)
        p.write_bytes(dados)
        try:
            trabalho.executar(inspecionar_arquivo, str(p), tempo_limite=60)
        except ErroAeroRAW as e:
            erros[e.codigo] = erros.get(e.codigo, 0) + 1
    print("erros no fuzzing:", erros)
    assert "falha_inesperada" not in erros, erros
    # o processo de trabalho continua utilizável depois de tudo
    assert trabalho.executar(inspecionar_arquivo, str(arquivo_do_corpus(PEQUENO))).sensor.tipo is TipoRaw.BAYER
