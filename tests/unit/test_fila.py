"""Etapa 7: progresso, cancelamento, importação de pastas, fila em lote e histórico."""
import _winapi
import sqlite3
import threading
import time
from pathlib import Path

import dubles_fila as dubles
import pytest

from aeroraw.config import settings
from aeroraw.config.modes import OpcoesGravacao, OpcoesRevelacao
from aeroraw.core import paralelo, progresso
from aeroraw.core.errors import ConversaoCancelada, ErroAeroRAW, TempoEsgotado
from aeroraw.core.gravacao import PoliticaDuplicados, limpar_parciais
from aeroraw.core.raw_decoder import TipoRaw
from aeroraw.jobs import fila, historico
from aeroraw.jobs.worker import ProcessoTrabalho

GB = 2**30


# ------------------------------------------------------------------ progresso e cancelamento
def test_sem_hospedeiro_nada_acontece():
    progresso.informar("x", 0.5)
    progresso.verificar_cancelamento()
    assert not progresso.cancelamento_pedido()


def test_progresso_limitado_e_sem_variacoes_minimas():
    recebido = []
    with progresso.acompanhar(lambda e, f: recebido.append((e, f)), None):
        for fracao in (0.0, 0.001, 0.005, 0.02, 7.0):
            progresso.informar("a", fracao)
        progresso.informar("b", 1.0)  # etapa nova sempre passa
    assert recebido == [("a", 0.0), ("a", 0.02), ("a", 1.0), ("b", 1.0)]
    progresso.informar("a", 0.5)
    assert len(recebido) == 4  # fora do bloco não há mais para onde enviar


def test_progresso_nunca_anda_para_tras():
    recebido = []
    with progresso.acompanhar(lambda e, f: recebido.append(f), None):
        progresso.informar("gravando", 0.33 + 0.52)  # 0.8500000000000001
        progresso.informar("verificando", 0.85)
        progresso.informar("outra", 0.2)
    assert recebido == sorted(recebido) and len(recebido) == 3


def test_verificar_cancelamento_lanca_o_erro_tipado():
    with progresso.acompanhar(None, lambda: True), pytest.raises(ConversaoCancelada):
        progresso.verificar_cancelamento()


@pytest.fixture
def processo():
    p = ProcessoTrabalho()
    yield p
    p.encerrar()


def test_processo_entrega_o_progresso_antes_do_resultado(processo):
    recebido = []
    assert processo.executar(dubles.passos, 4, ao_progredir=lambda e, f: recebido.append((e, f))) == "pronto"
    assert recebido == [("Passo", 0.25), ("Passo", 0.5), ("Passo", 0.75), ("Passo", 1.0)]
    # quem não pede o progresso recebe só o resultado, e o canal segue utilizável
    assert processo.executar(dubles.passos, 3) == "pronto"
    assert processo.executar(divmod, 7, 2) == (3, 1)


def test_tempo_limite_vale_para_o_pedido_inteiro(processo):
    processo.executar(divmod, 1, 1)  # processo já iniciado
    inicio = time.monotonic()
    with pytest.raises(TempoEsgotado):
        processo.executar(dubles.passos, 200, 0.05, tempo_limite=1.0)
    assert time.monotonic() - inicio < 3  # mensagens de progresso não renovam o prazo


def test_cancelamento_cooperativo_entre_processos(processo):
    inicio = time.monotonic()
    with pytest.raises(ConversaoCancelada):
        processo.executar(dubles.esperar_cancelamento,
                          ao_progredir=lambda *_: processo.pedir_cancelamento())
    assert time.monotonic() - inicio < 10


def test_cancelamento_pedido_antes_de_o_processo_existir(processo):
    processo.pedir_cancelamento()
    with pytest.raises(ConversaoCancelada):
        processo.executar(dubles.esperar_cancelamento)


# ------------------------------------------------------------------ pastas
def _criar(base: Path, *relativos: str) -> None:
    for r in relativos:
        (base / r).parent.mkdir(parents=True, exist_ok=True)
        (base / r).write_bytes(b"x")


def test_listar_cr2_inclui_subpastas_em_ordem_e_so_cr2(tmp_path):
    _criar(tmp_path, "b.CR2", "A.cr2", "foto.jpg", "x.cr3", "férias/ç/c.Cr2", "$RECYCLE.BIN/lixeira.CR2")
    v = fila.listar_cr2([str(tmp_path)])
    assert [Path(a).relative_to(tmp_path).as_posix() for a in v.arquivos] == ["A.cr2", "b.CR2", "férias/ç/c.Cr2"]
    assert (v.pastas_ilegiveis, v.truncada) == (0, False)
    assert fila.listar_cr2([str(tmp_path), str(tmp_path / "férias")]).arquivos == v.arquivos  # sem repetir


def test_listar_cr2_nao_segue_juncoes(tmp_path):
    _criar(tmp_path, "raiz/a.CR2")
    _winapi.CreateJunction(str(tmp_path / "raiz"), str(tmp_path / "raiz" / "ciclo"))
    v = fila.listar_cr2([str(tmp_path / "raiz")])
    assert [Path(a).name for a in v.arquivos] == ["a.CR2"]


def test_listar_cr2_avisa_quando_corta_no_limite(tmp_path):
    _criar(tmp_path, "1.CR2", "2.CR2", "3.CR2")
    v = fila.listar_cr2([str(tmp_path)], limite=2)
    assert len(v.arquivos) == 2 and v.truncada
    assert not fila.listar_cr2([str(tmp_path)], limite=3).truncada


def test_pasta_inexistente_conta_como_ilegivel(tmp_path):
    v = fila.listar_cr2([str(tmp_path / "nao_existe")])
    assert v.arquivos == () and v.pastas_ilegiveis == 1


# ------------------------------------------------------------------ fila
class Registrador:
    def __init__(self):
        self.eventos: list[fila.Evento] = []

    def __call__(self, evento):
        self.eventos.append(evento)

    def tipos(self, chave):
        return [e.tipo for e in self.eventos if e.chave == chave and e.tipo != "progresso"]

    @property
    def resumo(self):
        assert self.eventos[-1].tipo == "fim", [e.tipo for e in self.eventos]
        return self.eventos[-1].resumo


def _lote(tmp_path, nomes, memoria=64 * GB, og=None, **kwargs):
    pedidos = []
    for n in nomes:
        caminho = tmp_path / n
        caminho.parent.mkdir(parents=True, exist_ok=True)
        pedidos.append(fila.Pedido(n, str(caminho), 8_000_000))
    reg = Registrador()
    lote = fila.Lote(pedidos, OpcoesRevelacao(), og or OpcoesGravacao(), reg, funcao=dubles.converter,
                     memoria_livre=lambda: memoria, **kwargs)
    return lote, reg


def _executar(lote, limite=60):
    lote.iniciar()
    assert lote.esperar(limite), "a fila não terminou"


def _intervalos(pasta: Path) -> dict[str, list[tuple[float, float]]]:
    abertos, saida = {}, {}
    for linha in (pasta / "eventos.log").read_text(encoding="utf-8").splitlines():
        t, tipo, nome = linha.split(" ", 2)
        if tipo == "inicio":
            abertos[nome] = float(t)
        else:
            saida.setdefault(nome, []).append((abertos.pop(nome), float(t)))
    return saida


def _sobrepostos(a, b) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def test_uma_por_vez_na_ordem_e_resumo(tmp_path):
    lote, reg = _lote(tmp_path, ["a.CR2", "falha.CR2", "queda.CR2", "d.CR2"])
    _executar(lote)
    assert [e.chave for e in reg.eventos if e.tipo == "iniciou"] == ["a.CR2", "falha.CR2", "queda.CR2", "d.CR2"]
    assert lote.pico_simultaneo == 1
    r = reg.resumo  # a falha e a queda não param a fila
    assert (r.total, r.convertidas, r.falhas, r.puladas, r.canceladas, r.nao_iniciadas) == (4, 2, 2, 0, 0, 0)
    queda = next(e for e in reg.eventos if e.chave == "queda.CR2" and e.tipo == "terminou")
    assert queda.erro.codigo == "falha_processo_trabalho" and queda.saida.relatorio["resultado"] == "falha"
    # por nome: a queda gera um relatório real, com a data de agora; as falsas têm data fixa
    assert {Path(x.cr2).name: x.resultado for x in historico.listar()} == {
        "a.CR2": "aprovado", "falha.CR2": "falha", "queda.CR2": "falha", "d.CR2": "aprovado"}


def test_paralelismo_respeita_a_quantidade_pedida(tmp_path):
    lote, reg = _lote(tmp_path, [f"{i}.CR2" for i in range(5)], paralelismo=2)
    _executar(lote)
    assert lote.pico_simultaneo == 2 and reg.resumo.convertidas == 5
    marcos = [v[0] for v in _intervalos(tmp_path).values()]
    assert max(sum(_sobrepostos(a, b) for b in marcos) for a in marcos) >= 2
    # Etapa 8: os núcleos da máquina são divididos entre as conversões simultâneas
    esperado = max(1, paralelo.nucleos_padrao() // 2)
    assert {(tmp_path / f"{i}.CR2.nucleos").read_text() for i in range(5)} == {str(esperado)}


def test_uma_por_vez_usa_todos_os_nucleos(tmp_path):
    lote, reg = _lote(tmp_path, ["a.CR2"])
    _executar(lote)
    assert (tmp_path / "a.CR2.nucleos").read_text() == str(paralelo.nucleos_padrao())


def test_estimativa_de_memoria_usa_o_tipo_do_raw():
    def estimativa(tipo):
        lote = fila.Lote([fila.Pedido("x", "x.CR2", 20_000_000, tipo)], OpcoesRevelacao(), OpcoesGravacao(),
                         lambda e: None)
        return lote._pendentes[0].estimativa
    bayer, reduzido, desconhecido = estimativa(TipoRaw.BAYER), estimativa(TipoRaw.REDUZIDO), estimativa(None)
    assert bayer < reduzido == desconhecido  # sRAW/mRAW têm 4 canais no buffer; sem saber, supõe o pior


def test_sem_memoria_para_duas_roda_uma_por_vez(tmp_path):
    lote, reg = _lote(tmp_path, ["a.CR2", "b.CR2", "c.CR2"], paralelismo=3, memoria=GB // 2)
    _executar(lote)
    assert lote.pico_simultaneo == 1 and reg.resumo.convertidas == 3


def test_mesmo_destino_nunca_roda_ao_mesmo_tempo(tmp_path):
    og = OpcoesGravacao(pasta_destino=str(tmp_path / "saida"))
    lote, reg = _lote(tmp_path, ["x/igual.CR2", "y/igual.CR2", "z/outra.CR2"], og=og, paralelismo=3)
    assert fila.destinos_repetidos([fila.Pedido("1", str(tmp_path / "x/igual.CR2")),
                                    fila.Pedido("2", str(tmp_path / "y/IGUAL.cr2"))], og) == 1
    _executar(lote)
    assert reg.resumo.convertidas == 3 and lote.pico_simultaneo == 2
    x, y = _intervalos(tmp_path / "x")["igual.CR2"][0], _intervalos(tmp_path / "y")["igual.CR2"][0]
    assert not _sobrepostos(x, y)


def test_falta_de_memoria_em_paralelo_repete_sozinha_uma_vez(tmp_path):
    lote, reg = _lote(tmp_path, ["memoria.CR2", "lento.CR2"], paralelismo=2)
    lote.iniciar()
    inicio = time.monotonic()
    while "reenfileirado" not in reg.tipos("memoria.CR2"):
        assert time.monotonic() - inicio < 30
        time.sleep(0.02)
    assert lote.esperar(60)
    assert reg.tipos("memoria.CR2") == ["iniciou", "reenfileirado", "iniciou", "terminou"]
    assert reg.resumo.convertidas == 2 and reg.resumo.falhas == 0
    repeticao = _intervalos(tmp_path)["memoria.CR2"][1]
    assert not _sobrepostos(repeticao, _intervalos(tmp_path)["lento.CR2"][0])


def test_falta_de_memoria_sem_companhia_nao_repete(tmp_path):
    lote, reg = _lote(tmp_path, ["memoria.CR2"])
    _executar(lote)
    assert reg.tipos("memoria.CR2") == ["iniciou", "terminou"] and reg.resumo.falhas == 1


def test_cancelar_para_a_atual_e_nao_comeca_as_demais(tmp_path):
    lote, reg = _lote(tmp_path, ["a.CR2", "lento.CR2", "c.CR2", "d.CR2"])
    lote.iniciar()
    inicio = time.monotonic()
    while not any(e.tipo == "progresso" and e.chave == "lento.CR2" for e in reg.eventos):
        assert time.monotonic() - inicio < 30
        time.sleep(0.02)
    momento = time.monotonic()
    lote.cancelar()
    lote.cancelar()  # repetir não faz mal
    assert lote.esperar(30) and time.monotonic() - momento < 4  # atendido sem precisar matar
    r = reg.resumo
    assert (r.convertidas, r.canceladas, r.nao_iniciadas, r.falhas) == (1, 1, 2, 0)
    assert reg.tipos("c.CR2") == reg.tipos("d.CR2") == ["nao_iniciado"]
    assert "c.CR2" not in _intervalos(tmp_path)
    assert [x.resultado for x in historico.listar()] == ["cancelado", "aprovado"]  # não iniciadas não entram


def test_processo_que_ignora_o_cancelamento_e_encerrado_e_limpo(tmp_path, monkeypatch):
    monkeypatch.setattr(fila, "PRAZO_CANCELAMENTO_S", 0.7)
    lote, reg = _lote(tmp_path, ["teimoso.CR2", "b.CR2"])
    lote.iniciar()
    inicio = time.monotonic()
    while not list(tmp_path.glob("*.partial")):
        assert time.monotonic() - inicio < 30
        time.sleep(0.02)
    lote.cancelar()
    assert lote.esperar(30)
    assert not list(tmp_path.glob("*.partial"))
    r = reg.resumo
    assert (r.canceladas, r.nao_iniciadas, r.falhas) == (1, 1, 0)
    fim = next(e for e in reg.eventos if e.tipo == "terminou")
    assert fim.erro.codigo == "conversao_cancelada" and fim.saida.relatorio["resultado"] == "cancelado"


def test_parar_nao_deixa_parcial_nem_emite_mais_eventos(tmp_path):
    lote, reg = _lote(tmp_path, ["teimoso.CR2", "b.CR2"])
    lote.iniciar()
    inicio = time.monotonic()
    while not list(tmp_path.glob("*.partial")):
        assert time.monotonic() - inicio < 30
        time.sleep(0.02)
    antes = len(reg.eventos)
    momento = time.monotonic()
    lote.parar()
    assert time.monotonic() - momento < 6
    assert not list(tmp_path.glob("*.partial")) and len(reg.eventos) == antes
    assert not any(t.is_alive() for t in lote._linhas)


def test_remover_foto_que_ainda_nao_comecou(tmp_path):
    lote, reg = _lote(tmp_path, ["lento.CR2", "b.CR2", "c.CR2"])
    lote.iniciar()
    while "iniciou" not in reg.tipos("lento.CR2"):
        time.sleep(0.02)
    assert lote.remover("b.CR2") and not lote.remover("lento.CR2") and lote.total == 2
    lote.cancelar()
    assert lote.esperar(30)
    assert reg.tipos("b.CR2") == [] and reg.resumo.total == 2


def test_substituir_so_vale_para_o_que_foi_autorizado(tmp_path):
    saida = tmp_path / "saida"
    saida.mkdir()
    (saida / "antigo.png").write_bytes(b"autorizado")
    og = OpcoesGravacao(pasta_destino=str(saida), duplicados=PoliticaDuplicados.SUBSTITUIR)
    nomes = ["x/antigo.CR2", "y/antigo.CR2", "z/surgiu.CR2"]
    pedidos = [fila.Pedido(n, str(tmp_path / n)) for n in nomes]
    autorizados = fila.destinos_existentes(pedidos, og)
    assert autorizados == [saida / "antigo.png"]
    (saida / "surgiu.png").write_bytes(b"apareceu depois da pergunta")
    lote, reg = _lote(tmp_path, nomes, og=og, substituiveis=autorizados)
    _executar(lote)
    politicas = {e.chave: e.saida.relatorio["politica"] for e in reg.eventos if e.tipo == "terminou"}
    assert politicas == {"x/antigo.CR2": "substituir",   # o que o usuário autorizou
                         "y/antigo.CR2": "renomear",     # seria apagar um PNG deste mesmo lote
                         "z/surgiu.CR2": "renomear"}     # não existia quando a pergunta foi feita


def test_lote_vazio_termina(tmp_path):
    lote, reg = _lote(tmp_path, [])
    _executar(lote)
    assert reg.resumo.total == 0 and lote.terminado


def test_erro_de_quem_escuta_nao_derruba_a_fila(tmp_path):
    vistos = []

    def escuta(evento):
        vistos.append(evento.tipo)
        if evento.tipo == "iniciou":
            raise RuntimeError("falha de quem escuta")

    lote = fila.Lote([fila.Pedido("a", str(tmp_path / "a.CR2"))], OpcoesRevelacao(), OpcoesGravacao(), escuta,
                     funcao=dubles.converter)
    _executar(lote)
    assert vistos[-1] == "fim"


def test_limpeza_insiste_enquanto_o_parcial_esta_preso(tmp_path):
    parcial = tmp_path / "a.png.77-1f.partial"
    parcial.write_bytes(b"x")
    preso = open(parcial, "rb")  # no Windows impede apagar
    threading.Timer(0.5, preso.close).start()
    assert limpar_parciais(tmp_path / "a.png", [77], insistir_s=5) == [parcial] and not parcial.exists()


def test_queda_nao_apaga_o_parcial_de_outra_instancia(tmp_path):
    """Etapa 9: outra instância do programa grava o MESMO nome (dois IMG_0001.CR2 de cartões
    diferentes para a mesma pasta). A queda da conversão daqui limpa só o parcial do processo
    que caiu; antes, apagava o parcial da outra instância no meio da gravação."""
    saida = tmp_path / "saida"
    saida.mkdir()
    alheio = saida / "caido.png.4-0123abcd.partial"  # PID 4 = processo System: nunca é nosso
    alheio.write_bytes(b"gravando em outra instancia")
    og = OpcoesGravacao(pasta_destino=str(saida))
    lote, reg = _lote(tmp_path, ["a/caido.CR2"], og=og)
    _executar(lote)
    assert reg.resumo.falhas == 1
    assert sorted(p.name for p in saida.iterdir()) == [alheio.name]  # o do processo que caiu sumiu


# ------------------------------------------------------------------ histórico e configuração
def _relatorio(resultado="aprovado", nome="a.CR2"):
    return {"resultado": resultado, "data_hora": "2026-12-07T10:00:00-03:00",
            "original": {"caminho": f"C:/fotos/{nome}", "tamanho_bytes": 10},
            "png": {"caminho": "C:/fotos/a.png", "largura": 4, "altura": 3, "tamanho_bytes": 20},
            "revelacao": {"espaco_cor": "sRGB"}, "desempenho": {"tempos_s": {"total": 1.5}}}


def test_historico_guarda_lista_e_limpa(tmp_path):
    banco = tmp_path / "histórico" / "h.db"
    assert historico.listar(caminho=banco) == [] and historico.limpar(banco) == 0 and not banco.exists()
    assert historico.registrar(_relatorio(), "C:/r.json", banco)
    falha = {"resultado": "falha", "data_hora": "2026-12-07T10:01:00", "erro": {"mensagem": "quebrou"},
             "original": {"caminho": "C:/fotos/b'; DROP TABLE conversoes;--.CR2"}}
    assert historico.registrar(falha, None, banco)
    recente, antigo = historico.listar(caminho=banco)
    assert (recente.resultado, recente.mensagem, recente.png) == ("falha", "quebrou", None)
    assert "DROP TABLE" in recente.cr2
    assert (antigo.largura, antigo.altura, antigo.tamanho_png, antigo.tempo_s, antigo.relatorio) == \
        (4, 3, 20, 1.5, "C:/r.json")
    assert len(historico.listar(limite=1, caminho=banco)) == 1
    assert historico.limpar(banco) == 2 and historico.listar(caminho=banco) == []


def test_historico_em_ordem_da_data_mostrada(tmp_path):
    banco = tmp_path / "h.db"
    for hora in ("10:00:05", "10:00:01", "10:00:09"):  # ordem de término diferente da de início
        historico.registrar(_relatorio() | {"data_hora": f"2026-12-07T{hora}-03:00"}, None, banco)
    assert [r.data_hora[11:19] for r in historico.listar(caminho=banco)] == ["10:00:09", "10:00:05", "10:00:01"]


def test_historico_ilegivel_nao_e_apagado_e_nao_derruba_a_conversao(tmp_path):
    banco = tmp_path / "h.db"
    banco.write_bytes(b"isto nao e um banco" * 100)
    assert historico.registrar(_relatorio(), None, banco) is False
    with pytest.raises(ErroAeroRAW, match="histórico"):
        historico.listar(caminho=banco)
    assert banco.read_bytes() == b"isto nao e um banco" * 100
    assert historico.registrar({"incompleto": 1}, None, tmp_path / "outro.db") is False


def test_historico_aceita_gravacoes_simultaneas(tmp_path):
    banco = tmp_path / "h.db"
    resultados = []
    linhas = [threading.Thread(target=lambda: resultados.extend(
        historico.registrar(_relatorio(), None, banco) for _ in range(10))) for _ in range(4)]
    for t in linhas:
        t.start()
    for t in linhas:
        t.join()
    assert all(resultados) and len(historico.listar(caminho=banco)) == 40
    with sqlite3.connect(banco) as c:
        assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_paralelismo_padrao_e_um_e_valores_invalidos_voltam(tmp_path):
    arquivo = tmp_path / "c.json"
    assert settings.Configuracoes().paralelismo == 1
    for valor, esperado in ((3, 3), (0, 1), (9, 1), ("2", 1), (True, 1)):
        settings.salvar(settings.Configuracoes(paralelismo=valor), arquivo)
        assert settings.carregar(arquivo).paralelismo == esperado, valor
