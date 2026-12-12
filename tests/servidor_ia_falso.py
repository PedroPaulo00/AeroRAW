"""Servidor de IA de mentira, em 127.0.0.1, para os testes (D-46).

Imita o que a documentação do Ollama e da API da OpenAI descrevem. NÃO substitui um teste com um
servidor de verdade: só confere o que o AeroRAW envia e como reage ao que recebe.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from aeroraw.ia.prompt import CRITERIOS


def resposta_valida(notas=(8, 7, 9, 6, 7, 8), **mudancas) -> dict:
    dados = {
        "genero": "retrato", "assunto": "pessoa em pé", "intencao": "apresentar a pessoa",
        "finalidade_presumida": "avaliação geral",
        "criterios": {chave: {"nota": n, "justificativa": f"Observação sobre {nome.lower()}."}
                      for (chave, nome, _), n in zip(CRITERIOS, notas)},
        "ponto_forte": "O olhar.", "limitacao": "O fundo claro.", "melhoria": "Mudar o ângulo.",
        "confianca": {"nivel": "média", "explicacao": "Imagem reduzida."},
    }
    dados.update(mudancas)
    return dados


class ServidorFalso:
    """``tipo``: "ollama", "openai" ou "nenhum". Os atributos podem ser trocados a qualquer momento."""

    def __init__(self, tipo: str = "ollama") -> None:
        self.tipo = tipo
        # nome -> campos extras de /api/tags e capacidades de /api/show
        self.modelos: dict[str, dict] = {"visao:7b": {"capabilities": ["completion", "vision"]},
                                         "texto:3b": {"capabilities": ["completion"]}}
        self.texto = json.dumps(resposta_valida(), ensure_ascii=False)  # o que o "modelo" responde
        self.pedacos = 4
        self.codigo_da_conversa = 200
        self.campo_recusado: str | None = None  # responde 400 se o pedido de conversa tiver este campo
        self.linhas_cruas: list[str] | None = None  # no lugar da resposta montada
        self.travar_depois_de: int | None = None    # envia N pedaços e para (para o cancelamento)
        self.show_extra: dict = {}
        self.redirecionar_para: str | None = None
        self.pedidos: list[tuple[str, str, dict | None, dict]] = []  # método, caminho, corpo, cabeçalhos
        self.desconectou = threading.Event()
        self.travado = threading.Event()
        falso = self

        class Manipulador(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _mandar(self, codigo: int, objeto=None, cabecalhos=()):
                corpo = b"" if objeto is None else json.dumps(objeto).encode()
                self.send_response(codigo)
                for nome, valor in cabecalhos:
                    self.send_header(nome, valor)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):  # noqa: N802
                falso.pedidos.append(("GET", self.path, None, dict(self.headers)))
                if falso.redirecionar_para:
                    return self._mandar(302, cabecalhos=[("Location", falso.redirecionar_para)])
                if self.path == "/api/tags" and falso.tipo == "ollama":
                    return self._mandar(200, {"models": [
                        {"name": n, **{k: v for k, v in m.items() if k != "capabilities"}}
                        for n, m in falso.modelos.items()]})
                if self.path == "/api/tags" and falso.tipo == "openai":
                    return self._mandar(200, {"error": "Unexpected endpoint or method. Returning 200 anyway"})
                if self.path == "/v1/models" and falso.tipo in ("openai", "ollama"):
                    return self._mandar(200, {"data": [{"id": n} for n in falso.modelos]})
                return self._mandar(404, {"error": "not found"})

            def do_POST(self):  # noqa: N802
                corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                falso.pedidos.append(("POST", self.path, corpo, dict(self.headers)))
                if self.path == "/api/show":
                    modelo = falso.modelos.get(corpo["model"])
                    if modelo is None:
                        return self._mandar(404, {"error": "model not found"})
                    return self._mandar(200, {"capabilities": modelo.get("capabilities", []), **falso.show_extra})
                if falso.campo_recusado and falso.campo_recusado in corpo:
                    return self._mandar(400, {"error": "campo desconhecido"})
                if falso.codigo_da_conversa != 200:
                    return self._mandar(falso.codigo_da_conversa, {"error": "falhou de propósito"})
                self.send_response(200)
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    for i, linha in enumerate(falso.linhas(self.path)):
                        if falso.travar_depois_de is not None and i == falso.travar_depois_de:
                            falso.travado.set()
                            for _ in range(600):  # até o cliente sumir (60 s no máximo)
                                time.sleep(0.1)
                                # linha válida e sem texto (o cliente confere o cancelamento a cada linha)
                                self.wfile.write(b'{"message": {"content": ""}, "done": false}\n'
                                                 if self.path == "/api/chat" else b": espera\n")
                                self.wfile.flush()
                        self.wfile.write(linha.encode() + b"\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionError):
                    falso.desconectou.set()

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
        self._http.daemon_threads = True
        self.porta = self._http.server_address[1]
        self.endereco = f"http://127.0.0.1:{self.porta}"
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def linhas(self, caminho: str) -> list[str]:
        if self.linhas_cruas is not None:
            return self.linhas_cruas
        passo = max(1, -(-len(self.texto) // self.pedacos))
        partes = [self.texto[i:i + passo] for i in range(0, len(self.texto), passo)]
        if caminho == "/api/chat":
            linhas = [json.dumps({"message": {"role": "assistant", "content": p}, "done": False}) for p in partes]
            return linhas + [json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"})]
        linhas = ["data: " + json.dumps({"choices": [{"delta": {"content": p}, "finish_reason": None}]})
                  for p in partes]
        return linhas + ["data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}), "data: [DONE]"]

    def conversas(self) -> list[dict]:
        return [c for m, p, c, _ in self.pedidos if p in ("/api/chat", "/v1/chat/completions")]

    def fechar(self) -> None:
        self._http.shutdown()
        self._http.server_close()
