"""Etapa 11 — protótipo da triagem completa (regras propostas em D-44), com acerto, tempo e memória.

Uso: python -I -X utf8 s40_triagem_prototipo.py PASTA_MODELOS ROTULOS.json PASTA_FOTOS [PASTA_FOTOS...]

ROTULOS.json: {"NOME_SEM_EXTENSAO": {"nitida": true|false|null, "olhos": "abertos"|"fechados"|null}}
(null = sem rótulo seguro; foto ausente = não rotulada). Os rótulos ficam FORA do projeto.

Por foto:
1. Prévia da câmera girada, no máximo 2592 px (decodificação reduzida pela metade do JPEG).
2. Rostos: YuNet a 1280 px; Face Mesh V2 em cada um (recorte da imagem de 1280 px, lado = 1,4 × a
   caixa do YuNet); só contam rostos confirmados pela malha (presença >= 0,9) e com olhos a >= 40 px
   na prévia de 2592 (rostos menores não dão para julgar).
   Rostos "relevantes" = o maior e os que têm pelo menos 60% do tamanho dele.
3. Nitidez: com rosto relevante, a medida de Crete et al. (2007) no miolo do maior rosto, numa escala
   fixa (40 px entre os olhos); sem rosto, variância do laplaciano por blocos 8×8 a 640 px (percentil 90).
4. Olhos fechados: média de eyeBlinkLeft/Right (modelo de expressões do MediaPipe) em cada rosto
   relevante; a foto é marcada se QUALQUER rosto relevante passar do limite. Sem rosto: "N/A".
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from aeroraw.jobs.previa import previa_camera  # noqa: E402
from s38_rostos_olhos import SUBCONJUNTO_EXPRESSOES, recorte_alinhado  # noqa: E402

LADO_PREVIA, LADO_DETECCAO, LADO_IMAGEM = 2592, 1280, 640
OLHOS_MEDIDA = 40
PRESENCA_MINIMA = 0.9
# Lado do recorte da malha ÷ maior lado da caixa do YuNet. A caixa do YuNet já é folgada; com 1,5 o
# rosto ficava pequeno no recorte e a presença oscilava (IMG_6773 a 1280 px: 1,3→1,00, 1,4→1,00,
# 1,5→0,55, 1,7→0,30, 2,0→0,00). Ajustável por S40_MARGEM só para a varredura deste protótipo.
MARGEM_MALHA = float(__import__("os").environ.get("S40_MARGEM", "1.4"))
# Segunda passada da malha (recorte refeito a partir dos pontos, como o rastreamento do MediaPipe):
# testada e RECUSADA. Não estabilizou a nota de piscar (IMG_8773 com margem 1,3/1,4/1,5: 0,239/0,264/
# 0,224, perto do limite como sem ela) e fez a malha perder rostos (IMG_6823, IMG_8793). Fica desligada.
REFINAR = __import__("os").environ.get("S40_REFINAR", "0") == "1"
PROPORCAO_RELEVANTE = 0.6
# limites "Média" (as outras sensibilidades deslocam estes valores)
CRETE_ROSTO = 0.345          # abaixo: rosto borrado
LAPLACIANO_IMAGEM = 40.0     # abaixo: imagem borrada (sem rosto)
PISCAR = 0.25                # acima: olhos fechados


def crete(cinza: np.ndarray) -> float:
    """Crete, Dolmiere, Ladret e Nicolas (2007), "The blur effect": 0 = muito borrado, 1 = nítido.

    Desfoca de propósito na vertical e na horizontal e mede quanto da variação entre vizinhos se
    perde. Imagem nítida perde muito; imagem já borrada quase nada. Não depende de quanta textura
    há (pele lisa e barba dão valores parecidos quando ambas estão em foco).
    """
    g = cv2.GaussianBlur(cinza, (0, 0), 0.8).astype(np.float32)  # tira parte do ruído de ISO alto
    resultado = 0.0
    for eixo, nucleo in ((0, (1, 9)), (1, (9, 1))):
        d = np.abs(np.diff(g, axis=eixo))
        db = np.abs(np.diff(cv2.blur(g, nucleo), axis=eixo))
        total = float(d.sum())
        perdido = float(np.maximum(0, d - db).sum())
        resultado = max(resultado, (total - perdido) / total if total else 1.0)
    return 1 - resultado


def laplaciano_p90(cinza: np.ndarray) -> float:
    k = LADO_IMAGEM / max(cinza.shape)
    g = cv2.resize(cinza, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    lap = cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), 0.8).astype(np.float32), cv2.CV_32F)
    h, w = lap.shape
    return float(np.percentile([lap[a * h // 8:(a + 1) * h // 8, b * w // 8:(b + 1) * w // 8].var()
                                for a in range(8) for b in range(8)], 90))


class Triagem:
    def __init__(self, modelos: Path) -> None:
        self.detector = cv2.FaceDetectorYN.create(str(modelos / "face_detection_yunet_2023mar.onnx"), "",
                                                  (320, 320), 0.6, 0.3, 5000)
        self.malha = cv2.dnn.readNetFromONNX(str(modelos / "face_landmarks.onnx"))
        self.expressoes = cv2.dnn.readNetFromONNX(str(modelos / "face_blendshapes.onnx"))

    def foto(self, caminho: Path) -> dict:
        if caminho.suffix.upper() == ".CR2":
            tela = previa_camera(str(caminho), LADO_PREVIA)
            rgb = np.frombuffer(tela.dados, np.uint8).reshape(tela.altura, tela.largura, 3)
        else:
            rgb = cv2.imdecode(np.fromfile(str(caminho), np.uint8), cv2.IMREAD_REDUCED_COLOR_2)[..., ::-1]
        rgb = np.ascontiguousarray(rgb)
        cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        k = LADO_DETECCAO / max(rgb.shape[:2])
        pequena = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        self.detector.setInputSize((pequena.shape[1], pequena.shape[0]))
        _, faces = self.detector.detect(np.ascontiguousarray(pequena[..., ::-1]))
        rostos = []
        for f in [] if faces is None else faces:
            caixa, olhos = f[:4] / k, f[4:8].reshape(2, 2) / k  # de volta à escala da prévia
            distancia = float(np.linalg.norm(olhos[0] - olhos[1]))
            if distancia < OLHOS_MEDIDA:
                continue
            # Os modelos de rosto recebem o recorte da imagem de 1280 px: o warpAffine não tem filtro de
            # redução, e recortar da prévia grande (redução de 2× ou mais) deixava serrilhado que fazia a
            # malha perder rostos e mudava as notas de piscar (medido na primeira versão deste protótipo).
            recorte, inversa = recorte_alinhado(pequena, f[:4], f[4:8].reshape(2, 2), MARGEM_MALHA)
            self.malha.setInput(recorte[None].astype(np.float32) / 255)
            pts, presenca, _ = self.malha.forward(self.malha.getUnconnectedOutLayersNames())
            if 1 / (1 + np.exp(-float(presenca.ravel()[0]))) < PRESENCA_MINIMA:
                continue
            pts = pts.reshape(478, 3)[:, :2] @ inversa[:, :2].T + inversa[:, 2]
            if REFINAR:
                # Segunda passada, como o rastreamento do MediaPipe: o recorte sai dos próprios pontos
                # (caixa dos 478 pontos, quadrado, ×1,5, girado pelos cantos externos 33 e 263), e
                # não da caixa do YuNet, cuja folga varia de rosto para rosto.
                mn, mx = pts.min(axis=0), pts.max(axis=0)
                caixa_pts = np.array([mn[0], mn[1], mx[0] - mn[0], mx[1] - mn[1]])
                recorte, inversa = recorte_alinhado(pequena, caixa_pts, pts[[33, 263]], 1.5)
                self.malha.setInput(recorte[None].astype(np.float32) / 255)
                pts, presenca, _ = self.malha.forward(self.malha.getUnconnectedOutLayersNames())
                if 1 / (1 + np.exp(-float(presenca.ravel()[0]))) < PRESENCA_MINIMA:
                    continue
                pts = pts.reshape(478, 3)[:, :2] @ inversa[:, :2].T + inversa[:, 2]
            self.expressoes.setInput(pts[list(SUBCONJUNTO_EXPRESSOES)][None].astype(np.float32))
            notas = self.expressoes.forward().ravel()
            x, y, w, h = caixa
            miolo = cinza[max(0, int(y + .2 * h)):int(y + .85 * h), max(0, int(x + .15 * w)):int(x + .85 * w)]
            miolo = cv2.resize(miolo, None, fx=OLHOS_MEDIDA / distancia, fy=OLHOS_MEDIDA / distancia,
                               interpolation=cv2.INTER_AREA)
            rostos.append({"olhos_px": round(distancia), "piscar": round(float(notas[9] + notas[10]) / 2, 3),
                           "crete": round(crete(miolo), 3)})
        maior = max((r["olhos_px"] for r in rostos), default=0)
        relevantes = [r for r in rostos if r["olhos_px"] >= PROPORCAO_RELEVANTE * maior]
        if relevantes:
            principal = max(relevantes, key=lambda r: r["olhos_px"])
            nitidez, nitida = principal["crete"], principal["crete"] >= CRETE_ROSTO
            fonte = "rosto"
        else:
            nitidez = laplaciano_p90(cinza)
            nitida, fonte = nitidez >= LAPLACIANO_IMAGEM, "imagem"
        olhos = ("N/A" if not relevantes else
                 "fechados" if any(r["piscar"] >= PISCAR for r in relevantes) else "abertos")
        return {"nitida": nitida, "nitidez": round(nitidez, 3), "fonte": fonte, "olhos": olhos,
                "rostos_relevantes": relevantes}


def main() -> None:
    modelos, rotulos = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    fotos = [p for pasta in sys.argv[3:] for p in sorted(Path(pasta).iterdir()) if p.suffix.upper() in (".CR2", ".JPG")]
    processo = psutil.Process()
    antes = processo.memory_info().rss
    t = Triagem(modelos)
    tempos, acertos = [], {"nitidez": [0, 0], "olhos": [0, 0]}
    pico = 0
    for rodada in range(2):  # a primeira inclui a partida dos modelos; vale a segunda
        tempos.clear()
        for p in fotos:
            t0 = time.perf_counter()
            r = t.foto(p)
            tempos.append(time.perf_counter() - t0)
            pico = max(pico, processo.memory_info().rss)
            if rodada == 0:
                continue
            rot = rotulos.get(p.stem, {})
            marca = []
            if rot.get("nitida") is not None:
                ok = rot["nitida"] == r["nitida"]
                acertos["nitidez"][0] += ok
                acertos["nitidez"][1] += 1
                marca.append("nit ok" if ok else "NIT ERRO")
            if rot.get("olhos") is not None and r["olhos"] != "N/A":
                ok = rot["olhos"] == r["olhos"]
                acertos["olhos"][0] += ok
                acertos["olhos"][1] += 1
                marca.append("olh ok" if ok else "OLH ERRO")
            elif rot.get("olhos") is not None:
                marca.append("olh sem rosto")
            print(f"{p.stem[:20]:21} {'nítida ' if r['nitida'] else 'BORRADA'} ({r['fonte']} {r['nitidez']:.3f}) "
                  f"olhos {r['olhos']:8} {[x['piscar'] for x in r['rostos_relevantes']]}  {' '.join(marca)}")
    print(f"\nnitidez: {acertos['nitidez'][0]} de {acertos['nitidez'][1]} | olhos: {acertos['olhos'][0]} de "
          f"{acertos['olhos'][1]}")
    print(f"tempo por foto: mediana {np.median(tempos):.3f} s, máximo {max(tempos):.3f} s, {len(fotos)} fotos")
    print(f"memória: {antes / 2**20:.0f} MB antes dos modelos, pico {pico / 2**20:.0f} MB")


if __name__ == "__main__":
    main()
