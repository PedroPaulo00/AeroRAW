# Modelos de rosto da triagem

Usados só pela triagem (`aeroraw/triagem`), que analisa a prévia JPEG da câmera. A conversão não usa nenhum deles.
Rodam pelo OpenCV (`cv2.FaceDetectorYN` e `cv2.dnn`), sem rede. Nenhum arquivo foi modificado.
`triagem/modelos.py` confere o SHA-256 de cada um antes de carregar.

| Arquivo | Bytes | SHA-256 | Origem | Licença |
|---|---|---|---|---|
| `face_detection_yunet_2023mar.onnx` | 232.589 | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` | YuNet, OpenCV Zoo: https://huggingface.co/opencv/face_detection_yunet | MIT, © 2020 Shiqi Yu (`LICENSE-YuNet.txt`) |
| `face_landmarks_detector.tflite` | 2.553.590 | `c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5` | Google MediaPipe Face Mesh V2, de dentro do `face_landmarker.task` | Apache-2.0 (`LICENSE-Apache-2.0.txt`) |
| `face_blendshapes.tflite` | 955.312 | `4f36dded049db18d76048567439b2a7f58f1daabc00d78bfe8f3ad396a2d2082` | Google MediaPipe Blendshape V2, de dentro do `face_landmarker.task` | Apache-2.0 (`LICENSE-Apache-2.0.txt`) |

## Origem dos modelos do MediaPipe
- `face_landmarker.task` (3.758.596 bytes, SHA-256 `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`),
  baixado de https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
  em 2026-12-12. O `.task` é um ZIP: os dois `.tflite` acima foram extraídos dele sem alteração.
- Licença: as fichas oficiais do Google ("Model Card MediaPipe Face Mesh V2.pdf" e "Model Card Blendshape V2.pdf",
  em https://storage.googleapis.com/mediapipe-assets/) dizem "LICENSED UNDER Apache License, Version 2.0". Autores
  (Google): Geng Yan, Ivan Grishchenko, Andrei Zanfir, Eduard Gabriel Bazavan.
- Usos fora do escopo, segundo as fichas: decisões críticas para a vida humana e reconhecimento ou identificação de
  pessoas. A triagem só sugere quais fotos revisar; os modelos não identificam ninguém e nada é guardado sobre os
  rostos.
- Paridade (Etapa 12): pelo `cv2.dnn`, os `.tflite` deram o mesmo resultado que o `mediapipe` 1.4.0 oficial
  (expressões: diferença máxima 0,00001) e que a conversão ONNX avaliada na Etapa 11 (pontos: 0,0007 px).

## Aviso (Apache-2.0, seção 4)
Modelos do Google MediaPipe (https://github.com/google-ai-edge/mediapipe), redistribuídos sem alteração sob a
Apache License, Version 2.0. O `.task` não traz arquivo NOTICE.
