"""Etapa 11 — viabilidade: rostos (YuNet) e abertura dos olhos (pontos do MediaPipe Face Mesh V2).

Uso: python -I -X utf8 s38_rostos_olhos.py PASTA_MODELOS PASTA_FOTOS PASTA_SAIDA [LADO]
- PASTA_MODELOS: face_detection_yunet_2023mar.onnx e face_landmarks.onnx
- Fonte: a prévia JPEG da câmera, já girada (jobs/previa), como a triagem fará.
- PASTA_MODELOS também deve ter face_blendshapes.onnx (as 52 expressões do MediaPipe; daqui saem
  eyeBlinkLeft/Right, eyeLookDown e eyeSquint, que distinguem olho fechado melhor que o EAR).
- Grava em PASTA_SAIDA uma imagem por rosto com os pontos, o EAR e as expressões, para conferência
  visual, e ``rostos.json`` com as medidas. Nada é gravado junto das fotos.

EAR (eye aspect ratio, Soukupová e Čech, 2016): soma das duas aberturas verticais da pálpebra
dividida por duas vezes a largura do olho. Olho aberto fica em torno de 0,25–0,35; fechado, perto de 0.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from aeroraw.jobs.previa import previa_camera  # noqa: E402

# Índices do Face Mesh (mesma numeração do MediaPipe): canto, pálpebra de cima ×2, canto, de baixo ×2
OLHO_DIREITO_DA_PESSOA = (33, 160, 158, 133, 153, 144)
OLHO_ESQUERDO_DA_PESSOA = (362, 385, 387, 263, 373, 380)
LADO_MALHA = 256

# Entrada do modelo de expressões (face_blendshapes): 146 dos 478 pontos, na ordem do MediaPipe
# (mediapipe/tasks/cc/vision/face_landmarker/face_blendshapes_graph.cc, Apache 2.0)
SUBCONJUNTO_EXPRESSOES = (
    0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65, 66, 67, 70, 78, 80,
    81, 82, 84, 87, 88, 91, 93, 95, 103, 105, 107, 109, 127, 132, 133, 136, 144, 145, 146, 148, 149, 150, 152, 153,
    154, 155, 157, 158, 159, 160, 161, 162, 163, 168, 172, 173, 176, 178, 181, 185, 191, 195, 197, 234, 246, 249, 251,
    263, 267, 269, 270, 276, 282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311, 312, 314, 317, 318,
    321, 323, 324, 332, 334, 336, 338, 356, 361, 362, 365, 373, 374, 375, 377, 378, 379, 380, 381, 382, 384, 385, 386,
    387, 388, 389, 390, 397, 398, 400, 402, 405, 409, 415, 454, 466, 468, 469, 470, 471, 472, 473, 474, 475, 476, 477,
)
# Posição de cada expressão na saída de 52 (ordem do MediaPipe; 0 é "_neutral")
EXPRESSOES = {"piscar_e": 9, "piscar_d": 10, "baixo_e": 11, "baixo_d": 12, "apertar_e": 19, "apertar_d": 20}


def ear(pontos: np.ndarray, idx: tuple[int, ...]) -> float:
    p1, p2, p3, p4, p5, p6 = (pontos[i, :2] for i in idx)
    largura = np.linalg.norm(p1 - p4)
    return float((np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)) / (2 * largura)) if largura else 0.0


def recorte_alinhado(rgb: np.ndarray, caixa: np.ndarray, olhos: np.ndarray,
                     margem: float = 1.5) -> tuple[np.ndarray, np.ndarray]:
    """Quadrado em volta do rosto, girado para os olhos ficarem na horizontal (como o MediaPipe espera).

    ``margem``: lado do quadrado ÷ maior lado da caixa do YuNet. O s40 mediu que 1,5 é folgado demais
    (a malha perdia o rosto da IMG_6773 a 1280 px: presença 0,55) e usa 1,4.
    Devolve o recorte 256×256 e a matriz que leva do recorte para a imagem.
    """
    x, y, w, h = caixa
    cx, cy = x + w / 2, y + h / 2
    lado = max(w, h) * margem
    (ax, ay), (bx, by) = olhos
    angulo = np.degrees(np.arctan2(by - ay, bx - ax))
    m = cv2.getRotationMatrix2D((cx, cy), angulo, LADO_MALHA / lado)
    m[:, 2] += (LADO_MALHA / 2 - cx, LADO_MALHA / 2 - cy)
    recorte = cv2.warpAffine(rgb, m, (LADO_MALHA, LADO_MALHA), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT)
    return recorte, cv2.invertAffineTransform(m)


def main() -> None:
    modelos, fotos, saida = (Path(a) for a in sys.argv[1:4])
    lado = int(sys.argv[4]) if len(sys.argv) > 4 else 1280
    saida.mkdir(parents=True, exist_ok=True)
    detector = cv2.FaceDetectorYN.create(str(modelos / "face_detection_yunet_2023mar.onnx"), "", (320, 320),
                                         0.6, 0.3, 5000)
    malha = cv2.dnn.readNetFromONNX(str(modelos / "face_landmarks.onnx"))
    expressoes = cv2.dnn.readNetFromONNX(str(modelos / "face_blendshapes.onnx"))
    resultados = []
    for foto in sorted(p for p in fotos.iterdir() if p.suffix.upper() in (".CR2", ".JPG")):
        t0 = time.perf_counter()
        if foto.suffix.upper() == ".CR2":
            tela = previa_camera(str(foto), lado)
            rgb = np.frombuffer(tela.dados, np.uint8).reshape(tela.altura, tela.largura, 3)
        else:  # JPG: o OpenCV já aplica a orientação do EXIF
            bgr = cv2.imdecode(np.fromfile(str(foto), np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
            k = lado / max(bgr.shape[:2])
            rgb = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)[..., ::-1]
        t1 = time.perf_counter()
        bgr = np.ascontiguousarray(rgb[..., ::-1])
        detector.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, faces = detector.detect(bgr)
        t2 = time.perf_counter()
        rostos = []
        for i, f in enumerate([] if faces is None else faces):
            caixa, pontos5, confianca = f[:4], f[4:14].reshape(5, 2), float(f[14])
            olhos = pontos5[:2]  # olho direito e esquerdo DA IMAGEM
            recorte, inversa = recorte_alinhado(rgb, caixa, olhos)
            malha.setInput(recorte[None].astype(np.float32) / 255)
            pts, presenca, _ = malha.forward(malha.getUnconnectedOutLayersNames())
            pts = pts.reshape(478, 3)
            e_d, e_e = ear(pts, OLHO_DIREITO_DA_PESSOA), ear(pts, OLHO_ESQUERDO_DA_PESSOA)
            presenca = float(1 / (1 + np.exp(-presenca.ravel()[0])))
            # expressões: os pontos voltam para a imagem (como no MediaPipe), só x e y
            na_imagem = pts[:, :2] @ inversa[:, :2].T + inversa[:, 2]
            expressoes.setInput(na_imagem[list(SUBCONJUNTO_EXPRESSOES)][None].astype(np.float32))
            notas = expressoes.forward().ravel()
            # nitidez do rosto: variância do laplaciano no recorte 256×256 (mesma escala para todo rosto)
            cinza = cv2.cvtColor(recorte, cv2.COLOR_RGB2GRAY)
            nitidez_rosto = float(cv2.Laplacian(cinza[64:192, 64:192], cv2.CV_64F).var())
            rostos.append({"caixa": [round(float(v)) for v in caixa], "confianca": round(confianca, 3),
                           "presenca_malha": round(presenca, 3), "ear": [round(e_d, 3), round(e_e, 3)],
                           "largura_olhos_px": round(float(np.linalg.norm(olhos[0] - olhos[1])), 1),
                           "nitidez_rosto": round(nitidez_rosto, 1),
                           **{k: round(float(notas[v]), 3) for k, v in EXPRESSOES.items()}})
            # conferência visual: recorte ampliado com os pontos dos olhos
            vis = cv2.resize(recorte[..., ::-1], (512, 512), interpolation=cv2.INTER_CUBIC)
            for idx, cor in ((OLHO_DIREITO_DA_PESSOA, (0, 255, 0)), (OLHO_ESQUERDO_DA_PESSOA, (0, 200, 255))):
                for j in idx:
                    cv2.circle(vis, (int(pts[j, 0] * 2), int(pts[j, 1] * 2)), 3, cor, -1)
            cv2.putText(vis, f"{foto.stem}#{i} EAR {e_d:.2f}/{e_e:.2f} conf {confianca:.2f} mesh {presenca:.2f}",
                        (6, 22), cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 255, 255), 2)
            cv2.putText(vis, f"piscar {notas[9]:.2f}/{notas[10]:.2f} baixo {notas[11]:.2f}/{notas[12]:.2f} "
                        f"nit {nitidez_rosto:.0f}", (6, 46), cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 255, 255), 2)
            cv2.imwrite(str(saida / f"{foto.stem}_{i}.jpg"), vis)
        t3 = time.perf_counter()
        resultados.append({"foto": foto.name, "lado": max(rgb.shape[:2]), "rostos": rostos,
                           "tempo_previa_s": round(t1 - t0, 3), "tempo_deteccao_s": round(t2 - t1, 3),
                           "tempo_malha_s": round(t3 - t2, 3)})
        print(foto.name, len(rostos), "rostos", [(r["piscar_e"], r["piscar_d"]) for r in rostos],
              f"prévia {t1 - t0:.2f}s detecção {t2 - t1:.3f}s malha {t3 - t2:.3f}s")
    (saida / "rostos.json").write_text(json.dumps(resultados, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
