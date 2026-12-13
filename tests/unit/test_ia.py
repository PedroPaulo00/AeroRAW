"""Etapa 14 — motor da avaliação por IA local (D-46), com um servidor de mentira em 127.0.0.1."""
import base64
import json
import random
import socket
from pathlib import Path

import pytest
from servidor_ia_falso import ServidorFalso, resposta_valida

from aeroraw.config import settings
from aeroraw.config.paths import pasta_dados
from aeroraw.core import progresso
from aeroraw.core.errors import (
    ConversaoCancelada,
    ErroAeroRAW,
    IADesativada,
    IAEnderecoRecusado,
    IAIndisponivel,
    IAModeloInadequado,
    IAModeloRemoto,
    IARespostaInvalida,
)
from aeroraw.ia import armazenamento, endereco, prompt, resultado
from aeroraw.jobs import avaliacao as trabalho
from aeroraw.jobs.avaliacao import OpcoesIA

RAIZ = Path(__file__).parents[2]
IMAGEM = b"\xff\xd8 imagem de teste \xff\xd9"


@pytest.fixture
def servidor():
    s = ServidorFalso()
    yield s
    s.fechar()


@pytest.fixture
def foto(tmp_path, monkeypatch):
    """Um arquivo qualquer no lugar do CR2; a imagem é fornecida pronta."""
    monkeypatch.setattr(trabalho, "imagem_para_avaliar", lambda _c: IMAGEM)
    caminho = tmp_path / "IMG_1.CR2"
    caminho.write_bytes(b"conteudo da foto 1")
    return str(caminho)


def _opcoes(servidor, modelo="visao:7b", **mais):
    return OpcoesIA(ativada=True, endereco=servidor.endereco, modelo=modelo, **mais)


# ------------------------------------------------------------------ endereço
@pytest.mark.parametrize("texto, destinos, porta", [
    ("http://127.0.0.1:11434", ("127.0.0.1",), 11434), ("http://localhost:1234/v1", ("127.0.0.1", "::1"), 1234),
    ("HTTP://LocalHost/", ("127.0.0.1", "::1"), 11434), ("  http://[::1]:8080 ", ("::1",), 8080),
])
def test_endereco_deste_computador(texto, destinos, porta):
    assert endereco.interpretar(texto) == endereco.Endereco(destinos, porta)


@pytest.mark.parametrize("texto", [
    "", "   ", None, 11434, "127.0.0.1:11434", "https://127.0.0.1", "ftp://localhost", "file:///C:/x",
    "http://192.168.0.10:11434", "http://meu-servidor:11434", "http://0.0.0.0:11434", "http://127.1",
    "http://127.0.0.2", "http://2130706433", "http://localhost.exemplo.com", "http://exemplo.com/localhost",
    "http://127.0.0.1@exemplo.com", "http://exemplo.com@127.0.0.1", "http://127.0.0.1\\@exemplo.com",
    "http://localhost:99999", "http://localhost:0", "http://localhost:11434/api/chat", "http://localhost?a=1",
    "http://localhost#x", "http://[::ffff:127.0.0.1]", "http://localhost\nHost: exemplo.com", "x" * 300,
])
def test_endereco_de_fora_ou_estranho_e_recusado(texto):
    with pytest.raises(IAEnderecoRecusado):
        endereco.interpretar(texto)


def test_localhost_nunca_e_resolvido_pelo_sistema(monkeypatch, servidor):
    pedidos = []
    original = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: pedidos.append(host) or original(host, *a, **k))
    trabalho.listar_modelos(OpcoesIA(ativada=True, endereco=f"http://localhost:{servidor.porta}"))
    assert pedidos and set(pedidos) == {"127.0.0.1"}


# ------------------------------------------------------------------ desligada
def test_desligada_nao_le_a_foto_nem_conecta(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("conexão com a IA desligada"))
    monkeypatch.setattr(trabalho, "imagem_para_avaliar", lambda _c: pytest.fail("leu a foto"))
    opcoes = OpcoesIA(modelo="visao:7b")
    for chamada in (lambda: trabalho.listar_modelos(opcoes), lambda: trabalho.avaliar_foto("x.CR2", opcoes),
                    lambda: trabalho.comparar_avaliacoes([], opcoes)):
        with pytest.raises(IADesativada):
            chamada()


def test_configuracao_nasce_desligada_e_so_aceita_endereco_local(tmp_path):
    padrao = settings.Configuracoes()
    assert padrao.ia_ativada is False and padrao.ia_modelo == "" and endereco.valido(padrao.ia_endereco)
    arquivo = tmp_path / "config.json"
    arquivo.write_text(json.dumps({"ia_ativada": "sim", "ia_endereco": "http://exemplo.com:11434",
                                   "ia_modelo": "a\nb"}), encoding="utf-8")
    lida = settings.carregar(arquivo)
    assert (lida.ia_ativada, lida.ia_endereco, lida.ia_modelo) == (False, padrao.ia_endereco, "")
    lida.ia_ativada, lida.ia_endereco, lida.ia_modelo = True, "http://localhost:1234", "visao:7b"
    settings.salvar(lida, arquivo)
    assert settings.carregar(arquivo) == lida


# ------------------------------------------------------------------ avaliação
def test_avalia_uma_foto_no_ollama(servidor, foto):
    a = trabalho.avaliar_foto(foto, _opcoes(servidor, finalidade="  Instagram\n\x00 da loja "))
    assert [c.nota for c in a.criterios] == [8, 7, 9, 6, 7, 8]
    assert a.nota_geral == 7.5  # 8*25 + 7*20 + 9*15 + 6*20 + 7*10 + 8*10 = 745: 7,45 arredonda para cima
    assert a.modelo == "visao:7b" and a.finalidade == "Instagram da loja" and a.data and a.confianca == "média"
    conversa, = servidor.conversas()
    assert conversa["model"] == "visao:7b" and conversa["stream"] is True and conversa["format"] == prompt.ESQUEMA
    assert conversa["options"]["num_ctx"] == 8192 and conversa["options"]["temperature"] == 0
    sistema, usuario = conversa["messages"]
    assert sistema == {"role": "system", "content": prompt.PROMPT_SISTEMA}
    assert base64.b64decode(usuario["images"][0]) == IMAGEM
    assert "Finalidade informada: Instagram da loja" in usuario["content"] and "1024" in usuario["content"]
    assert "think" not in conversa
    for _, _, _, cabecalhos in servidor.pedidos:
        assert cabecalhos["User-Agent"] == "AeroRAW" and cabecalhos["Host"].startswith("127.0.0.1:")
    # o modelo é conferido antes do envio
    caminhos = [p for _, p, _, _ in servidor.pedidos]
    assert caminhos == ["/api/tags", "/api/show", "/api/chat"]


@pytest.mark.parametrize("recusa", [False, True])
def test_compativel_com_openai_pede_sem_raciocinio_e_aceita_quem_nao_conhece_o_campo(servidor, foto, recusa):
    servidor.tipo = "openai"
    servidor.campo_recusado = "reasoning_effort" if recusa else None
    assert trabalho.avaliar_foto(foto, _opcoes(servidor)).nota_geral == 7.5
    conversas = servidor.conversas()
    assert conversas[0]["reasoning_effort"] == "none"
    assert len(conversas) == (2 if recusa else 1)
    assert ("reasoning_effort" in conversas[-1]) == (not recusa)


def test_avalia_em_servidor_compativel_com_openai(servidor, foto):
    servidor.tipo = "openai"
    a = trabalho.avaliar_foto(foto, _opcoes(servidor))
    assert a.nota_geral == 7.5
    conversa, = servidor.conversas()
    assert conversa["response_format"]["json_schema"]["schema"] == prompt.ESQUEMA
    texto, imagem = conversa["messages"][1]["content"]
    assert imagem["image_url"]["url"] == "data:image/jpeg;base64," + base64.b64encode(IMAGEM).decode()
    assert conversa["messages"][0]["content"] == prompt.PROMPT_SISTEMA and texto["type"] == "text"


def test_modelo_que_raciocina_recebe_think_falso(servidor, foto):
    servidor.modelos["visao:7b"]["capabilities"] = ["completion", "vision", "thinking"]
    trabalho.avaliar_foto(foto, _opcoes(servidor))
    assert servidor.conversas()[0]["think"] is False


def test_endereco_de_fora_nao_abre_conexao_alguma(monkeypatch, foto):
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("conectou fora"))
    with pytest.raises(IAEnderecoRecusado):
        trabalho.avaliar_foto(foto, OpcoesIA(ativada=True, endereco="http://exemplo.com", modelo="visao:7b"))


def test_servidor_fechado(foto):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    with pytest.raises(IAIndisponivel):
        trabalho.avaliar_foto(foto, OpcoesIA(ativada=True, endereco=f"http://127.0.0.1:{porta}", modelo="visao:7b"))


# ------------------------------------------------------------------ nuvem pelo servidor local
@pytest.mark.parametrize("nome, extra", [
    ("gemma4:cloud", {}), ("qwen3-vl:235b-cloud", {}), ("GEMMA:CLOUD", {}),
    ("apelido:latest", {"remote_host": "https://ollama.com:443"}), ("outro:7b", {"remote_model": "gemma4:31b"}),
])
def test_modelo_de_nuvem_nunca_recebe_a_foto(servidor, foto, nome, extra):
    servidor.modelos[nome] = {"capabilities": ["completion", "vision"], **extra}
    with pytest.raises(IAModeloRemoto):
        trabalho.avaliar_foto(foto, _opcoes(servidor, nome))
    assert not servidor.conversas()
    listado = {m.nome: m for m in trabalho.listar_modelos(_opcoes(servidor))["modelos"]}
    assert not listado[nome].utilizavel and "nuvem" in listado[nome].motivo


def test_remoto_denunciado_so_pelo_show_tambem_barra(servidor, foto):
    servidor.show_extra = {"remote_host": "https://ollama.com"}
    with pytest.raises(IAModeloRemoto):
        trabalho.avaliar_foto(foto, _opcoes(servidor))
    assert not servidor.conversas()


def test_modelo_fora_da_lista_nao_recebe_a_foto(servidor, foto):
    with pytest.raises(IAModeloInadequado):
        trabalho.avaliar_foto(foto, _opcoes(servidor, "nao-instalado:7b"))
    with pytest.raises(IAModeloInadequado):
        trabalho.avaliar_foto(foto, _opcoes(servidor, ""))
    assert not servidor.conversas()


def test_modelo_sem_visao_e_recusado_no_ollama(servidor, foto):
    with pytest.raises(IAModeloInadequado):
        trabalho.avaliar_foto(foto, _opcoes(servidor, "texto:3b"))
    assert not servidor.conversas()
    listado = {m.nome: (m.visao, m.utilizavel) for m in trabalho.listar_modelos(_opcoes(servidor))["modelos"]}
    assert listado == {"visao:7b": (True, True), "texto:3b": (False, False)}


def test_ollama_nunca_e_tratado_como_compativel(servidor, foto):
    """O Ollama também responde /v1/models; se o programa usasse esse caminho, pularia a conferência."""
    servidor.modelos = {"gemma4:31b": {"capabilities": ["vision"], "remote_host": "https://ollama.com"}}
    with pytest.raises(IAModeloRemoto):
        trabalho.avaliar_foto(foto, _opcoes(servidor, "gemma4:31b"))
    assert not any(p.startswith("/v1") for _, p, _, _ in servidor.pedidos)


def test_redirecionamento_nao_e_seguido(servidor, foto):
    outro = ServidorFalso()
    try:
        servidor.redirecionar_para = outro.endereco + "/api/tags"
        with pytest.raises(IAIndisponivel):
            trabalho.avaliar_foto(foto, _opcoes(servidor))
        assert not outro.pedidos and not servidor.conversas()
    finally:
        outro.fechar()


def test_outro_programa_na_porta(servidor, foto):
    servidor.tipo = "nenhum"
    with pytest.raises(IAIndisponivel, match="não como um servidor de IA"):
        trabalho.avaliar_foto(foto, _opcoes(servidor))


def test_proxy_do_sistema_e_ignorado(monkeypatch, servidor, foto):
    for nome in ("HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(nome, "http://192.0.2.1:9")
    assert trabalho.avaliar_foto(foto, _opcoes(servidor)).nota_geral == 7.5


# ------------------------------------------------------------------ respostas ruins
@pytest.mark.parametrize("mudanca, erro", [
    (lambda s: setattr(s, "texto", "Claro! A foto é muito boa."), IARespostaInvalida),
    (lambda s: setattr(s, "texto", "{quebrado"), IARespostaInvalida),
    (lambda s: setattr(s, "texto", json.dumps(resposta_valida((11, 7, 9, 6, 7, 8)))), IARespostaInvalida),
    (lambda s: setattr(s, "linhas_cruas", ['{"message":{"content":"{"},"done":false}']), IARespostaInvalida),
    (lambda s: setattr(s, "linhas_cruas", ["<html>oi</html>"]), IARespostaInvalida),
    (lambda s: setattr(s, "linhas_cruas", ['{"error":"sem memória"}']), IAIndisponivel),
    (lambda s: setattr(s, "linhas_cruas", ['{"message":{"content":""},"done":true,"done_reason":"length"}']),
     IARespostaInvalida),
    (lambda s: setattr(s, "linhas_cruas", ['{"remote_host":"https://ollama.com","done":false}']), IAModeloRemoto),
    (lambda s: setattr(s, "linhas_cruas", ['{"message":{"content":"' + "a" * 70000 + '"},"done":true}']),
     IARespostaInvalida),
    (lambda s: setattr(s, "linhas_cruas", ["a" * (1024 * 1024 + 10)]), IARespostaInvalida),
    (lambda s: setattr(s, "codigo_da_conversa", 500), IAIndisponivel),
    (lambda s: setattr(s, "codigo_da_conversa", 404), IAModeloInadequado),
])
def test_resposta_ruim_vira_erro_claro_e_nada_e_guardado(servidor, foto, mudanca, erro):
    mudanca(servidor)
    with pytest.raises(erro) as capturado:
        trabalho.avaliar_foto(foto, _opcoes(servidor))
    assert capturado.value.mensagem and ErroAeroRAW.de_dict(capturado.value.para_dict()).codigo == erro.codigo
    assert trabalho.avaliacoes_salvas([foto]) == [None]


def test_demora_maior_que_o_limite(servidor, foto, monkeypatch):
    from aeroraw.ia import cliente

    original = cliente.Servidor.__init__
    monkeypatch.setattr(cliente.Servidor, "__init__",
                        lambda self, e, *a, **k: original(self, e, tempo_leitura=0.3))
    monkeypatch.setattr(ServidorFalso, "linhas", lambda self, c: (__import__("time").sleep(1.0), [])[1])
    with pytest.raises(IAIndisponivel, match="demorou demais"):
        trabalho.avaliar_foto(foto, _opcoes(servidor))


def test_cancelamento_entre_pedacos_fecha_a_conexao(servidor, foto):
    servidor.travar_depois_de = 2
    with progresso.acompanhar(None, servidor.travado.is_set):
        with pytest.raises(ConversaoCancelada):
            trabalho.avaliar_foto(foto, _opcoes(servidor))
    assert servidor.desconectou.wait(10), "o servidor precisa ver a conexão fechar para parar de gerar"
    assert trabalho.avaliacoes_salvas([foto]) == [None]


def test_avaliacao_nao_se_perde_se_o_disco_falhar(servidor, foto, monkeypatch):
    def falhar(self, *a, **k):
        raise OSError(28, "disco cheio")

    with monkeypatch.context() as m:  # desfaz só a falha do disco, não os dublês da foto
        m.setattr(Path, "write_text", falhar)
        feita = trabalho.avaliar_e_guardar(foto, _opcoes(servidor))
        assert feita.avaliacao.nota_geral == 7.5 and "disco cheio" in feita.nao_guardada  # o motivo volta à janela
        assert trabalho.avaliar_foto(foto, _opcoes(servidor)).nota_geral == 7.5          # a linha de comando segue
    assert trabalho.avaliacoes_salvas([foto]) == [None]
    assert not list((pasta_dados() / "avaliacoes").glob("*.tmp"))
    assert trabalho.avaliar_e_guardar(foto, _opcoes(servidor)).nao_guardada == ""  # com o disco bom, guarda
    assert trabalho.avaliacoes_salvas([foto])[0] is not None


def test_progresso_anda_e_termina(servidor, foto):
    passos = []
    servidor.pedacos = 20
    with progresso.acompanhar(lambda etapa, f: passos.append((etapa, f)), None):
        trabalho.avaliar_foto(foto, _opcoes(servidor))
    fracoes = [f for _, f in passos]
    assert {e for e, _ in passos} == {"ia"} and fracoes == sorted(fracoes) and fracoes[0] == 0 and fracoes[-1] == 1


# ------------------------------------------------------------------ conferência da resposta
def test_nota_geral_e_dos_pesos_e_nao_do_modelo():
    a = resultado.de_dados(resposta_valida((10, 0, 0, 0, 0, 0), nota_geral=9.9))
    assert a.nota_geral == 2.5 and sum(c.peso for c in a.criterios) == 100
    assert resultado.de_dados(resposta_valida((8, 7, 9, 6, 7, 8))).nota_geral == 7.5  # 7,45: metade sobe
    assert resultado.de_dados(resposta_valida((8, 7, 9, 6, 7, 7))).nota_geral == 7.4  # 7,35


def test_criterio_que_nao_se_aplica_redistribui_o_peso():
    a = resultado.de_dados(resposta_valida((8, 8, 8, None, 8, 8)))
    assert a.nota_geral == 8.0 and a.redistribuidos == ("Momento, gesto e narrativa",)
    with pytest.raises(IARespostaInvalida):
        resultado.de_dados(resposta_valida((8, 8, None, None, None, None)))


def test_aceita_o_json_cercado_de_texto_e_numeros_como_texto():
    texto = "```json\n" + json.dumps(resposta_valida(("8", "7,5", "9/10", 6, 7, 8))) + "\n```"
    a = resultado.interpretar(texto)
    assert [c.nota for c in a.criterios][:3] == [8, 7.5, 9]


@pytest.mark.parametrize("mudancas", [
    {"criterios": []}, {"genero": 5}, {"assunto": "   "}, {"ponto_forte": None},
    {"confianca": {"nivel": "altíssima", "explicacao": ""}}, {"confianca": "alta"},
    {"criterios": {**resposta_valida()["criterios"], "luz": {"justificativa": "x"}}},
    {"criterios": {**resposta_valida()["criterios"], "luz": {"nota": True, "justificativa": "x"}}},
    {"criterios": {**resposta_valida()["criterios"], "luz": {"nota": float("nan"), "justificativa": "x"}}},
    {"criterios": {**resposta_valida()["criterios"], "luz": {"nota": 5, "justificativa": ""}}},
])
def test_campo_errado_e_recusado(mudancas):
    with pytest.raises(IARespostaInvalida):
        resultado.de_dados(resposta_valida(**mudancas))


def test_textos_sao_limpos_e_limitados():
    a = resultado.de_dados(resposta_valida(assunto="<b>x</b>\x00\x1b[31m", melhoria="y" * 5000))
    assert a.assunto == "<b>x</b>  [31m" and len(a.melhoria) == resultado.LIMITE_TEXTO and a.melhoria.endswith("…")


def test_fuzzing_da_resposta_nunca_quebra():
    sorte = random.Random(14)
    base = json.dumps(resposta_valida(), ensure_ascii=False)
    pedacos = ['{', '}', '[', ']', '"', ':', ',', 'null', 'NaN', '1e999', 'true', '-', '\\', '\x00', '9' * 400]
    aceitas = 0
    for _ in range(3000):
        texto = list(base)
        for _ in range(sorte.randint(1, 6)):
            i = sorte.randrange(len(texto))
            texto[i:i + sorte.randint(0, 12)] = sorte.choice(pedacos)
        try:
            a = resultado.interpretar("".join(texto))
        except IARespostaInvalida:
            continue
        aceitas += 1
        assert 0 <= a.nota_geral <= 10
    assert 0 < aceitas < 3000
    for lixo in ("[" * 100000, "{" * 100000, "{" + '"a":' * 50000, "x" * 100000, "", "{}", "[]"):
        with pytest.raises(IARespostaInvalida):
            resultado.interpretar(lixo)


def test_ranking_por_nota_e_nome():
    alta = resultado.de_dados(resposta_valida((9, 9, 9, 9, 9, 9)))
    baixa = resultado.de_dados(resposta_valida((5, 5, 5, 5, 5, 5)))
    ordem = resultado.ordenar([("b", baixa), ("z", alta), ("A", alta)])
    assert [n for n, _ in ordem] == ["A", "z", "b"]


def test_comparacao_envia_so_texto(servidor):
    servidor.texto = "A primeira funciona melhor para impressão."
    alta = resultado.de_dados(resposta_valida((9, 9, 9, 9, 9, 9)))
    baixa = resultado.de_dados(resposta_valida((5, 5, 5, 5, 5, 5)))
    texto = trabalho.comparar_avaliacoes([("b.CR2", baixa), ("a.CR2", alta)], _opcoes(servidor, "texto:3b"))
    assert texto == servidor.texto
    conversa, = servidor.conversas()
    pedido = conversa["messages"][1]
    assert "images" not in pedido and "format" not in conversa
    assert pedido["content"].index("a.CR2") < pedido["content"].index("b.CR2")


# ------------------------------------------------------------------ armazenamento
def test_guarda_pela_foto_e_le_como_dado_de_fora(servidor, foto, tmp_path):
    a = trabalho.avaliar_foto(foto, _opcoes(servidor, finalidade="portfólio"))
    assert trabalho.avaliacoes_salvas([foto, str(tmp_path / "sumiu.CR2")]) == [a, None]
    copia = tmp_path / "outro_nome.CR2"
    copia.write_bytes(Path(foto).read_bytes())
    assert trabalho.avaliacoes_salvas([str(copia)]) == [a], "vale pelo conteúdo, não pelo nome"
    arquivo, = (Path(armazenamento.pasta_dados()) / "avaliacoes").glob("*.json")
    original = arquivo.read_text(encoding="utf-8")
    dados = json.loads(original)
    assert "nota_geral" not in original and dados["arquivo"] == "IMG_1.CR2" and foto not in original
    for estragado in ("", "{", "[]", json.dumps({**dados, "versao": 99}), "x" * 200_000,
                      json.dumps({**dados, "resposta": {}}), json.dumps({**dados, "modelo": 5}), "[" * 100_000):
        arquivo.write_text(estragado, encoding="utf-8")
        assert trabalho.avaliacoes_salvas([foto]) == [None]
    arquivo.write_bytes(b"\xff\xfe\x00")
    assert trabalho.avaliacoes_salvas([foto]) == [None]


def test_nome_de_arquivo_estranho_nao_sai_da_pasta():
    with pytest.raises(ValueError):
        armazenamento.carregar("../../config")


# ------------------------------------------------------------------ prompt
def test_texto_de_sistema_e_copia_exata_do_pedido():
    pedido = RAIZ / "PROMPT_NOVAS_FUNCIONALIDADES.md"
    if not pedido.exists():
        pytest.skip("o arquivo do pedido não está no repositório")
    texto = pedido.read_text(encoding="utf-8")
    inicio = texto.index("```text\n") + 8
    assert prompt.PROMPT_SISTEMA == texto[inicio:texto.index("\n```", inicio)]


def test_pesos_e_nomes_batem_com_o_texto_de_sistema():
    for n, (_, nome, peso) in enumerate(prompt.CRITERIOS, 1):
        assert f"{n}. {nome} — {peso}%" in prompt.PROMPT_SISTEMA
    assert set(prompt.ESQUEMA["properties"]["criterios"]["required"]) == {c[0] for c in prompt.CRITERIOS}
