"""A interface sobre CR2 reais: o caminho do usuário, do arrastar até a comparação e o fechamento."""
import json
import shutil
import time
from pathlib import Path

import psutil
import pytest
from conftest import arquivo_do_corpus, esperar

from aeroraw.config import settings
from aeroraw.config.modes import Modo, OpcoesRevelacao
from aeroraw.core.color import perfil_icc
from aeroraw.core.hashing import sha256_arquivo, sha256_pixels
from aeroraw.core.png_writer import chunk_iccp, codificar_png16
from aeroraw.core.validator import decodificar_libpng
from aeroraw.jobs.previa import comparar_revelacao_png, item_da_lista, previa_camera
from aeroraw.ui.dialogos import DialogoComparacao, DialogoRelatorio
from aeroraw.ui.janela import JanelaPrincipal

pytestmark = pytest.mark.corpus

PEQUENO = "EOS_350D__IMG_1707.CR2"
SRAW = "EOS_5D_Mark_III__5G4A9396.CR2"
GRANDE = "EOS_6D_Mark_II.CR2"
REFS = json.loads((Path(__file__).parents[1] / "regressao" / "referencias.json").read_text(encoding="utf-8"))["arquivos"]


def _janela(destino: Path) -> JanelaPrincipal:
    j = JanelaPrincipal(settings.Configuracoes())
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    j.opcoes.definir_pasta(str(destino))
    return j


def _adicionar(j: JanelaPrincipal, *nomes: str) -> None:
    j.adicionar([str(arquivo_do_corpus(n)) for n in nomes])
    esperar(lambda: not j.leve.ocupado)


def _converter(j: JanelaPrincipal) -> float:
    """Converte a foto selecionada e devolve a maior pausa do laço de eventos, em segundos."""
    j.converter()
    assert j.lote is not None and not j.botao_converter.isEnabled() and not j.painel_progresso.isHidden()
    maior, ultimo = 0.0, time.monotonic()

    def terminou():
        nonlocal maior, ultimo
        agora = time.monotonic()
        maior, ultimo = max(maior, agora - ultimo), agora
        return not j.ocupado

    esperar(terminou, limite=600)
    return maior


@pytest.fixture(scope="module")
def convertida(app, tmp_path_factory):
    destino = tmp_path_factory.mktemp("saída da interface")
    j = _janela(destino)
    _adicionar(j, PEQUENO)
    antes = sha256_arquivo(arquivo_do_corpus(PEQUENO))
    pausa = _converter(j)
    yield j, destino, pausa, antes
    j.encerrar()


def test_previa_e_dados_da_lista():
    cr2 = str(arquivo_do_corpus(PEQUENO))
    item = item_da_lista(cr2)
    assert item.inspecao.metadados.modelo == "Canon EOS 350D DIGITAL" and item.inspecao.sensor is None
    assert (item.miniatura.bits, max(item.miniatura.largura, item.miniatura.altura) <= 144) == (8, True)
    grande = previa_camera(cr2)
    assert max(grande.largura, grande.altura) <= 1280 and len(grande.dados) == grande.largura * grande.altura * 3


def test_previa_respeita_a_orientacao(tmp_path):
    from aeroraw.core.metadata import executar_exiftool

    copia = tmp_path / "retrato.CR2"
    executar_exiftool(["-n", "-IFD0:Orientation=6", "-o", str(copia), str(arquivo_do_corpus(PEQUENO))])
    deitada, em_pe = previa_camera(str(arquivo_do_corpus(PEQUENO))), previa_camera(str(copia))
    assert deitada.largura > deitada.altura
    assert (em_pe.largura, em_pe.altura) == (deitada.altura, deitada.largura)


def test_conversao_pela_interface_gera_os_pixels_de_referencia(convertida):
    j, destino, pausa, antes = convertida
    png = destino / "EOS_350D__IMG_1707.png"
    assert [p.name for p in destino.iterdir()] == [png.name]
    # o caminho da interface usa o mesmo pipeline: SHA-256 igual ao da regressão
    assert sha256_pixels(decodificar_libpng(png)) == REFS[PEQUENO]["sha256_pixels"]
    assert sha256_arquivo(arquivo_do_corpus(PEQUENO)) == antes
    assert pausa < 1.0, f"a interface parou por {pausa:.2f} s"
    c = {k: v.text() for k, v in j.campos.items()}
    assert c["Câmera"] == "Canon EOS 350D DIGITAL" and c["Dimensões originais"] == "3456 × 2304"
    assert c["Dimensões exportadas"] == "3456 × 2304" and c["Profundidade de cor"] == "16 bits por canal (RGB)"
    assert c["Espaço de cor"] == "ProPhoto RGB (ROMM)" and c["Metadados"] == "preservados e conferidos"
    assert c["Situação"] == "Convertida e verificada: EOS_350D__IMG_1707.png"
    assert not j.painel_previa.png.isHidden() and j.mensagem.property("situacao") == "ok"
    assert j.botao_comparar.isEnabled() and j.botao_relatorio.isEnabled() and j.botao_converter.isEnabled()
    assert j.painel_progresso.isHidden() and j.lote is None  # o processo de conversão já terminou


def test_relatorio_pela_interface(convertida):
    j = convertida[0]
    saida = j._selecionada()[1].saida
    assert Path(saida.caminho_relatorio).is_file()
    j.mostrar_relatorio()
    dialogo = j.dialogo
    assert isinstance(dialogo, DialogoRelatorio)
    assert len(dialogo.resumo) == 7 and all(ok is True for *_, ok in dialogo.resumo)
    assert "Conversão APROVADA" in dialogo.texto
    dialogo.accept()
    assert j.dialogo is None


def test_comparacao_pela_interface_e_dialogo_liberado(convertida):
    j = convertida[0]
    j.comparar()
    esperar(lambda: not j.ocupado, limite=300)
    dialogo = j.dialogo
    assert isinstance(dialogo, DialogoComparacao)
    assert dialogo.dados.identicas and dialogo.dados.metricas is None
    assert dialogo.dados.revelacao.sha256_pixels == REFS[PEQUENO]["sha256_pixels"] == dialogo.dados.png.sha256_pixels
    assert "IDÊNTICAS" in dialogo.veredito.text() and "7.962.624" in dialogo.veredito.text()
    assert dialogo.regiao == 4
    dialogo._clicar(0.9, 0.1)
    assert dialogo.regiao == 2 and "região 3 de 9" in dialogo.rotulo_detalhe.text()
    detalhe = dialogo.visores_detalhe[0].imagem
    assert (detalhe.width(), detalhe.height()) == (600, 450)
    assert dialogo.visores_detalhe[0].imagem == dialogo.visores_detalhe[1].imagem
    destruido = []
    dialogo.destroyed.connect(lambda *_: destruido.append(True))
    dialogo.accept()
    esperar(lambda: destruido, limite=5)  # não fica retido na memória
    assert j.dialogo is None


def test_comparacao_detecta_um_png_alterado(convertida, tmp_path):
    """Um único nível em um único canal basta; só então PSNR/SSIM são calculados."""
    destino = convertida[1]
    imagem = decodificar_libpng(destino / "EOS_350D__IMG_1707.png").copy()
    imagem[1000, 1000, 1] ^= 1
    alterado = tmp_path / "alterado.png"
    with open(alterado, "wb") as f:
        codificar_png16(f, imagem, nivel=1, chunks_auxiliares=[
            chunk_iccp("ProPhoto-v4", perfil_icc(OpcoesRevelacao().espaco))])
    d = comparar_revelacao_png(str(arquivo_do_corpus(PEQUENO)), str(alterado))
    assert not d.identicas
    assert (d.metricas.pixels_diferentes, d.metricas.diferenca_maxima) == (1, 1)
    assert d.metricas.psnr_db > 150 and d.metricas.ssim > 0.999999


def test_substituir_exige_confirmacao(app, tmp_path):
    existente = tmp_path / "EOS_5D_Mark_III__5G4A9396.png"
    existente.write_bytes(b"trabalho anterior")
    j = _janela(tmp_path)
    try:
        _adicionar(j, SRAW)
        j.opcoes.duplicados.setCurrentIndex(j.opcoes.duplicados.findData("substituir"))
        perguntas = []
        j.perguntar = lambda _titulo, texto, acao, itens: perguntas.append((acao, texto, *itens)) or False
        j.converter()
        assert j.lote is None and existente.read_bytes() == b"trabalho anterior"
        (acao, texto, item), = perguntas
        assert acao == "Substituir" and "1 arquivo já existe" in texto
        assert existente.name in item and str(existente.parent) in item
        j.perguntar = lambda *_: True
        _converter(j)
        assert sha256_pixels(decodificar_libpng(existente)) == REFS[SRAW]["sha256_pixels"]
    finally:
        j.encerrar()


def test_pular_e_modo_compatibilidade(app, tmp_path):
    existente = tmp_path / "EOS_5D_Mark_III__5G4A9396.png"
    existente.write_bytes(b"manter")
    j = _janela(tmp_path)
    try:
        _adicionar(j, SRAW)
        j.opcoes.duplicados.setCurrentIndex(j.opcoes.duplicados.findData("pular"))
        _converter(j)
        assert existente.read_bytes() == b"manter"
        assert j._selecionada()[1].saida.relatorio["resultado"] == "pulado"
        assert j.campos["Situação"].property("situacao") == "aviso" and not j.botao_comparar.isEnabled()
        j.opcoes.duplicados.setCurrentIndex(j.opcoes.duplicados.findData("renomear"))
        j.opcoes.definir_modo(Modo.COMPATIBILIDADE)
        _converter(j)
        assert j.campos["Espaço de cor"].text() == "sRGB"
        assert j.campos["Situação"].text().endswith("(1).png") and existente.read_bytes() == b"manter"
    finally:
        j.encerrar()


def test_cr2_que_some_antes_de_converter_vira_relatorio_de_falha(app, tmp_path):
    copia = tmp_path / "some.CR2"
    shutil.copy(arquivo_do_corpus(SRAW), copia)
    j = _janela(tmp_path / "saida")
    try:
        j.adicionar([str(copia)])
        esperar(lambda: not j.leve.ocupado)
        copia.unlink()
        _converter(j)
        saida = j._selecionada()[1].saida
        assert saida.resultado is None and saida.relatorio["resultado"] == "falha"
        assert saida.erro["codigo"] == "arquivo_nao_encontrado" and Path(saida.caminho_relatorio).is_file()
        assert j.campos["Situação"].property("situacao") == "erro" and j.botao_relatorio.isEnabled()
    finally:
        j.encerrar()


def _esperar_parcial(j: JanelaPrincipal, destino: Path) -> int:
    """Espera a gravação do PNG começar (o .partial existe) e devolve o PID do processo de trabalho."""
    esperar(lambda: any(destino.glob("*.partial")), limite=300)
    return j.lote.pids()[0]


def test_queda_do_processo_durante_a_gravacao(app, tmp_path):
    j = _janela(tmp_path)
    try:
        _adicionar(j, GRANDE)
        j.converter()
        pid = _esperar_parcial(j, tmp_path)
        psutil.Process(pid).kill()  # simula uma queda da LibRaw ou do sistema
        esperar(lambda: not j.ocupado, limite=120)
        assert list(tmp_path.iterdir()) == []  # nem PNG, nem .partial
        saida = j._selecionada()[1].saida
        assert saida.erro["codigo"] == "falha_processo_trabalho" and saida.relatorio["resultado"] == "falha"
    finally:
        j.encerrar()


def test_fechar_durante_a_gravacao_nao_deixa_nada(app, tmp_path):
    j = _janela(tmp_path)
    _adicionar(j, GRANDE)
    j.converter()
    pid = _esperar_parcial(j, tmp_path)
    respostas = [False, True]
    j.perguntar = lambda *_: respostas.pop(0)
    assert not j.close() and j.lote is not None  # "não sair": a conversão continua
    t0 = time.monotonic()
    assert j.close()
    assert time.monotonic() - t0 < 5
    assert list(tmp_path.iterdir()) == [] and not psutil.pid_exists(pid)
    assert not j.pesado._linha.is_alive() and not j.leve._linha.is_alive()
