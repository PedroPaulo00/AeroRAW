"""Triagem no processo de trabalho (D-44). Funções de módulo, sem Qt (D-30).

- Abre o CR2 só para LER a prévia JPEG da câmera (``abrir_raw`` sem descompactar o sensor). O CR2 não
  é alterado, e a conversão nunca usa esta prévia.
- Nada é gravado em lugar nenhum: o lote inteiro pode ser encerrado à força num cancelamento
  (``progresso.encerravel``), e o pedido termina com ``ConversaoCancelada``.
- Uma foto com problema vira um erro só dela; as outras seguem (como ``previa.itens_da_lista``).
- A interface importa este módulo para mandar as funções ao processo de trabalho. Por isso o OpenCV
  (``triagem.modelos`` e ``triagem.analise``) só é importado dentro delas, e não na interface.
"""
from __future__ import annotations

import os
import traceback

import numpy as np
import rawpy

from ..core import progresso
from ..core.errors import ErroAeroRAW, FalhaInesperada, MemoriaInsuficiente, TriagemIndisponivel
from ..core.geometry import orientar
from ..core.raw_decoder import abrir_raw
from ..triagem.resultado import MedidasTriagem

ETAPA = "triagem"


def imagem_da_camera(caminho: str):
    """Prévia JPEG do CR2, decodificada (lado maior até 2592 px) e girada como a foto deve aparecer."""
    from ..triagem.analise import decodificar_jpeg

    with abrir_raw(caminho, descompactar=False) as raw:
        flip = int(raw.sizes.flip)
        try:
            embutida = raw.extract_thumb()
        except (rawpy.LibRawNoThumbnailError, rawpy.LibRawUnsupportedThumbnailError) as e:
            raise TriagemIndisponivel(detalhe=f"{type(e).__name__} | {caminho}") from e
        if embutida.format != rawpy.ThumbFormat.JPEG:
            raise TriagemIndisponivel(detalhe=f"prévia em {embutida.format} | {caminho}")
        dados = bytes(embutida.data)
    rgb = decodificar_jpeg(dados, girar_pelo_exif=False)
    if rgb is None:
        raise TriagemIndisponivel(detalhe=f"prévia JPEG não decodificou | {caminho}")
    return np.ascontiguousarray(orientar(rgb, flip))


def analisar_foto(caminho: str) -> MedidasTriagem:
    """Uma foto só (lança o erro dela)."""
    from ..triagem import modelos as mod
    from ..triagem.analise import analisar_imagem

    return analisar_imagem(imagem_da_camera(os.path.abspath(caminho)), mod.carregar())


def analisar_fotos(caminhos: list[str]) -> list[tuple[MedidasTriagem | None, dict[str, str] | None]]:
    """Várias fotos: (medidas, None) ou (None, erro.para_dict()) para cada uma, na mesma ordem.

    Modelos ausentes ou danificados falham o pedido inteiro (``ModeloIndisponivel``): não há o que
    analisar em nenhuma foto. O progresso vai de 0 a 1 ao longo das fotos.
    """
    from ..triagem import modelos as mod
    from ..triagem.analise import analisar_imagem

    resultados: list[tuple[MedidasTriagem | None, dict[str, str] | None]] = []
    total = max(1, len(caminhos))
    progresso.verificar_cancelamento()
    with progresso.encerravel():  # só leitura e memória: encerrar no meio não deixa nada para trás
        modelos = mod.carregar()
        for i, caminho in enumerate(caminhos):
            progresso.verificar_cancelamento()
            progresso.informar(ETAPA, i / total)
            try:
                resultados.append((analisar_imagem(imagem_da_camera(os.path.abspath(caminho)), modelos), None))
            except ErroAeroRAW as e:
                resultados.append((None, e.para_dict()))
            except MemoryError:
                resultados.append((None, MemoriaInsuficiente().para_dict()))
            except Exception:  # uma foto estranha não pode derrubar o grupo inteiro
                resultados.append((None, FalhaInesperada(detalhe=traceback.format_exc()).para_dict()))
    progresso.informar(ETAPA, 1.0)
    return resultados
