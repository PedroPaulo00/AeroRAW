"""Erros tipados do AeroRAW.

Todo erro tem:
- ``codigo``: identificador estável (usado em logs, testes e histórico);
- ``mensagem``: texto em português para o usuário;
- ``detalhe``: informação técnica para o log.

Os erros atravessam a fronteira entre processos como dicionários
(``para_dict``/``de_dict``), sem depender de *pickle* de exceções.
"""
from __future__ import annotations

import ctypes
import os
from functools import lru_cache


class ErroAeroRAW(Exception):
    codigo = "erro"
    mensagem_padrao = "Ocorreu um erro no AeroRAW."

    def __init__(self, mensagem: str | None = None, detalhe: str = "") -> None:
        self.mensagem = mensagem or self.mensagem_padrao
        self.detalhe = detalhe
        super().__init__(self.mensagem)

    def para_dict(self) -> dict[str, str]:
        return {"codigo": self.codigo, "mensagem": self.mensagem, "detalhe": self.detalhe}

    @staticmethod
    def de_dict(dados: dict[str, str]) -> "ErroAeroRAW":
        classe = _POR_CODIGO.get(dados.get("codigo", ""), FalhaInesperada)
        return classe(dados.get("mensagem"), dados.get("detalhe", ""))


class ArquivoNaoEncontrado(ErroAeroRAW):
    codigo = "arquivo_nao_encontrado"
    mensagem_padrao = "Arquivo não encontrado."


class ArquivoInacessivel(ErroAeroRAW):
    codigo = "arquivo_inacessivel"
    mensagem_padrao = "Não foi possível ler o arquivo (permissão negada, em uso ou erro de disco)."


class FormatoInvalido(ErroAeroRAW):
    codigo = "formato_invalido"
    mensagem_padrao = "O arquivo não é um Canon CR2."


class ArquivoCorrompido(ErroAeroRAW):
    codigo = "arquivo_corrompido"
    mensagem_padrao = "O arquivo CR2 está incompleto ou corrompido."


class FormatoNaoSuportado(ErroAeroRAW):
    codigo = "formato_nao_suportado"
    mensagem_padrao = "A LibRaw não reconheceu este CR2 (câmera não suportada ou arquivo danificado)."


class FalhaDecodificacao(ErroAeroRAW):
    codigo = "falha_decodificacao"
    mensagem_padrao = "A decodificação do arquivo RAW falhou."


class MemoriaInsuficiente(ErroAeroRAW):
    codigo = "memoria_insuficiente"
    mensagem_padrao = "Memória insuficiente para processar este arquivo."


class FalhaMetadados(ErroAeroRAW):
    codigo = "falha_metadados"
    mensagem_padrao = "Não foi possível ler os metadados."


class FalhaProcessoTrabalho(ErroAeroRAW):
    codigo = "falha_processo_trabalho"
    mensagem_padrao = "O processo de conversão encerrou inesperadamente ao processar o arquivo."


class TempoEsgotado(ErroAeroRAW):
    codigo = "tempo_esgotado"
    mensagem_padrao = "A operação excedeu o tempo limite e foi interrompida."


class FalhaGravacao(ErroAeroRAW):
    codigo = "falha_gravacao"
    mensagem_padrao = "Não foi possível gravar o PNG no destino (permissão negada, caminho inválido ou erro de disco)."


class EspacoInsuficiente(ErroAeroRAW):
    codigo = "espaco_insuficiente"
    mensagem_padrao = "Espaço livre insuficiente no disco de destino."


class DestinoExistente(ErroAeroRAW):
    codigo = "destino_existente"
    mensagem_padrao = "Já existe um arquivo com este nome no destino; ele foi mantido e a conversão foi pulada."


class FalhaVerificacao(ErroAeroRAW):
    codigo = "falha_verificacao"
    mensagem_padrao = "O PNG gravado não passou na verificação de integridade e foi descartado."


class ConversaoCancelada(ErroAeroRAW):
    codigo = "conversao_cancelada"
    mensagem_padrao = "Conversão cancelada. Nenhum arquivo incompleto foi deixado no destino."


class FalhaInesperada(ErroAeroRAW):
    codigo = "falha_inesperada"
    mensagem_padrao = "Erro inesperado durante o processamento."


_POR_CODIGO: dict[str, type[ErroAeroRAW]] = {c.codigo: c for c in ErroAeroRAW.__subclasses__()}

# Caminhos longos (Etapa 9). Sem o suporte a caminhos longos ligado no Windows (registro
# LongPathsEnabled + manifesto do programa), nenhum arquivo com caminho acima de 259 caracteres
# (MAX_PATH = 260 com o terminador) pode ser aberto ou criado, e o erro do sistema é enganoso:
# "arquivo não encontrado" para uma foto que existe. Medido nesta máquina (LongPathsEnabled = 0).
LIMITE_CAMINHO = 259


@lru_cache(maxsize=1)
def caminhos_longos_ativos() -> bool:
    """Pergunta ao próprio Windows se ESTE processo aceita caminhos além do limite."""
    try:
        funcao = ctypes.WinDLL("ntdll").RtlAreLongPathsEnabled  # Windows 10 1607 ou mais novo
    except (AttributeError, OSError):
        return False
    funcao.argtypes, funcao.restype = [], ctypes.c_ubyte
    return bool(funcao())


def caminho_longo_demais(caminho: object) -> bool:
    if not isinstance(caminho, (str, os.PathLike)):
        return False
    return len(os.fspath(caminho)) > LIMITE_CAMINHO and not caminhos_longos_ativos()


def traduzir_oserror(erro: OSError, caminho: object) -> ErroAeroRAW:
    """Converte erros do sistema operacional em erros do AeroRAW."""
    detalhe = f"{type(erro).__name__}: {erro} | {caminho}"
    if caminho_longo_demais(caminho):
        return ArquivoInacessivel(
            f"O caminho da foto tem {len(str(caminho))} caracteres, mais que o limite do Windows "
            f"({LIMITE_CAMINHO}). Mova a foto para uma pasta de caminho mais curto.", detalhe)
    if isinstance(erro, FileNotFoundError):
        return ArquivoNaoEncontrado(detalhe=detalhe)
    return ArquivoInacessivel(detalhe=detalhe)
