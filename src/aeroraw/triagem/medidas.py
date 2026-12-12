"""Contas de imagem da triagem (D-44): nitidez e recorte do rosto para a malha.

Tudo em memória, sobre a prévia da câmera (8 bits). Nada aqui toca o CR2 nem a conversão.
"""
from __future__ import annotations

import cv2
import numpy as np

LADO_MALHA = 256           # entrada da Face Mesh V2: 256×256 RGB em [0, 1]
LADO_LAPLACIANO = 640      # escala da nitidez sem rosto
OLHOS_NA_MEDIDA = 40       # distância entre os olhos (px) para a qual o rosto é levado antes de Crete
SIGMA_RUIDO = 0.8          # desfoque leve antes das medidas: tira parte do ruído de ISO alto
GRADE_LAPLACIANO = 8       # blocos 8×8

# Entrada do modelo de expressões: 146 dos 478 pontos da malha, nesta ordem (lista do MediaPipe em
# mediapipe/tasks/cc/vision/face_landmarker/face_blendshapes_graph.cc, Apache-2.0). Conferida na Etapa 12:
# com estes pontos, as 52 notas saem iguais às do MediaPipe oficial (diferença máxima 0,00001).
SUBCONJUNTO_EXPRESSOES = (
    0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65, 66, 67, 70, 78, 80,
    81, 82, 84, 87, 88, 91, 93, 95, 103, 105, 107, 109, 127, 132, 133, 136, 144, 145, 146, 148, 149, 150, 152, 153,
    154, 155, 157, 158, 159, 160, 161, 162, 163, 168, 172, 173, 176, 178, 181, 185, 191, 195, 197, 234, 246, 249, 251,
    263, 267, 269, 270, 276, 282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311, 312, 314, 317, 318,
    321, 323, 324, 332, 334, 336, 338, 356, 361, 362, 365, 373, 374, 375, 377, 378, 379, 380, 381, 382, 384, 385, 386,
    387, 388, 389, 390, 397, 398, 400, 402, 405, 409, 415, 454, 466, 468, 469, 470, 471, 472, 473, 474, 475, 476, 477,
)
PISCAR_ESQUERDO, PISCAR_DIREITO = 9, 10   # posições de eyeBlinkLeft/Right nas 52 notas (0 é "_neutral")


def crete(cinza: np.ndarray) -> float:
    """Crete, Dolmiere, Ladret e Nicolas (2007), "The blur effect": 0 = muito borrado, 1 = nítido.

    Desfoca a imagem de propósito (média de 9 px na vertical e na horizontal) e mede quanto da
    variação entre pixels vizinhos se perde. Uma imagem nítida perde muito; uma já borrada quase nada,
    porque não tem mais o que perder. Por ser uma proporção, não depende de quanta textura ou contraste
    há: pele lisa em foco e barba em foco dão valores parecidos, coisa que o laplaciano simples não faz
    (Etapa 11: pele lisa nítida mediu 14,3 no laplaciano, como um rosto borrado).
    Vale o pior dos dois eixos: o tremido numa só direção aparece em um deles.
    """
    g = cv2.GaussianBlur(cinza, (0, 0), SIGMA_RUIDO).astype(np.float32)
    borrado_max = 0.0
    for eixo, nucleo in ((0, (1, 9)), (1, (9, 1))):
        d = np.abs(np.diff(g, axis=eixo))
        db = np.abs(np.diff(cv2.blur(g, nucleo), axis=eixo))
        total = float(d.sum())
        perdido = float(np.maximum(0, d - db).sum())
        borrado_max = max(borrado_max, (total - perdido) / total if total else 1.0)
    return 1 - borrado_max


def laplaciano_p90(cinza: np.ndarray) -> float:
    """Nitidez da foto inteira (quando não há rosto): variância do laplaciano em blocos 8×8 a 640 px.

    O percentil 90 dos blocos olha para a parte MAIS nítida da foto: um fundo desfocado de propósito
    (céu, bokeh) não puxa a nota para baixo, desde que algo na foto esteja em foco.
    """
    k = LADO_LAPLACIANO / max(cinza.shape)
    g = cv2.resize(cinza, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else cinza
    lap = cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), SIGMA_RUIDO).astype(np.float32), cv2.CV_32F)
    h, w = lap.shape
    n = GRADE_LAPLACIANO
    variancias = [float(lap[a * h // n:(a + 1) * h // n, b * w // n:(b + 1) * w // n].var())
                  for a in range(n) for b in range(n)]
    return float(np.percentile(variancias, 90))


def recorte_alinhado(rgb: np.ndarray, caixa: np.ndarray, olhos: np.ndarray,
                     margem: float) -> tuple[np.ndarray, np.ndarray]:
    """Quadrado em volta do rosto, girado para os olhos ficarem na horizontal (como a malha espera).

    ``caixa`` (x, y, w, h) e ``olhos`` ((x1, y1), (x2, y2)) vêm do YuNet. O lado do quadrado é
    ``margem`` × o maior lado da caixa. Devolve o recorte 256×256 e a matriz 2×3 que leva um ponto do
    recorte de volta para a imagem.
    A ficha da malha pede o rosto com 25% de margem de cada lado; a caixa do YuNet já é folgada, e a
    Etapa 11 mediu que 1,4 funciona e 1,5 já faz a malha perder rostos (D-44).
    """
    x, y, w, h = (float(v) for v in caixa)
    cx, cy = x + w / 2, y + h / 2
    lado = max(w, h) * margem
    (ax, ay), (bx, by) = olhos
    angulo = float(np.degrees(np.arctan2(by - ay, bx - ax)))
    m = cv2.getRotationMatrix2D((cx, cy), angulo, LADO_MALHA / lado)
    m[:, 2] += (LADO_MALHA / 2 - cx, LADO_MALHA / 2 - cy)
    # INTER_LINEAR: o warpAffine não tem redução com média (INTER_AREA vira bilinear aqui). Por isso o
    # recorte sai da imagem de 1280 px, onde a redução até 256 é pequena (D-44).
    recorte = cv2.warpAffine(rgb, m, (LADO_MALHA, LADO_MALHA), flags=cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_CONSTANT)
    return recorte, cv2.invertAffineTransform(m)


# Pontos da malha em volta dos olhos e das sobrancelhas (numeração do MediaPipe): cantos, pálpebras e
# sobrancelhas dos dois lados. A faixa entre eles é onde quem fotografa põe o foco num retrato.
PONTOS_FAIXA_OLHOS = (33, 133, 159, 145, 263, 362, 386, 374, 70, 105, 46, 300, 334, 276)


def faixa_dos_olhos(cinza: np.ndarray, pontos: np.ndarray, olhos_px: float) -> np.ndarray:
    """Faixa dos olhos e sobrancelhas (pelos pontos da malha, na escala de ``cinza``), a 40 px entre os olhos.

    Segunda medida de nitidez do rosto (Etapa 12). O miolo do rosto inteiro, reduzido à escala fixa,
    deixou passar como nítido um rosto GRANDE e tremido (229 px entre os olhos: a redução de ~6× apaga
    um tremido de poucos pixels, e as bochechas lisas pesam na proporção). Os olhos têm os detalhes mais
    finos do rosto (cílios, íris) e denunciam o tremido mesmo depois da redução.
    """
    q = pontos[list(PONTOS_FAIXA_OLHOS)]
    (x0, y0), (x1, y1) = q.min(axis=0), q.max(axis=0)
    folga_x, folga_y = 0.1 * (x1 - x0), 0.25 * (y1 - y0)
    alto, largo = cinza.shape
    faixa = cinza[max(0, int(y0 - folga_y)):min(alto, int(y1 + folga_y)),
                  max(0, int(x0 - folga_x)):min(largo, int(x1 + folga_x))]
    if faixa.size == 0:
        return faixa
    k = OLHOS_NA_MEDIDA / olhos_px
    return cv2.resize(faixa, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)


def miolo_do_rosto(cinza: np.ndarray, caixa: np.ndarray, olhos_px: float) -> np.ndarray:
    """Centro do rosto (sem cabelo nem fundo), levado à escala de 40 px entre os olhos.

    A escala fixa é o que permite um limite único de Crete para rostos grandes e pequenos: sem ela,
    um rosto grande parece mais "liso" (menos variação por pixel) que um pequeno igualmente nítido.
    """
    x, y, w, h = (float(v) for v in caixa)
    alto, largo = cinza.shape
    y0, y1 = max(0, int(y + 0.2 * h)), min(alto, int(y + 0.85 * h))
    x0, x1 = max(0, int(x + 0.15 * w)), min(largo, int(x + 0.85 * w))
    miolo = cinza[y0:y1, x0:x1]
    if miolo.size == 0:
        return miolo
    k = OLHOS_NA_MEDIDA / olhos_px
    return cv2.resize(miolo, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
