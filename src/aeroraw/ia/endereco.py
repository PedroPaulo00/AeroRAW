"""Endereço do servidor de IA: só este computador (D-46). Sem rede: apenas interpreta o texto.

A garantia não depende de interpretar bem o texto digitado: a conexão é feita SEMPRE com um dos dois
endereços de retorno escritos aqui (127.0.0.1 ou ::1), nunca com o que veio do texto. Do usuário só
se aproveita o número da porta.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from ..core.errors import IAEnderecoRecusado

PADRAO = "http://127.0.0.1:11434"  # porta padrão do Ollama

# "localhost" não é resolvido pelo sistema (o arquivo hosts poderia apontá-lo para fora)
_DESTINOS = {"localhost": ("127.0.0.1", "::1"), "127.0.0.1": ("127.0.0.1",), "::1": ("::1",)}
_CAMINHOS = ("", "/", "/v1", "/v1/")  # "/v1": como as ferramentas compatíveis com a OpenAI anunciam


@dataclass(frozen=True)
class Endereco:
    destinos: tuple[str, ...]  # endereços de retorno a tentar, em ordem
    porta: int


def interpretar(texto: object) -> Endereco:
    def recusar(motivo: str):
        return IAEnderecoRecusado(detalhe=f"{motivo}: {texto!r:.200}")

    if not isinstance(texto, str) or not texto.strip() or len(texto) > 200:
        raise recusar("vazio ou longo demais")
    limpo = texto.strip()
    if any(ord(c) <= 32 or c == "\\" for c in limpo):
        raise recusar("caracteres não permitidos")
    try:
        partes = urlsplit(limpo)
        porta = partes.port
    except ValueError:
        raise recusar("porta ou formato inválido") from None
    if partes.scheme.lower() != "http":
        raise recusar("só http")
    if "@" in partes.netloc:
        raise recusar("usuário no endereço")
    if partes.query or partes.fragment or partes.path not in _CAMINHOS:
        raise recusar("o endereço é só o servidor e a porta")
    destinos = _DESTINOS.get((partes.hostname or "").lower())
    if destinos is None:
        raise recusar("não é este computador")
    if porta == 0:
        raise recusar("porta inválida")
    return Endereco(destinos, porta or 11434)


def valido(texto: object) -> bool:
    try:
        interpretar(texto)
    except IAEnderecoRecusado:
        return False
    return True
