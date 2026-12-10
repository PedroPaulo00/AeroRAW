"""Interface sem CR2 reais: temas, ícones, opções, configurações, cores na tela, executor e janela."""
import collections
import gc
import io
import json
import time
import weakref
from pathlib import Path

import numpy as np
import pytest
from conftest import esperar
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl, qInstallMessageHandler
from PySide6.QtGui import QDropEvent, QMouseEvent
from PySide6.QtWidgets import QPushButton

from aeroraw.config import settings
from aeroraw.config.modes import AltasLuzes, Area, Balanco, Modo, OpcoesRevelacao
from aeroraw.core.color import EspacoCor, perfil_icc
from aeroraw.core.demosaic import ALGORITMOS
from aeroraw.core.errors import FalhaInesperada, FalhaProcessoTrabalho
from aeroraw.core.gravacao import PoliticaDuplicados
from aeroraw.core.relatorio import resumo_verificacao
from aeroraw.jobs.previa import ImagemTela, regiao, reduzir
from aeroraw.ui import icones, temas
from aeroraw.ui.dialogos import Visor
from aeroraw.ui.executor import PRIORIDADE_ALTA, Canal
from aeroraw.ui.imagens import qimage
from aeroraw.ui.janela import LEGENDA_PREVIA, JanelaPrincipal
from aeroraw.ui.painel_opcoes import TEXTO_COMPRESSAO, PainelOpcoes


# ------------------------------------------------------------------ temas e ícones
def test_temas_tem_as_mesmas_cores_e_contraste_legivel(app):
    chaves = {frozenset(t.cores) for t in temas.TEMAS.values()}
    assert len(chaves) == 1 and tuple(temas.TEMAS) == settings.TEMAS
    for tema in temas.TEMAS.values():
        for texto, fundo in temas.PARES_DE_CONTRASTE:
            razao = temas.contraste(tema.cores[texto], tema.cores[fundo])
            assert razao >= 4.5, f"{tema.chave}: {texto} sobre {fundo} = {razao:.2f}"


def test_contraste_pela_definicao(app):
    assert temas.contraste("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert temas.contraste("#777777", "#777777") == pytest.approx(1.0)


@pytest.mark.parametrize("chave", settings.TEMAS)
def test_folha_de_estilo_aceita_pelo_qt(app, chave):
    avisos = []
    anterior = qInstallMessageHandler(lambda _t, _c, m: avisos.append(m))
    try:
        temas.aplicar_tema(app, chave)
        botao = QPushButton("x")
        botao.ensurePolished()
        botao.grab()
    finally:
        qInstallMessageHandler(anterior)
    assert not [a for a in avisos if "parse" in a.lower() or "stylesheet" in a.lower()], avisos
    qss = temas.folha_de_estilo(chave)
    assert "$" not in qss
    marca = qss.split('image: url("')[1].split('"')[0]
    assert Path(marca).is_file()


def test_icones_desenhados(app):
    for nome in ("app", "adicionar", "remover", "converter", "comparar", "relatorio", "pasta", "erro", "ok",
                 "foto", "espera"):
        com = icones.pixmap(nome, 32, True).toImage()
        sem = icones.pixmap(nome, 32, False).toImage()
        # o logo é uma figura própria; os demais ícones são discos que chegam perto do alto do quadrado
        assert com.pixelColor(16, 16 if nome == "app" else 3).alpha() > 0 and com.pixelColor(0, 0).alpha() == 0, nome
        assert (com == sem) == (nome == "app"), nome  # o logo é o mesmo em todos os temas (D-38)


# ------------------------------------------------------------------ configurações
def test_configuracoes_da_interface_ida_e_volta(tmp_path):
    p = tmp_path / "c.json"
    c = settings.Configuracoes(tema="aero_escuro", modo="personalizado", algoritmo="DHT", balanco="luz_do_dia",
                               espaco="ADOBE_RGB", altas_luzes="preservar_sinal", area="area_visivel_total",
                               compressao=0, metadados=False, pasta_destino="D:/Saída ção", duplicados="pular")
    settings.salvar(c, p)
    assert settings.carregar(p) == c


def test_substituir_nunca_e_lembrado(tmp_path):
    p = tmp_path / "c.json"
    settings.salvar(settings.Configuracoes(duplicados="substituir"), p)
    assert json.loads(p.read_text(encoding="utf-8"))["duplicados"] == "renomear"
    p.write_text('{"duplicados": "substituir"}', encoding="utf-8")  # editado à mão
    assert settings.carregar(p).duplicados == "renomear"


@pytest.mark.parametrize("campo,valor", [("tema", "rosa"), ("algoritmo", "LMMSE"), ("compressao", 10),
                                         ("compressao", True), ("metadados", 1), ("espaco", "P3"),
                                         ("pasta_destino", 5), ("remover_dados_pessoais", "sim"),
                                         ("remover_dados_pessoais", 1)])
def test_valor_invalido_volta_ao_padrao_so_naquele_campo(tmp_path, campo, valor):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"tema": "simplificado", campo: valor}), encoding="utf-8")
    c = settings.carregar(p)
    assert getattr(c, campo) == getattr(settings.Configuracoes(), campo)
    if campo != "tema":
        assert c.tema == "simplificado"


def test_valores_aceitos_sao_os_dos_enums():
    aceitos = {"modo": [m.value for m in Modo], "algoritmo": list(ALGORITMOS), "balanco": [b.value for b in Balanco],
               "espaco": [e.name for e in EspacoCor], "altas_luzes": [a.value for a in AltasLuzes],
               "area": [a.value for a in Area],
               "duplicados": [d.value for d in PoliticaDuplicados if d is not PoliticaDuplicados.SUBSTITUIR]}
    for campo, valores in aceitos.items():
        assert all(settings._VALIDOS[campo](v) for v in valores), campo


# ------------------------------------------------------------------ painel de opções
def test_modo_padrao_e_fidelidade_com_controles_travados(app):
    p = PainelOpcoes(settings.Configuracoes())
    assert p.modo() is Modo.FIDELIDADE and p.opcoes_revelacao() == OpcoesRevelacao()
    g = p.opcoes_gravacao()
    assert (g.pasta_destino, g.compressao, g.metadados, g.duplicados) == (None, 6, True, PoliticaDuplicados.RENOMEAR)
    assert not any(w.isEnabled() for w in (p.algoritmo, p.balanco, p.espaco, p.compressao, p.metadados))
    assert p.mesma_pasta.isChecked() and TEXTO_COMPRESSAO.endswith("(0\u00a0a\u00a09).")


def test_escolhas_personalizadas_sao_preservadas_ao_trocar_de_modo(app):
    p = PainelOpcoes(settings.Configuracoes())
    p.definir_modo(Modo.PERSONALIZADO)
    p.algoritmo.setCurrentIndex(p.algoritmo.findData("DCB"))
    p.espaco.setCurrentIndex(p.espaco.findData("ADOBE_RGB"))
    p.compressao.setValue(2)
    p.metadados.setChecked(False)
    p.definir_modo(Modo.COMPATIBILIDADE)
    assert p.espaco.currentData() == "SRGB" and p.compressao.value() == 6 and p.metadados.isChecked()
    assert p.opcoes_revelacao() == OpcoesRevelacao(espaco=EspacoCor.SRGB)
    assert (p.opcoes_gravacao().compressao, p.opcoes_gravacao().metadados) == (6, True)
    p.definir_modo(Modo.PERSONALIZADO)
    o, g = p.opcoes_revelacao(), p.opcoes_gravacao()
    assert (o.algoritmo, o.espaco, g.compressao, g.metadados) == ("DCB", EspacoCor.ADOBE_RGB, 2, False)


def test_destino_duplicados_e_memoria_valem_em_qualquer_modo(app, tmp_path):
    p = PainelOpcoes(settings.Configuracoes())
    p.definir_pasta(str(tmp_path))
    p.duplicados.setCurrentIndex(p.duplicados.findData("pular"))
    p.pouca_memoria.setChecked(True)
    assert p.opcoes_gravacao().pasta_destino == str(tmp_path)
    assert p.opcoes_gravacao().duplicados is PoliticaDuplicados.PULAR
    assert p.opcoes_revelacao().ignorar_limite_memoria
    p.mesma_pasta.setChecked(True)
    assert p.opcoes_gravacao().pasta_destino is None


def test_painel_exporta_e_restaura(app, tmp_path):
    inicial = settings.Configuracoes(modo="personalizado", algoritmo="PPG", compressao=9, pasta_destino=str(tmp_path),
                                     altas_luzes="preservar_sinal", remover_dados_pessoais=True)
    destino = settings.Configuracoes()
    PainelOpcoes(inicial).exportar(destino)
    for campo in ("modo", "algoritmo", "compressao", "pasta_destino", "altas_luzes", "metadados", "duplicados",
                  "remover_dados_pessoais"):
        assert getattr(destino, campo) == getattr(inicial, campo), campo


def test_remover_dados_pessoais_so_no_personalizado_e_com_metadados(app):
    p = PainelOpcoes(settings.Configuracoes())
    assert not p.sem_pessoais.isEnabled() and not p.sem_pessoais.isChecked()
    assert "GPS" in p.sem_pessoais.toolTip() and "números de série" in p.sem_pessoais.toolTip()
    p.definir_modo(Modo.PERSONALIZADO)
    assert p.sem_pessoais.isEnabled() and not p.opcoes_gravacao().remover_dados_pessoais  # padrão: desligada
    p.sem_pessoais.setChecked(True)
    assert p.opcoes_gravacao().remover_dados_pessoais
    p.metadados.setChecked(False)  # sem metadados não há o que remover
    assert not p.sem_pessoais.isEnabled() and not p.opcoes_gravacao().remover_dados_pessoais
    p.metadados.setChecked(True)
    assert p.sem_pessoais.isEnabled() and p.opcoes_gravacao().remover_dados_pessoais
    for modo in (Modo.FIDELIDADE, Modo.COMPATIBILIDADE):  # os modos fixos preservam tudo
        p.definir_modo(modo)
        assert not p.sem_pessoais.isEnabled() and not p.opcoes_gravacao().remover_dados_pessoais
    p.definir_modo(Modo.PERSONALIZADO)  # a escolha volta
    assert p.sem_pessoais.isChecked() and p.opcoes_gravacao().remover_dados_pessoais


# ------------------------------------------------------------------ imagens para a tela
@pytest.mark.parametrize("espaco", list(EspacoCor))
def test_cores_na_tela_conferem_com_a_littlecms(app, espaco):
    """Referência independente (LittleCMS via Pillow, só em teste): diferença máxima 1/255."""
    from PIL import Image, ImageCms

    niveis = np.arange(0, 256, 15, dtype=np.uint8)
    grade = np.stack(np.meshgrid(niveis, niveis, niveis, indexing="ij"), axis=-1).reshape(1, -1, 3)
    icc = perfil_icc(espaco)
    q = qimage(ImagemTela(grade.shape[1], 1, 16, (grade.astype(np.uint16) * 257).tobytes()), icc)
    nosso = np.array([[(c.red(), c.green(), c.blue()) for c in (q.pixelColor(x, 0) for x in range(q.width()))]])
    t = ImageCms.buildTransform(ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), "RGB", "RGB",
                                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC)
    referencia = np.asarray(ImageCms.applyTransform(Image.fromarray(grade), t)).astype(int)
    assert np.abs(nosso - referencia).max() <= 1


def test_imagem_de_8_bits_com_largura_impar(app):
    dados = np.arange(5 * 3 * 3, dtype=np.uint8).reshape(3, 5, 3)  # 15 bytes por linha (não múltiplo de 4)
    q = qimage(ImagemTela(5, 3, 8, dados.tobytes()))
    assert (q.pixelColor(4, 2).red(), q.pixelColor(4, 2).blue()) == (int(dados[2, 4, 0]), int(dados[2, 4, 2]))


@pytest.mark.parametrize("tipo", [np.uint8, np.uint16])
def test_reducao_por_media_de_blocos(tipo):
    img = (np.arange(130 * 90 * 3) * 7919 % np.iinfo(tipo).max).astype(tipo).reshape(130, 90, 3)
    visao = img[::-1, ::-1]  # visão com passos negativos, como a imagem girada da revelação
    r = reduzir(visao, 40)
    k = 4
    esperado = np.rint(visao[: 32 * k, : 22 * k].reshape(32, k, 22, k, 3).mean(axis=(1, 3)) + 1e-9)
    assert r.dtype == tipo and r.shape == (32, 22, 3) and np.abs(r.astype(float) - esperado).max() <= 1
    assert np.array_equal(reduzir(visao, 500), visao)


@pytest.mark.parametrize("largura,altura", [(8688, 5792), (2304, 3456), (500, 300), (1, 1)])
def test_regioes_ficam_dentro_da_imagem(largura, altura):
    retangulos = [regiao(largura, altura, i) for i in range(9)]
    for x, y, w, h in retangulos:
        assert 0 <= x and 0 <= y and x + w <= largura and y + h <= altura and w > 0 and h > 0
    if largura > 2000:
        assert len(set(retangulos)) == 9


def test_visor_informa_o_ponto_clicado(app):
    v = Visor()
    v.resize(400, 300)
    v.definir(qimage(ImagemTela(200, 100, 8, bytes(200 * 100 * 3))))
    pontos = []
    v.clicado.connect(lambda x, y: pontos.append((x, y)))
    for posicao in (QPointF(200, 150), QPointF(5, 5)):  # centro; fora da imagem
        v.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, posicao, posicao, Qt.MouseButton.LeftButton,
                                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert len(pontos) == 1 and pontos[0] == pytest.approx((0.5, 0.5), abs=0.02)


# ------------------------------------------------------------------ resumo do relatório
_ITENS = ["16 bits por canal, 3 canais", "Resolução", "Pixels idênticos à revelação", "Decodificação independente",
          "Original CR2 inalterado", "Perfil ICC", "Bloco EXIF", "Metadados lidos de volta"]


def _rel(**situacoes):
    itens = [{"item": n, "aprovado": situacoes.get(n, True), "evidencia": "x"} for n in _ITENS
             if situacoes.get(n, True) != "ausente"]
    return {"verificacao": itens, "png": {"largura": 10, "altura": 20, "perfil_icc": "p.icc"},
            "opcoes": {"gravacao": {"compressao": 3}}}


def test_resumo_aprovado():
    r = resumo_verificacao(_rel())
    assert [x[0] for x in r] == ["Profundidade de cor", "Resolução", "Compressão", "Integridade dos pixels exportados",
                                 "Arquivo RAW original", "Perfil de cor", "Metadados"]
    assert all(ok is True for _, _, ok in r)
    assert r[1][1] == "preservada (10 × 20)" and r[2][1] == "sem perdas (nível 3)"


@pytest.mark.parametrize("item", _ITENS)
@pytest.mark.parametrize("situacao", ["ausente", False])
def test_item_ausente_ou_reprovado_nunca_aparece_como_ok(item, situacao):
    r = resumo_verificacao(_rel(**{item: situacao}))
    ruins = [x for x in r if x[2] is not True]
    assert ruins and all(texto == "NÃO verificado" and ok is False for _, texto, ok in ruins)


def test_resumo_sem_metadados_por_opcao():
    r = resumo_verificacao(_rel(**{"Bloco EXIF": None}))
    assert r[-1] == ("Metadados", "não gravados (opção do usuário)", None)


def test_resumo_sem_dados_pessoais_exige_a_conferencia():
    """Etapa 8: com a opção, "sem dados pessoais" só aparece se a conferência existir e passar."""
    rel = _rel()
    rel["opcoes"]["gravacao"]["remover_dados_pessoais"] = True
    assert resumo_verificacao(rel)[-1] == ("Metadados", "NÃO verificado", False)  # item ausente
    rel["verificacao"].append({"item": "Dados pessoais removidos", "aprovado": True, "evidencia": "x"})
    assert resumo_verificacao(rel)[-1] == ("Metadados", "preservados, sem dados pessoais", True)
    rel["verificacao"][-1]["aprovado"] = False
    assert resumo_verificacao(rel)[-1] == ("Metadados", "NÃO verificado", False)


# ------------------------------------------------------------------ executor
@pytest.fixture
def canal(app):
    c = Canal("teste")
    yield c
    c.parar()


def test_canal_entrega_resultado_e_erro_na_linha_da_interface(canal):
    import threading

    recebido = []
    anotar = lambda r, e: recebido.append((r, e, threading.current_thread() is threading.main_thread()))
    canal.enviar(divmod, 17, 5, ao_terminar=anotar)
    canal.enviar(int, "xyz", ao_terminar=anotar)
    assert canal.ocupado
    esperar(lambda: len(recebido) == 2)
    assert recebido[0] == ((3, 2), None, True)
    assert isinstance(recebido[1][1], FalhaInesperada) and recebido[1][2] and not canal.ocupado


def test_canal_atende_primeiro_a_prioridade_alta(canal):
    ordem = []
    canal.enviar(time.sleep, 0.5, ao_terminar=lambda *_: ordem.append("em curso"))
    time.sleep(0.2)
    canal.enviar(abs, -1, ao_terminar=lambda *_: ordem.append("normal"))
    canal.enviar(abs, -2, ao_terminar=lambda *_: ordem.append("alta"), prioridade=PRIORIDADE_ALTA)
    esperar(lambda: len(ordem) == 3)
    assert ordem == ["em curso", "alta", "normal"]


def test_canal_nao_segura_o_resultado(canal):
    referencias = []
    canal.enviar(collections.OrderedDict, ao_terminar=lambda r, _e: referencias.append(weakref.ref(r)))
    esperar(lambda: referencias)

    def liberado():
        gc.collect()
        return referencias[0]() is None

    esperar(liberado, limite=5)


def test_canal_reciclado_encerra_o_processo_a_cada_tarefa(app):
    c = Canal("reciclado", reciclar=True)
    try:
        pids = []
        for _ in range(2):
            c.enviar(__import__("os").getpid, ao_terminar=lambda r, _e: pids.append(r))
        esperar(lambda: len(pids) == 2)
        assert pids[0] != pids[1] and c.pid is None
    finally:
        c.parar()


def test_parar_interrompe_uma_tarefa_longa_sem_entregar_resposta(app):
    import psutil

    c = Canal("longo")
    recebido = []
    c.enviar(time.sleep, 60, ao_terminar=lambda *a: recebido.append(a))
    esperar(lambda: c.pid is not None)
    pid = c.pid
    t0 = time.monotonic()
    c.parar()
    assert time.monotonic() - t0 < 5 and not c._linha.is_alive()
    assert not psutil.pid_exists(pid)
    app.processEvents()
    assert recebido == []


def test_processo_interrompido_vira_erro_tipado(canal):
    erros = []
    canal.enviar(time.sleep, 60, ao_terminar=lambda _r, e: erros.append(e))
    esperar(lambda: canal.pid is not None)
    time.sleep(0.3)
    canal._processo.interromper()
    esperar(lambda: erros)
    assert isinstance(erros[0], FalhaProcessoTrabalho)


# ------------------------------------------------------------------ janela
def _grupo_que_cai(caminhos, *_args):
    """Leitura em grupo que derruba o processo de trabalho (roda no processo filho)."""
    import os

    os._exit(9)


@pytest.fixture
def janela(app):
    j = JanelaPrincipal(settings.Configuracoes())
    j.perguntar = lambda *_: pytest.fail("pergunta inesperada")
    yield j
    j.encerrar()
    j.deleteLater()


def test_janela_vazia(janela):
    assert janela.acceptDrops() and janela.lista.count() == 0
    assert not any(b.isEnabled() for b in (janela.botao_converter, janela.botao_comparar, janela.botao_relatorio,
                                           janela.botao_remover))
    assert "NÃO é a revelação" in LEGENDA_PREVIA and "nunca é usada na conversão" in LEGENDA_PREVIA
    janela.converter()  # sem seleção: não faz nada
    assert not janela.pesado.ocupado


def test_arrastar_e_soltar_aceita_so_cr2(janela, tmp_path):
    (tmp_path / "pasta").mkdir()
    nomes = ["a.CR2", "b.cr2", "c.jpg", "d.CR3"]
    for n in nomes:
        (tmp_path / n).write_bytes(b"lixo")
    dados = QMimeData()
    dados.setUrls([QUrl.fromLocalFile(str(tmp_path / n)) for n in [*nomes, "pasta", "a.CR2"]])
    janela.dropEvent(QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, dados, Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier))
    assert [janela.lista.item(i).text() for i in range(janela.lista.count())] == ["a.CR2", "b.cr2"]
    mensagem = janela.mensagem.text()
    assert "2 fotos adicionadas" in mensagem and "2 arquivos ignorados" in mensagem and "pastas" in mensagem


def test_arquivo_invalido_e_identificado_e_nao_pode_ser_convertido(janela, tmp_path):
    falso = tmp_path / "quebrada.CR2"
    falso.write_bytes(b"isto nao e um CR2" * 50)
    janela.adicionar([str(falso)])
    esperar(lambda: not janela.leve.ocupado)
    assert "Arquivo inválido" in janela.lista.item(0).text()
    assert janela.campos["Situação"].text() == "O arquivo não é um Canon CR2."
    assert janela.campos["Situação"].property("situacao") == "erro"
    assert not janela.botao_converter.isEnabled() and janela.botao_remover.isEnabled()
    janela.remover_selecionada()
    assert janela.lista.count() == 0 and falso.exists()  # remover da lista não apaga o arquivo


def test_lista_lida_em_grupos(janela, tmp_path, monkeypatch):
    """Etapa 8: um pedido por grupo (o ExifTool parte uma vez por grupo), primeiro grupo menor."""
    from aeroraw.ui import janela as modulo

    grupos = []
    original = janela.leve.enviar

    def espiar(funcao, *args, **kwargs):
        if funcao is modulo.itens_da_lista:
            grupos.append(len(args[0]))
        return original(funcao, *args, **kwargs)

    monkeypatch.setattr(janela.leve, "enviar", espiar)
    caminhos = []
    for i in range(30):
        (tmp_path / f"{i:02}.CR2").write_bytes(b"lixo")
        caminhos.append(str(tmp_path / f"{i:02}.CR2"))
    assert janela.adicionar(caminhos) == 30
    esperar(lambda: not janela.leve.ocupado, limite=60)
    assert (modulo._PRIMEIRO_GRUPO, modulo._GRUPO) == (4, 12)
    assert grupos == [4, 12, 12, 2]
    assert all("Arquivo inválido" in janela.lista.item(i).text() for i in range(30))


def test_grupo_que_falha_inteiro_e_lido_foto_a_foto(janela, tmp_path, monkeypatch):
    from aeroraw.ui import janela as modulo

    monkeypatch.setattr(modulo, "itens_da_lista", _grupo_que_cai)
    for n in ("a.CR2", "b.CR2"):
        (tmp_path / n).write_bytes(b"lixo")
    janela.adicionar([str(tmp_path / "a.CR2"), str(tmp_path / "b.CR2")])
    esperar(lambda: not janela.leve.ocupado, limite=60)
    # o grupo derrubou o processo; cada foto foi lida sozinha depois, e o erro de cada uma aparece
    assert [janela.lista.item(i).text() for i in range(2)] == ["a.CR2\nArquivo inválido", "b.CR2\nArquivo inválido"]


def test_fechar_salva_as_escolhas_e_encerra(app):
    j = JanelaPrincipal(settings.Configuracoes())
    j.tema.amostras["simplificado"].click()
    j.opcoes.definir_modo(Modo.COMPATIBILIDADE)
    j.opcoes.duplicados.setCurrentIndex(j.opcoes.duplicados.findData("substituir"))
    assert j.close()
    c = settings.carregar()
    assert (c.tema, c.modo, c.duplicados) == ("simplificado", "compatibilidade", "renomear")
    assert not j.leve._linha.is_alive() and not j.pesado._linha.is_alive()
