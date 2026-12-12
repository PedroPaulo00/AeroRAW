"""Etapa 12 — triagem (D-44) com CR2 reais, no processo de trabalho.

- acervo CC0 (sem rostos): todas nítidas, olhos "N/A", nenhum erro;
- o CR2 não muda (SHA-256 antes e depois);
- o resultado não depende do processo nem do número de linhas de execução do OpenCV;
- uma foto ruim vira erro só dela; cancelamento; progresso;
- sem rede e sem iniciar programa algum (gancho de auditoria no processo de trabalho);
- fotos do usuário (``tests/corpus_usuario``, locais): rostos achados e o rosto grande tremido não passa
  como nítido (o defeito achado na Etapa 12).
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

import ajudantes_worker as aj
import pytest
from conftest import CORPUS, RAIZ, montar_cr2_sintetico

from aeroraw.core.errors import ConversaoCancelada
from aeroraw.core.hashing import sha256_arquivo
from aeroraw.jobs.triagem import analisar_fotos
from aeroraw.jobs.worker import ProcessoTrabalho
from aeroraw.triagem.resultado import Nitidez, Olhos, Sensibilidade, classificar

pytestmark = pytest.mark.corpus

ACERVO = sorted(CORPUS.glob("*.CR2"))
USUARIO = sorted((RAIZ / "tests" / "corpus_usuario").glob("*.CR2"))
sem_acervo = pytest.mark.skipif(not ACERVO, reason="acervo ausente: rode python tools/baixar_corpus.py")
sem_usuario = pytest.mark.skipif(len(USUARIO) < 5, reason="sem tests/corpus_usuario (fotos locais do usuário)")


@sem_acervo
def test_acervo_sem_rostos_todas_nitidas_e_cr2_intacto():
    antes = {p: sha256_arquivo(p) for p in ACERVO}
    resultados = analisar_fotos([str(p) for p in ACERVO])
    assert len(resultados) == len(ACERVO)
    for p, (m, erro) in zip(ACERVO, resultados):
        assert erro is None, (p.name, erro)
        assert m.rostos == () and max(m.largura, m.altura) == 2592, p.name
        for s in Sensibilidade:
            c = classificar(m, s)
            assert (c.nitidez, c.olhos, c.fonte) == (Nitidez.NITIDA, Olhos.NA, "imagem"), (p.name, s)
    assert {p: sha256_arquivo(p) for p in ACERVO} == antes


@sem_acervo
def test_no_processo_de_trabalho_o_resultado_e_o_mesmo_e_uma_foto_ruim_nao_para_as_outras(tmp_path):
    falso = tmp_path / "falso.CR2"
    falso.write_bytes(montar_cr2_sintetico())            # contêiner válido, sem prévia nem imagem
    texto = tmp_path / "texto.CR2"
    texto.write_text("não é um CR2", encoding="utf-8")
    fotos = [str(ACERVO[0]), str(falso), str(tmp_path / "sumiu.CR2"), str(texto), str(ACERVO[-1])]
    progresso: list[tuple[str, float]] = []
    with ProcessoTrabalho() as t:
        resultados = t.executar(analisar_fotos, fotos, tempo_limite=300,
                                ao_progredir=lambda etapa, f: progresso.append((etapa, f)))
    assert [e is None for _, e in resultados] == [True, False, False, False, True]
    assert resultados[2][1]["codigo"] == "arquivo_nao_encontrado"
    assert resultados[3][1]["codigo"] == "formato_invalido"
    assert all(r[1]["mensagem"] for r in resultados[1:4])
    locais = analisar_fotos([str(ACERVO[0]), str(ACERVO[-1])])
    assert [resultados[0][0], resultados[4][0]] == [m for m, _ in locais]   # igual fora do processo de trabalho
    assert progresso and {e for e, _ in progresso} == {"triagem"} and progresso[-1][1] == 1.0
    assert [f for _, f in progresso] == sorted(f for _, f in progresso)


def _fotos_com_rosto() -> list[str]:
    return [str(p) for p in (USUARIO or ACERVO)[:3]]


@pytest.mark.skipif(not (USUARIO or ACERVO), reason="sem CR2")
def test_resultado_nao_depende_do_numero_de_linhas_de_execucao():
    fotos = _fotos_com_rosto()
    respostas = []
    for linhas in (1, 4):
        with ProcessoTrabalho() as t:
            respostas.append(t.executar(aj.triar_com_linhas, linhas, fotos, tempo_limite=300))
    assert respostas[0] == respostas[1]
    assert all(e is None for _, e in respostas[0])


@sem_acervo
def test_sem_rede_e_sem_iniciar_programas():
    with ProcessoTrabalho() as t:  # processo próprio: o gancho de auditoria não sai mais dele
        eventos, resultados = t.executar(aj.triar_sob_auditoria, [str(ACERVO[0])], tempo_limite=300)
    assert resultados[0][1] is None
    assert eventos == []   # nem rede, nem ExifTool, nem processo algum


@sem_acervo
def test_cancelamento_pedido_antes():
    t = ProcessoTrabalho()
    try:
        t.pedir_cancelamento()
        with pytest.raises(ConversaoCancelada):
            t.executar(analisar_fotos, [str(ACERVO[0])], tempo_limite=120)
    finally:
        t.encerrar()


@sem_acervo
def test_cancelamento_no_meio_encerra_logo():
    fotos = [str(p) for p in ACERVO] * 4
    t = ProcessoTrabalho()
    andou = threading.Event()
    try:
        def cancelar_quando_andar():
            andou.wait(120)
            t.pedir_cancelamento()

        threading.Thread(target=cancelar_quando_andar, daemon=True).start()
        inicio = []
        with pytest.raises(ConversaoCancelada):
            t.executar(analisar_fotos, fotos, tempo_limite=300,
                       ao_progredir=lambda _e, f: (f > 0.05 and not andou.is_set() and
                                                   (inicio.append(time.monotonic()), andou.set())))
        assert time.monotonic() - inicio[0] < 5   # trecho encerrável: não espera o lote acabar
    finally:
        t.encerrar()


@sem_usuario
def test_fotos_do_usuario_rostos_e_o_rosto_grande_tremido():
    resultados = analisar_fotos([str(p) for p in USUARIO])
    assert all(e is None for _, e in resultados)
    por_nome = {p.stem: m for p, (m, _) in zip(USUARIO, resultados)}
    assert all(m.relevantes() for m in por_nome.values())          # todas são retratos
    # Rosto grande (≈230 px entre os olhos) e tremido: a medida do rosto inteiro sozinha o dava como
    # nítido (0,409); a faixa dos olhos o tira de "nítida" na Média e na Alta.
    tremido = por_nome["img_teste (2)"]
    assert tremido.principal().olhos > 200
    for s in (Sensibilidade.MEDIA, Sensibilidade.ALTA):
        assert classificar(tremido, s).nitidez is not Nitidez.NITIDA
    # Plateia desfocada atrás do retratado: achada, mas fora dos relevantes
    grupo = por_nome["img_teste (5)"]
    assert len(grupo.rostos) > len(grupo.relevantes()) >= 1
    assert classificar(grupo).nitidez is Nitidez.NITIDA


@sem_acervo
def test_na_janela_analisar_e_converter_as_aprovadas(app, tmp_path):
    """Etapa 13, sem dublês: a janela analisa no processo de trabalho e converte pela fila só as aprovadas."""
    from conftest import esperar

    from aeroraw.config import settings
    from aeroraw.ui.janela import JanelaPrincipal

    fotos = sorted(ACERVO, key=lambda p: p.stat().st_size)[:2]
    antes = [sha256_arquivo(p) for p in fotos]
    j = JanelaPrincipal(settings.Configuracoes(pasta_destino=str(tmp_path), compressao=1, modo="personalizado"))
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    try:
        j.adicionar([str(p) for p in fotos])
        esperar(lambda: not j.leve.ocupado, 120)
        j.botao_analisar.click()
        esperar(lambda: not j.triagem.ativa, 120)
        assert "2 aprovadas, 0 borradas" in j.mensagem.text(), j.mensagem.text()
        j.lista.setCurrentRow(0)
        j._aprovar([1], False)  # tira a segunda das aprovadas
        assert j.botao_aprovadas.text() == "Converter 1 aprovada"
        j.botao_aprovadas.click()
        assert j.lote is not None and "1 não aprovada ficou de fora." in j.mensagem.text()
        esperar(lambda: j.lote is None, 300)
        assert j.ultimo_resumo.convertidas == j.ultimo_resumo.total == 1
    finally:
        j.encerrar()
        j.deleteLater()
    assert [p.stem for p in tmp_path.glob("*.png")] == [fotos[0].stem]
    assert [sha256_arquivo(p) for p in fotos] == antes
