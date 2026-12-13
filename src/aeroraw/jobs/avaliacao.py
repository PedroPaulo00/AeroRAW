"""Avaliação por IA no processo de trabalho (D-46). Funções de módulo, sem Qt (D-30).

- Desligada (``OpcoesIA.ativada`` falso), nada acontece: nem a foto é lida, nem há conexão.
- O que vai para o servidor local é a prévia JPEG da câmera reduzida e recodificada, SEM os metadados.
  O CR2 não é alterado e a conversão não muda.
- A geração pode levar minutos: fica num trecho encerrável, e o cancelamento encerra o processo na
  hora (a conexão fecha junto, e o servidor para de gerar). O resultado só é gravado depois dele.
- A interface importa este módulo para mandar as funções ao processo de trabalho: o OpenCV e o cliente
  de rede só são importados dentro delas.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime

from ..core import progresso
from ..core.errors import ErroAeroRAW, IADesativada, TriagemIndisponivel
from ..core.hashing import sha256_arquivo
from ..ia import armazenamento, endereco, prompt, resultado
from ..ia.resultado import Avaliacao

log = logging.getLogger("aeroraw.ia")

ETAPA = "ia"
LADO_MAXIMO = 1024        # da imagem enviada: menos memória e tempo no modelo local
_QUALIDADE_JPEG = 90
LIMITE_COMPARACAO = 30    # avaliações resumidas num pedido de comparação (cabem no contexto)


@dataclass(frozen=True)
class OpcoesIA:
    ativada: bool = False
    endereco: str = endereco.PADRAO
    modelo: str = ""
    finalidade: str = ""


def _servidor(opcoes: OpcoesIA):
    if not opcoes.ativada:
        raise IADesativada()
    destino = endereco.interpretar(opcoes.endereco)
    from ..ia.cliente import Servidor

    return Servidor(destino)


def listar_modelos(opcoes: OpcoesIA) -> dict:
    """``{"servidor": "ollama"|"openai", "modelos": [ModeloIA, ...]}``."""
    servidor = _servidor(opcoes)
    with progresso.encerravel():
        modelos = servidor.listar()
    return {"servidor": servidor.tipo, "modelos": modelos}


def imagem_para_avaliar(caminho: str) -> bytes:
    """A prévia da câmera, girada, com lado maior de ``LADO_MAXIMO``, em JPEG novo (sem EXIF)."""
    import cv2

    from .triagem import imagem_da_camera

    try:
        rgb = imagem_da_camera(caminho)
    except TriagemIndisponivel as e:
        raise TriagemIndisponivel("Esta foto não tem a prévia da câmera que a avaliação usa.", e.detalhe) from e
    altura, largura = rgb.shape[:2]
    escala = LADO_MAXIMO / max(altura, largura)
    if escala < 1:
        rgb = cv2.resize(rgb, (round(largura * escala), round(altura * escala)), interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, _QUALIDADE_JPEG])
    if not ok:
        raise TriagemIndisponivel("Não foi possível preparar a imagem desta foto.", "imencode falhou")
    return jpeg.tobytes()


@dataclass(frozen=True)
class FotoAvaliada:
    """O que a janela recebe: a avaliação e, se o disco recusou guardá-la, o motivo (vazio quando guardou).

    Só o processo da janela escreve no registro (``logging_setup``): o motivo precisa voltar por aqui.
    """
    avaliacao: Avaliacao
    nao_guardada: str = ""


def avaliar_foto(caminho: str, opcoes: OpcoesIA, salvar: bool = True) -> Avaliacao:
    """A avaliação de uma foto. Para a linha de comando e os testes; a janela usa ``avaliar_e_guardar``."""
    feita = avaliar_e_guardar(caminho, opcoes, salvar)
    if feita.nao_guardada:
        log.warning("Avaliação não guardada (%s): %s", feita.nao_guardada, os.path.basename(caminho))
    return feita.avaliacao


def avaliar_e_guardar(caminho: str, opcoes: OpcoesIA, salvar: bool = True) -> FotoAvaliada:
    servidor = _servidor(opcoes)  # desligada ou endereço de fora: para antes de abrir a foto
    caminho = os.path.abspath(caminho)
    progresso.verificar_cancelamento()
    progresso.informar(ETAPA, 0.0)
    with progresso.encerravel():  # leituras, memória e a conversa: nada é gravado aqui dentro
        imagem = imagem_para_avaliar(caminho)
        sha = sha256_arquivo(caminho)
        progresso.informar(ETAPA, 0.1)
        resposta = servidor.conversar(
            opcoes.modelo, prompt.PROMPT_SISTEMA, prompt.pedido_da_foto(opcoes.finalidade, LADO_MAXIMO), imagem,
            prompt.ESQUEMA,
            # o tamanho final não é conhecido: o andamento é uma aproximação (resposta típica de ~3000 letras)
            ao_andar=lambda n: progresso.informar(ETAPA, 0.2 + 0.75 * min(1.0, n / 3000)))
    avaliacao = resultado.interpretar(resposta, modelo=opcoes.modelo,
                                      finalidade=prompt.limpar_finalidade(opcoes.finalidade),
                                      data=datetime.now().isoformat(timespec="seconds"))
    nao_guardada = ""
    if salvar:
        try:
            armazenamento.salvar(sha, os.path.basename(caminho), avaliacao)
        except OSError as e:  # disco cheio, sem permissão: a avaliação de minutos não se perde por isso (D-48)
            nao_guardada = f"{type(e).__name__}: {e}"
    progresso.informar(ETAPA, 1.0)
    return FotoAvaliada(avaliacao, nao_guardada)


def avaliacoes_salvas(caminhos: list[str]) -> list[Avaliacao | None]:
    """A avaliação guardada de cada foto (pelo SHA-256), na mesma ordem. Não usa a rede."""
    respostas: list[Avaliacao | None] = []
    with progresso.encerravel():
        for i, caminho in enumerate(caminhos):
            progresso.verificar_cancelamento()
            progresso.informar(ETAPA, i / max(1, len(caminhos)))
            try:
                respostas.append(armazenamento.carregar(sha256_arquivo(os.path.abspath(caminho))))
            except ErroAeroRAW:  # foto sumiu ou não pode ser lida
                respostas.append(None)
    return respostas


def ordem_da_comparacao(avaliacoes: list[tuple[str, Avaliacao]]) -> list[tuple[str, Avaliacao]]:
    """As fotos que entram na comparação, na ordem e com os números que o modelo recebe."""
    return resultado.ordenar(avaliacoes)[:LIMITE_COMPARACAO]


def comparar_avaliacoes(avaliacoes: list[tuple[str, Avaliacao]], opcoes: OpcoesIA) -> str:
    """Texto comparando as fotos já avaliadas (só texto: nenhuma imagem é enviada).

    O ranking pela nota é do programa (``resultado.ordenar``); aqui entram as melhores, se forem muitas.
    """
    servidor = _servidor(opcoes)
    linhas = []
    for posicao, (nome, a) in enumerate(ordem_da_comparacao(avaliacoes), 1):
        notas = ", ".join(f"{c.nome} {c.nota}" for c in a.criterios if c.nota is not None)
        linhas.append(f"{posicao}. {nome} — {a.genero}, {a.assunto}. Nota geral {a.nota_geral} ({notas}). "
                      f"Forte: {a.ponto_forte} Limita: {a.limitacao}"[:700])
    finalidade = prompt.limpar_finalidade(opcoes.finalidade)
    pedido = "\n".join((prompt.PEDIDO_DA_COMPARACAO,
                        f"Finalidade informada: {finalidade}" if finalidade else "Não informei uma finalidade.",
                        "", *linhas))
    with progresso.encerravel():
        texto = servidor.conversar(opcoes.modelo, prompt.PROMPT_SISTEMA, pedido)
    return resultado.texto_longo(texto)
