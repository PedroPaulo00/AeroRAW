"""Da imagem às medidas da triagem (D-44). Roda no processo de trabalho.

Escalas, todas a partir da prévia da câmera já girada:
- 2592 px (lado maior): imagem analisada. Crete no rosto e a regra de tamanho mínimo usam esta escala.
- 1280 px: detecção dos rostos (YuNet) e recorte para a malha. Rostos maiores que isso não melhoram a
  detecção, e o recorte tirado daqui reduz pouco até 256 px (sem serrilhado, Etapa 11).
- 640 px: laplaciano da foto inteira.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import medidas as md
from .modelos import Modelos
from .resultado import METODO, MedidasTriagem, RostoMedido

LADO_ANALISE = 2592
LADO_DETECCAO = 1280
OLHOS_MINIMO = 40          # px entre os olhos, na imagem analisada: menos que isso não dá para julgar
PRESENCA_MINIMA = 0.9      # malha: abaixo disso não é rosto (lâmpada, tambor, tatuagem na Etapa 11)
MARGEM_MALHA = 1.4         # lado do recorte ÷ maior lado da caixa do YuNet (D-44)

_FLAGS_REDUCAO = {1: cv2.IMREAD_COLOR, 2: cv2.IMREAD_REDUCED_COLOR_2, 4: cv2.IMREAD_REDUCED_COLOR_4,
                  8: cv2.IMREAD_REDUCED_COLOR_8}
_MARCADORES_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def dimensoes_jpeg(dados: bytes) -> tuple[int, int] | None:
    """(largura, altura) pelo cabeçalho SOF do JPEG, sem decodificar. ``None`` se não achar.

    Os dados vêm de dentro de um arquivo de fora: o laço só anda para a frente e confere cada limite.
    """
    i, n = 2, len(dados)
    if dados[:2] != b"\xff\xd8":
        return None
    while i + 4 <= n:
        if dados[i] != 0xFF:
            return None
        marcador = dados[i + 1]
        if marcador == 0xFF:          # preenchimento entre marcadores
            i += 1
            continue
        if marcador in (0x01, 0xD8) or 0xD0 <= marcador <= 0xD7:
            i += 2
            continue
        tamanho = int.from_bytes(dados[i + 2:i + 4], "big")
        if tamanho < 2:
            return None
        if marcador in _MARCADORES_SOF and i + 9 <= n:
            altura = int.from_bytes(dados[i + 5:i + 7], "big")
            largura = int.from_bytes(dados[i + 7:i + 9], "big")
            return (largura, altura) if largura and altura else None
        if marcador == 0xDA:          # início dos dados da imagem sem ter achado o SOF
            return None
        i += 2 + tamanho
    return None


def fator_reducao(dimensoes: tuple[int, int] | None) -> int:
    """Maior redução da decodificação (1, 2, 4 ou 8) que ainda deixa o lado maior >= 2592 px.

    Decodificar já reduzido é bem mais rápido (a Etapa 11 mediu ~0,09 s contra ~0,22 s), mas reduzir
    abaixo da escala da análise perderia detalhe: prévias pequenas são decodificadas inteiras.
    """
    if dimensoes is None:
        return 1
    lado = max(dimensoes)
    return max((f for f in (1, 2, 4, 8) if lado // f >= LADO_ANALISE), default=1)


def decodificar_jpeg(dados: bytes, girar_pelo_exif: bool) -> np.ndarray | None:
    """JPEG -> RGB uint8 com o lado maior em no máximo 2592 px. ``None`` se não decodificar.

    ``girar_pelo_exif``: False para a prévia do CR2 (quem gira é o chamador, pelo ``flip`` da LibRaw,
    como a lista faz); True para um JPEG avulso (ferramenta de calibração).
    """
    fator = fator_reducao(dimensoes_jpeg(dados))
    flags = _FLAGS_REDUCAO[fator] | (0 if girar_pelo_exif else cv2.IMREAD_IGNORE_ORIENTATION)
    bgr = cv2.imdecode(np.frombuffer(dados, np.uint8), flags)
    if bgr is None or bgr.ndim != 3:
        return None
    k = LADO_ANALISE / max(bgr.shape[:2])
    if k < 1:
        bgr = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(bgr[..., ::-1])


def _rodar(rede: "cv2.dnn.Net", entrada: np.ndarray) -> dict[str, np.ndarray]:
    nomes = rede.getUnconnectedOutLayersNames()
    rede.setInput(entrada)
    return dict(zip(nomes, rede.forward(nomes)))


def _sigmoide(x: float) -> float:
    return 1.0 / (1.0 + float(np.exp(-x)))


def analisar_imagem(rgb: np.ndarray, modelos: Modelos) -> MedidasTriagem:
    """Mede rostos, olhos e nitidez de uma imagem RGB uint8 (a prévia, lado maior até 2592 px)."""
    altura, largura = rgb.shape[:2]
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    k = LADO_DETECCAO / max(altura, largura)
    pequena = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    modelos.detector.setInputSize((pequena.shape[1], pequena.shape[0]))
    _, faces = modelos.detector.detect(np.ascontiguousarray(pequena[..., ::-1]))  # o YuNet quer BGR

    rostos: list[RostoMedido] = []
    for f in () if faces is None else faces:
        caixa_p, olhos_p = f[:4], f[4:8].reshape(2, 2)          # escala de 1280
        caixa, olhos = caixa_p / k, olhos_p / k                 # escala da imagem analisada
        distancia = float(np.linalg.norm(olhos[0] - olhos[1]))
        if distancia < OLHOS_MINIMO:
            continue
        recorte, inversa = md.recorte_alinhado(pequena, caixa_p, olhos_p, MARGEM_MALHA)
        # O importador TFLite do OpenCV recebe NCHW (canais primeiro); o modelo foi treinado em RGB [0, 1].
        entrada = np.ascontiguousarray((recorte.astype(np.float32) / 255).transpose(2, 0, 1)[None])
        saida = _rodar(modelos.malha, entrada)
        presenca = _sigmoide(float(saida["Identity_1"].ravel()[0]))
        if presenca < PRESENCA_MINIMA:
            continue
        # Pontos do recorte (256 px) de volta para a imagem de 1280: é nessa escala de pixels que o
        # modelo de expressões foi conferido contra o MediaPipe oficial (ele normaliza por conta própria).
        pontos = saida["Identity"].reshape(478, 3)[:, :2] @ inversa[:, :2].T + inversa[:, 2]
        notas = _rodar(modelos.expressoes,
                       pontos[list(md.SUBCONJUNTO_EXPRESSOES)][None].astype(np.float32))
        notas = next(iter(notas.values())).ravel()
        miolo = md.miolo_do_rosto(cinza, caixa, distancia)
        faixa = md.faixa_dos_olhos(cinza, pontos / k, distancia)   # pontos levados à escala analisada
        if miolo.size == 0 or faixa.size == 0:
            continue
        x, y, w, h = (float(v) for v in caixa)
        rostos.append(RostoMedido(
            caixa=(x / largura, y / altura, w / largura, h / altura),
            olhos=round(distancia, 2),
            presenca=round(presenca, 4),
            piscar=round(float(notas[md.PISCAR_ESQUERDO] + notas[md.PISCAR_DIREITO]) / 2, 4),
            crete=round(md.crete(miolo), 4),
            crete_olhos=round(md.crete(faixa), 4),
        ))
    return MedidasTriagem(METODO, largura, altura, tuple(rostos), round(md.laplaciano_p90(cinza), 3))
