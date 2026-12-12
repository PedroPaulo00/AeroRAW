"""Carga dos modelos de rosto da triagem (D-44; origem e licenças em ``resources/modelos/LEIA-ME.md``).

- Os modelos são lidos para a memória, conferidos pelo SHA-256 e entregues ao OpenCV a partir desses
  MESMOS bytes. Duas razões: (1) o OpenCV do Windows não abre caminhos com acentos (C:\\Users\\João\\…),
  e o programa instalado fica dentro da pasta do usuário; (2) o arquivo conferido é exatamente o que é
  usado, sem chance de ser trocado entre a conferência e a carga.
- Carregados uma vez por processo de trabalho e reaproveitados nas fotos seguintes.
- Sem rede: tudo vem de dentro do programa (``cv2.FaceDetectorYN`` e ``cv2.dnn``).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib import resources

import cv2
import numpy as np

from ..core.errors import ModeloIndisponivel

# Parâmetros do detector: confiança mínima, supressão de caixas sobrepostas e máximo de candidatos.
# A confiança baixa (0,6) é proposital: quem confirma o rosto é a malha (presença >= 0,9, D-44).
CONFIANCA_DETECTOR = 0.6
SOBREPOSICAO_DETECTOR = 0.3
CANDIDATOS_DETECTOR = 5000

ARQUIVOS: dict[str, tuple[str, str]] = {
    "detector": ("face_detection_yunet_2023mar.onnx",
                 "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"),
    "malha": ("face_landmarks_detector.tflite",
              "c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5"),
    "expressoes": ("face_blendshapes.tflite",
                   "4f36dded049db18d76048567439b2a7f58f1daabc00d78bfe8f3ad396a2d2082"),
}


@dataclass
class Modelos:
    detector: "cv2.FaceDetectorYN"
    malha: "cv2.dnn.Net"
    expressoes: "cv2.dnn.Net"


_CARREGADOS: Modelos | None = None


def ler_conferido(nome: str) -> bytes:
    """Bytes do modelo ``nome`` (chave de ``ARQUIVOS``), só se o SHA-256 bater."""
    arquivo, esperado = ARQUIVOS[nome]
    try:
        dados = resources.files("aeroraw.resources.modelos").joinpath(arquivo).read_bytes()
    except OSError as e:
        raise ModeloIndisponivel(detalhe=f"{arquivo}: {type(e).__name__}: {e}") from e
    obtido = hashlib.sha256(dados).hexdigest()
    if obtido != esperado:
        raise ModeloIndisponivel(detalhe=f"{arquivo}: SHA-256 {obtido}, esperado {esperado}")
    return dados


def _como_buffer(dados: bytes) -> np.ndarray:
    return np.frombuffer(dados, np.uint8)


def carregar() -> Modelos:
    global _CARREGADOS
    if _CARREGADOS is not None:
        return _CARREGADOS
    try:
        detector = cv2.FaceDetectorYN.create("onnx", _como_buffer(ler_conferido("detector")),
                                             np.empty(0, np.uint8), (320, 320), CONFIANCA_DETECTOR,
                                             SOBREPOSICAO_DETECTOR, CANDIDATOS_DETECTOR)
        malha = cv2.dnn.readNetFromTFLite(_como_buffer(ler_conferido("malha")))
        expressoes = cv2.dnn.readNetFromTFLite(_como_buffer(ler_conferido("expressoes")))
    except cv2.error as e:  # bytes conferidos mas recusados pelo OpenCV (versão incompatível)
        raise ModeloIndisponivel(detalhe=f"OpenCV {cv2.__version__}: {e}") from e
    _CARREGADOS = Modelos(detector, malha, expressoes)
    return _CARREGADOS


def descarregar() -> None:
    """Esquece os modelos carregados (testes)."""
    global _CARREGADOS
    _CARREGADOS = None
