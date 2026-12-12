"""Etapa 14 — avaliação por IA (D-46) com CR2 reais, no processo de trabalho, contra um servidor de mentira.

- o que sai é a prévia da câmera com 1024 px no lado maior, sem EXIF, e nada do CR2;
- desligada não toca na rede; ligada, só fala com 127.0.0.1; não inicia programa algum;
- cancelar no meio da geração encerra o processo e fecha a conexão;
- o CR2 não muda.
"""
from __future__ import annotations

import base64
import threading
import time

import ajudantes_worker as aj
import cv2
import numpy as np
import pytest
from conftest import CORPUS, esperar
from servidor_ia_falso import ServidorFalso

from aeroraw.config import settings
from aeroraw.core.errors import ConversaoCancelada
from aeroraw.core.hashing import sha256_arquivo
from aeroraw.jobs.avaliacao import OpcoesIA, avaliar_foto
from aeroraw.jobs.worker import ProcessoTrabalho
from aeroraw.ui.dialogo_ia import DialogoIA

ACERVO = sorted(CORPUS.glob("*.CR2"), key=lambda p: p.stat().st_size)
pytestmark = [pytest.mark.corpus,
              pytest.mark.skipif(not ACERVO, reason="acervo ausente: rode python tools/baixar_corpus.py")]


@pytest.fixture
def servidor():
    s = ServidorFalso()
    yield s
    s.fechar()


def test_no_processo_de_trabalho_so_rede_local_e_so_a_previa_reduzida(servidor):
    foto = ACERVO[0]
    antes = sha256_arquivo(foto)
    opcoes = OpcoesIA(ativada=True, endereco=servidor.endereco, modelo="visao:7b")
    with ProcessoTrabalho() as t:  # processo próprio: o gancho de auditoria não sai mais dele
        desligada, eventos, avaliacao = t.executar(aj.avaliar_sob_auditoria, str(foto), opcoes, tempo_limite=300)
    assert avaliacao.nota_geral == 7.5
    assert desligada == []  # nem rede, nem processo, com a avaliação desligada
    conexoes = [args[1] for nome, _, args in eventos if nome == "socket.connect"]
    assert conexoes and all(c.startswith("('127.0.0.1', ") and str(servidor.porta) in c for c in conexoes), conexoes
    assert not [e for e in eventos if not e[0].startswith(("socket.", "http.client."))], eventos

    conversa, = servidor.conversas()
    jpeg = base64.b64decode(conversa["messages"][1]["images"][0])
    imagem = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_UNCHANGED)
    assert max(imagem.shape[:2]) == 1024 and imagem.shape[2] == 3
    assert jpeg[:4] == b"\xff\xd8\xff\xe0" and b"Exif" not in jpeg and b"Canon" not in jpeg
    assert len(jpeg) < 500_000 and foto.name not in str(servidor.conversas())  # nem o nome do arquivo
    assert sha256_arquivo(foto) == antes


def test_cancelar_no_meio_da_geracao_encerra_o_processo(servidor):
    servidor.travar_depois_de = 2
    opcoes = OpcoesIA(ativada=True, endereco=servidor.endereco, modelo="visao:7b")
    t = ProcessoTrabalho()
    inicio = []
    try:
        def cancelar_quando_travar():
            servidor.travado.wait(120)
            time.sleep(0.5)
            inicio.append(time.monotonic())
            t.pedir_cancelamento()

        threading.Thread(target=cancelar_quando_travar, daemon=True).start()
        with pytest.raises(ConversaoCancelada):
            t.executar(avaliar_foto, str(ACERVO[0]), opcoes, tempo_limite=300)
        assert time.monotonic() - inicio[0] < 5
        assert servidor.desconectou.wait(10), "o servidor precisa ver a conexão fechar"
    finally:
        t.encerrar()


def test_cancelar_na_janela_nao_vira_falha_no_registro(app, servidor, caplog):
    servidor.travar_depois_de = 2
    d = DialogoIA([str(ACERVO[0])], settings.Configuracoes(ia_ativada=True, ia_endereco=servidor.endereco),
                  lambda *_: True)
    try:
        d.show()
        esperar(lambda: d.botao_avaliar.isEnabled(), 120)
        d.botao_avaliar.click()
        esperar(servidor.travado.is_set, 120)
        d.botao_cancelar.click()
        assert servidor.desconectou.wait(10) and d.avaliacoes == [None]
        assert not [r for r in caplog.records if r.levelname == "ERROR"], caplog.text
    finally:
        d.reject()
        d.deleteLater()


def test_a_janela_avalia_pelo_processo_de_trabalho_e_guarda(app, servidor):
    """Sem dublês na tela: canal, processo de trabalho e CR2 reais; só o modelo é de mentira."""
    fotos = [str(f) for f in ACERVO[:2]]
    antes = [sha256_arquivo(f) for f in fotos]
    config = settings.Configuracoes(ia_ativada=True, ia_endereco=servidor.endereco)
    d = DialogoIA(fotos, config, lambda *_: True)
    try:
        d.show()
        esperar(lambda: d.botao_avaliar.isEnabled(), 120)
        d.botao_avaliar.click()
        esperar(lambda: all(d.avaliacoes) and not d.avaliando, 180)
        assert d.tabela.item(0, 1).text() == "7,5" and "2 de 2" in d.estado.text()
    finally:
        d.reject()
        d.deleteLater()
    assert [sha256_arquivo(f) for f in fotos] == antes and len(servidor.conversas()) == 2
    outra = DialogoIA(fotos, settings.Configuracoes(), lambda *_: True)  # desligada: ainda mostra o guardado
    try:
        esperar(lambda: all(outra.avaliacoes), 120)
        assert len(servidor.conversas()) == 2
    finally:
        outra.reject()
        outra.deleteLater()
