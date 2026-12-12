"""Conversa com o servidor de IA deste computador (D-46). Único módulo do AeroRAW que usa a rede.

- Só 127.0.0.1 e ::1 (``endereco``). ``http.client`` não usa o proxy do sistema nem segue redirecionamentos.
- Servidores: Ollama (``/api``) ou compatível com a API da OpenAI (``/v1``: LM Studio, llama.cpp). O
  tipo é descoberto a cada uso: assim um Ollama nunca é tratado como "compatível", o que pularia a
  conferência dos modelos de nuvem.
- **Nuvem pelo servidor local:** o Ollama repassa modelos ``:cloud`` para ollama.com por este mesmo
  endereço. Antes de CADA envio, o modelo precisa constar na lista do servidor sem marca de remoto.
  Num servidor só "compatível" não há como conferir; recusam-se os nomes marcados como de nuvem.
- Toda resposta tem tamanho limitado.
"""
from __future__ import annotations

import base64
import http.client
import json
import re
from typing import Callable, Iterator

from ..core import progresso
from ..core.errors import IAIndisponivel, IAModeloInadequado, IAModeloRemoto, IARespostaInvalida
from .endereco import Endereco
from .resultado import ModeloIA

OLLAMA, OPENAI = "ollama", "openai"

_AGENTE = "AeroRAW"
_LIMITE_LISTA = 4 * 1024 * 1024      # /api/tags, /api/show, /v1/models
_LIMITE_LINHA = 1024 * 1024
_LIMITE_FLUXO = 16 * 1024 * 1024     # a resposta inteira, contando o envelope de cada pedaço
_LIMITE_CONTEUDO = 64 * 1024         # o texto do modelo
_CONTEXTO = 8192                     # o padrão do Ollama (4096) é curto para instruções + imagem + resposta
_LIMITE_TOKENS = 2048                # da resposta
_NUVEM = re.compile(r"(:|-)cloud$", re.IGNORECASE)  # "nome:cloud" e "nome:31b-cloud"

Andamento = Callable[[int], None]  # recebe quantos caracteres do texto já chegaram


def nome_de_nuvem(nome: str) -> bool:
    return bool(_NUVEM.search(nome.strip()))


class Servidor:
    """Um pedido por conexão. ``tempo_leitura``: quanto esperar o próximo pedaço da resposta."""

    def __init__(self, endereco: Endereco, tempo_conexao: float = 5.0, tempo_leitura: float = 900.0) -> None:
        self.endereco, self._tempo_conexao, self._tempo_leitura = endereco, tempo_conexao, tempo_leitura
        self.tipo: str | None = None
        self._destino: str | None = None  # o que respondeu

    # ------------------------------------------------------------------ transporte
    def _abrir(self, metodo: str, caminho: str, corpo: dict | None = None):
        dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
        cabecalhos = {"User-Agent": _AGENTE, "Connection": "close"}
        if dados is not None:
            cabecalhos["Content-Type"] = "application/json"
        falha = None
        for destino in (self._destino,) if self._destino else self.endereco.destinos:
            conexao = http.client.HTTPConnection(destino, self.endereco.porta, timeout=self._tempo_conexao)
            try:
                conexao.connect()
            except OSError as e:
                falha = e
                conexao.close()
                continue
            self._destino = destino
            try:
                conexao.sock.settimeout(self._tempo_leitura)
                conexao.request(metodo, caminho, body=dados, headers=cabecalhos)
                return conexao, conexao.getresponse()
            except (OSError, http.client.HTTPException) as e:
                conexao.close()
                raise IAIndisponivel(detalhe=f"{metodo} {caminho}: {type(e).__name__}: {e}") from e
        raise IAIndisponivel(detalhe=f"porta {self.endereco.porta}: {type(falha).__name__}: {falha}")

    def _json(self, metodo: str, caminho: str, corpo: dict | None = None) -> tuple[int, object]:
        """(código HTTP, objeto ou None se a resposta não for JSON)."""
        conexao, resposta = self._abrir(metodo, caminho, corpo)
        try:
            bruto = resposta.read(_LIMITE_LISTA + 1)
        except (OSError, http.client.HTTPException) as e:
            raise IAIndisponivel(detalhe=f"{caminho}: {type(e).__name__}: {e}") from e
        finally:
            conexao.close()
        if len(bruto) > _LIMITE_LISTA:
            raise IARespostaInvalida(detalhe=f"{caminho}: resposta grande demais")
        try:
            return resposta.status, json.loads(bruto.decode("utf-8"))
        except (ValueError, RecursionError):
            return resposta.status, None

    # ------------------------------------------------------------------ modelos
    def _lista_ollama(self) -> list[dict] | None:
        codigo, dados = self._json("GET", "/api/tags")
        # "models" em forma de lista é o que identifica o Ollama (o LM Studio responde 200 com um erro)
        if codigo == 200 and isinstance(dados, dict) and isinstance(dados.get("models"), list):
            return [m for m in dados["models"] if isinstance(m, dict) and isinstance(m.get("name"), str)]
        return None

    def _lista_openai(self) -> list[str] | None:
        codigo, dados = self._json("GET", "/v1/models")
        if codigo == 200 and isinstance(dados, dict) and isinstance(dados.get("data"), list):
            return [m["id"] for m in dados["data"] if isinstance(m, dict) and isinstance(m.get("id"), str)]
        return None

    def _identificar(self) -> list:
        """Descobre o tipo do servidor e devolve a lista de modelos dele."""
        lista = self._lista_ollama()
        if lista is not None:
            self.tipo = OLLAMA
            return lista
        lista = self._lista_openai()
        if lista is not None:
            self.tipo = OPENAI
            return lista
        raise IAIndisponivel("O endereço respondeu, mas não como um servidor de IA conhecido (Ollama ou "
                             "compatível com a API da OpenAI).", "sem /api/tags nem /v1/models")

    @staticmethod
    def _remoto(entrada: dict) -> bool:
        return bool(entrada.get("remote_model") or entrada.get("remote_host"))

    def _detalhes_ollama(self, nome: str) -> tuple[bool, list[str]]:
        """(é remoto, capacidades) pelo /api/show."""
        codigo, dados = self._json("POST", "/api/show", {"model": nome})
        if codigo != 200 or not isinstance(dados, dict):
            raise IAModeloInadequado(detalhe=f"/api/show {codigo} para {nome!r:.100}")
        capacidades = dados.get("capabilities")
        return self._remoto(dados), [c for c in capacidades if isinstance(c, str)] if isinstance(capacidades, list) \
            else []

    def listar(self) -> list[ModeloIA]:
        lista = self._identificar()
        modelos = []
        if self.tipo == OPENAI:
            for nome in lista:
                motivo = "Roda na nuvem: a foto sairia do computador." if nome_de_nuvem(nome) else ""
                modelos.append(ModeloIA(nome, None, motivo))
            return modelos
        for entrada in lista:
            nome = entrada["name"]
            if nome_de_nuvem(nome) or self._remoto(entrada):
                modelos.append(ModeloIA(nome, None, "Roda na nuvem: a foto sairia do computador."))
                continue
            remoto, capacidades = self._detalhes_ollama(nome)
            visao = "vision" in capacidades
            motivo = ("Roda na nuvem: a foto sairia do computador." if remoto
                      else "" if visao else "Não enxerga imagens.")
            modelos.append(ModeloIA(nome, visao, motivo))
        return modelos

    def exigir_local(self, nome: str, com_imagem: bool) -> list[str]:
        """Confere, agora, que o modelo está neste computador. Devolve as capacidades (só no Ollama).

        Chamado imediatamente antes de cada envio. Na dúvida, não envia.
        """
        if not nome:
            raise IAModeloInadequado("Escolha um modelo de IA.", "nenhum modelo")
        if nome_de_nuvem(nome):
            raise IAModeloRemoto(detalhe=f"nome de nuvem: {nome!r:.100}")
        lista = self._identificar()
        if self.tipo == OPENAI:
            if nome not in lista:
                raise IAModeloInadequado(detalhe=f"{nome!r:.100} não está em /v1/models")
            return []
        entradas = [m for m in lista if m["name"] == nome]
        if not entradas:
            raise IAModeloInadequado(detalhe=f"{nome!r:.100} não está em /api/tags")
        if any(self._remoto(m) for m in entradas):
            raise IAModeloRemoto(detalhe=f"/api/tags marca {nome!r:.100} como remoto")
        remoto, capacidades = self._detalhes_ollama(nome)
        if remoto:
            raise IAModeloRemoto(detalhe=f"/api/show marca {nome!r:.100} como remoto")
        if com_imagem and "vision" not in capacidades:
            raise IAModeloInadequado(detalhe=f"{nome!r:.100} sem a capacidade vision: {capacidades}")
        return capacidades

    # ------------------------------------------------------------------ conversa
    def conversar(self, modelo: str, sistema: str, pedido: str, imagem_jpeg: bytes | None = None,
                  esquema: dict | None = None, ao_andar: Andamento | None = None) -> str:
        """Envia a conversa (conferindo o modelo antes) e devolve o texto completo da resposta."""
        capacidades = self.exigir_local(modelo, com_imagem=imagem_jpeg is not None)
        imagem = None if imagem_jpeg is None else base64.b64encode(imagem_jpeg).decode("ascii")
        if self.tipo == OLLAMA:
            usuario: dict = {"role": "user", "content": pedido}
            if imagem is not None:
                usuario["images"] = [imagem]
            corpo: dict = {"model": modelo, "messages": [{"role": "system", "content": sistema}, usuario],
                           "stream": True, "keep_alive": "5m",
                           "options": {"temperature": 0, "seed": 0, "num_ctx": _CONTEXTO, "num_predict": _LIMITE_TOKENS}}
            if esquema is not None:
                corpo["format"] = esquema
            if "thinking" in capacidades:
                corpo["think"] = False  # o raciocínio à parte só faria demorar mais
            return self._fluxo("/api/chat", corpo, self._pedaco_ollama, ao_andar)
        conteudo: object = pedido
        if imagem is not None:
            conteudo = [{"type": "text", "text": pedido},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{imagem}"}}]
        # sem "reasoning_effort", um modelo que raciocina gasta todo o limite e devolve texto vazio
        corpo = {"model": modelo, "stream": True, "temperature": 0, "max_tokens": _LIMITE_TOKENS,
                 "reasoning_effort": "none",
                 "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": conteudo}]}
        if esquema is not None:
            corpo["response_format"] = {"type": "json_schema",
                                        "json_schema": {"name": "avaliacao", "strict": True, "schema": esquema}}
        return self._fluxo("/v1/chat/completions", corpo, self._pedaco_openai, ao_andar)

    def _fluxo(self, caminho: str, corpo: dict, interpretar: Callable[[str], tuple[str, bool] | None],
               ao_andar: Andamento | None) -> str:
        conexao, resposta = self._abrir("POST", caminho, corpo)
        if resposta.status == 400 and "reasoning_effort" in corpo:  # servidor que não aceita o campo
            conexao.close()
            conexao, resposta = self._abrir("POST", caminho,
                                            {k: v for k, v in corpo.items() if k != "reasoning_effort"})
        try:
            if resposta.status != 200:
                self._recusado(resposta, caminho)
            partes: list[str] = []
            tamanho = 0
            for linha in self._linhas(resposta, caminho):
                progresso.verificar_cancelamento()  # fechar a conexão faz o servidor parar de gerar
                pedaco = interpretar(linha)
                if pedaco is None:
                    continue
                texto, fim = pedaco
                partes.append(texto)
                tamanho += len(texto)
                if tamanho > _LIMITE_CONTEUDO:
                    raise IARespostaInvalida(detalhe="resposta do modelo longa demais")
                if ao_andar is not None and texto:
                    ao_andar(tamanho)
                if fim:
                    return "".join(partes)
            raise IARespostaInvalida("A resposta do modelo veio incompleta.", "fluxo terminou sem o sinal de fim")
        finally:
            conexao.close()

    @staticmethod
    def _recusado(resposta, caminho: str):
        try:
            texto = resposta.read(2000).decode("utf-8", "replace")
        except (OSError, http.client.HTTPException):
            texto = ""
        detalhe = f"{caminho}: HTTP {resposta.status}: {texto!r:.500}"
        if resposta.status == 404:
            raise IAModeloInadequado(detalhe=detalhe)
        raise IAIndisponivel(f"O servidor de IA recusou o pedido (código {resposta.status}).", detalhe)

    @staticmethod
    def _linhas(resposta, caminho: str) -> Iterator[str]:
        total = 0
        while True:
            try:
                linha = resposta.readline(_LIMITE_LINHA + 1)
            except (OSError, http.client.HTTPException) as e:  # inclui o tempo de espera esgotado
                raise IAIndisponivel("A conexão com o servidor de IA caiu ou demorou demais.",
                                     f"{caminho}: {type(e).__name__}: {e}") from e
            if not linha:
                return
            total += len(linha)
            if len(linha) > _LIMITE_LINHA or total > _LIMITE_FLUXO:
                raise IARespostaInvalida(detalhe=f"{caminho}: resposta grande demais")
            limpa = linha.decode("utf-8", "replace").strip()
            if limpa:
                yield limpa

    @staticmethod
    def _objeto(texto: str) -> dict:
        try:
            dados = json.loads(texto)
        except (ValueError, RecursionError):
            raise IARespostaInvalida(detalhe=f"linha que não é JSON: {texto!r:.200}") from None
        if not isinstance(dados, dict):
            raise IARespostaInvalida(detalhe="linha que não é um objeto")
        if dados.get("error"):
            raise IAIndisponivel("O servidor de IA informou um erro ao gerar a resposta.",
                                 f"{str(dados['error'])!r:.500}")
        return dados

    def _pedaco_ollama(self, linha: str) -> tuple[str, bool] | None:
        dados = self._objeto(linha)
        if self._remoto(dados):  # não deveria acontecer depois da conferência; se acontecer, para aqui
            raise IAModeloRemoto(detalhe="a resposta veio de um modelo remoto")
        mensagem = dados.get("message")
        texto = mensagem.get("content") if isinstance(mensagem, dict) else None
        fim = dados.get("done") is True
        if fim and dados.get("done_reason") == "length":
            raise IARespostaInvalida("A resposta do modelo foi cortada por ser longa demais.", "done_reason length")
        return texto if isinstance(texto, str) else "", fim

    def _pedaco_openai(self, linha: str) -> tuple[str, bool] | None:
        if not linha.startswith("data:"):
            return None  # comentários e outros campos do SSE
        carga = linha[5:].strip()
        if carga == "[DONE]":
            return "", True
        dados = self._objeto(carga)
        escolhas = dados.get("choices")
        if not isinstance(escolhas, list) or not escolhas or not isinstance(escolhas[0], dict):
            return None
        delta, motivo = escolhas[0].get("delta"), escolhas[0].get("finish_reason")
        if motivo == "length":
            raise IARespostaInvalida("A resposta do modelo foi cortada por ser longa demais.", "finish_reason length")
        texto = delta.get("content") if isinstance(delta, dict) else None
        return texto if isinstance(texto, str) else "", motivo == "stop"
