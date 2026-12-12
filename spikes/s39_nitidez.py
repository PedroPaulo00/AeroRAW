"""Etapa 11 — viabilidade: medidas de nitidez na prévia da câmera.

Uso: python -I -X utf8 s39_nitidez.py PASTA_FOTOS PASTA_SAIDA

Para cada foto calcula, na prévia já girada e reduzida a um lado fixo (as medidas dependem da escala):
- lap_global: variância do laplaciano da imagem inteira (a medida clássica; Pech-Pacheco, 2000);
- ten_global: Tenengrad (média do quadrado do gradiente de Sobel);
- lap_p90 / lap_max: o mesmo laplaciano por blocos de uma grade 8×8, percentil 90 e máximo dos blocos.
  A ideia: uma foto com fundo desfocado de propósito ainda tem ALGUMA região nítida (o assunto),
  e a foto tremida não tem nenhuma;
- ten_p90: Tenengrad por blocos, percentil 90.
Antes das medidas, um desfoque gaussiano leve (σ = 0,8) tira parte do ruído de ISO alto, que o
laplaciano confunde com detalhe.

Também mede a sensibilidade a desfoque artificial (gaussiano e de movimento) nas fotos dadas, para
conferir que cada medida cai de forma monotônica.
Grava ``nitidez.json`` e, para conferência visual, o bloco mais nítido de cada foto em 100% da prévia.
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

LADO = 1280
GRADE = 8


def cinza_da_foto(foto: Path, lado: int) -> np.ndarray:
    if foto.suffix.upper() == ".CR2":
        tela = previa_camera(str(foto), lado)
        rgb = np.frombuffer(tela.dados, np.uint8).reshape(tela.altura, tela.largura, 3)
    else:
        bgr = cv2.imdecode(np.fromfile(str(foto), np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
        k = lado / max(bgr.shape[:2])
        rgb = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)[..., ::-1]
    return cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2GRAY)


def medidas(cinza: np.ndarray) -> dict[str, float]:
    g = cv2.GaussianBlur(cinza, (0, 0), 0.8).astype(np.float32)
    lap = cv2.Laplacian(g, cv2.CV_32F)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)
    ten = gx * gx + gy * gy
    h, w = g.shape
    blocos_lap, blocos_ten = [], []
    for i in range(GRADE):
        for j in range(GRADE):
            ys, xs = slice(i * h // GRADE, (i + 1) * h // GRADE), slice(j * w // GRADE, (j + 1) * w // GRADE)
            blocos_lap.append(float(lap[ys, xs].var()))
            blocos_ten.append(float(ten[ys, xs].mean()))
    return {"lap_global": float(lap.var()), "ten_global": float(ten.mean()),
            "lap_p90": float(np.percentile(blocos_lap, 90)), "lap_max": max(blocos_lap),
            "ten_p90": float(np.percentile(blocos_ten, 90)), "bloco_max": int(np.argmax(blocos_lap))}


def movimento(cinza: np.ndarray, comprimento: int) -> np.ndarray:
    nucleo = np.zeros((comprimento, comprimento), np.float32)
    nucleo[comprimento // 2] = 1 / comprimento
    return cv2.filter2D(cinza, -1, nucleo)


def main() -> None:
    fotos, saida = Path(sys.argv[1]), Path(sys.argv[2])
    saida.mkdir(parents=True, exist_ok=True)
    resultados = []
    for foto in sorted(p for p in fotos.iterdir() if p.suffix.upper() in (".CR2", ".JPG")):
        t0 = time.perf_counter()
        cinza = cinza_da_foto(foto, LADO)
        t1 = time.perf_counter()
        m = medidas(cinza)
        t2 = time.perf_counter()
        artificiais = {f"gauss_{s}": medidas(cv2.GaussianBlur(cinza, (0, 0), s))["lap_p90"] for s in (1, 2, 4)}
        artificiais |= {f"mov_{n}": medidas(movimento(cinza, n))["lap_p90"] for n in (5, 11, 21)}
        resultados.append({"foto": foto.name, **{k: round(v, 1) for k, v in m.items()},
                           "artificial_lap_p90": {k: round(v, 1) for k, v in artificiais.items()},
                           "tempo_previa_s": round(t1 - t0, 3), "tempo_medidas_s": round(t2 - t1, 4)})
        # bloco mais nítido, ampliado 2× para conferência
        h, w = cinza.shape
        i, j = divmod(m["bloco_max"], GRADE)
        bloco = cinza[i * h // GRADE:(i + 1) * h // GRADE, j * w // GRADE:(j + 1) * w // GRADE]
        cv2.imwrite(str(saida / f"{foto.stem}_bloco.png"), cv2.resize(bloco, None, fx=2, fy=2,
                                                                       interpolation=cv2.INTER_NEAREST))
        print(f"{foto.name:13} lap_g {m['lap_global']:7.1f} ten_g {m['ten_global']:8.1f} lap_p90 {m['lap_p90']:7.1f} "
              f"lap_max {m['lap_max']:7.1f} ten_p90 {m['ten_p90']:8.1f}  prévia {t1 - t0:.2f}s medidas {t2 - t1:.3f}s")
    (saida / "nitidez.json").write_text(json.dumps(resultados, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
