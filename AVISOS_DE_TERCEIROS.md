# Avisos de terceiros — AeroRAW Converter

O AeroRAW Converter é distribuído sob a licença MIT (arquivo `LICENSE`), © 2026 Pedro Paulo de Lima.
Ele inclui os programas e bibliotecas abaixo, cada um sob a sua própria licença. Nenhum deles foi
modificado. No programa instalado, os textos completos ficam na pasta `licencas`.

| Componente | Versão | Para quê | Licença | Texto em `licencas/` | Código-fonte |
|---|---|---|---|---|---|
| Qt (Core, Gui, Widgets, Network, Svg) | 6.12.1 | interface | LGPL-3.0 | `Qt/` | https://download.qt.io/official_releases/qt/6.12/ |
| PySide6 e Shiboken | 6.12.1 | ligação do Qt com o Python | LGPL-3.0 | `Qt/` | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| LibRaw | 0.22.2 | leitura e revelação do CR2 | LGPL-2.1 ou CDDL-1.0 | `LibRaw/` | https://www.libraw.org/download |
| rawpy | 0.28.0 | ligação da LibRaw com o Python | MIT | `rawpy/` | https://github.com/letmaik/rawpy |
| ExifTool, de Phil Harvey (com Strawberry Perl) | 13.66 | metadados | Artistic ou GPL (a mesma do Perl) | `ExifTool/` | https://exiftool.org/ |
| NumPy (com OpenBLAS) | 2.5.5 | cálculo | BSD-3-Clause e outras permissivas | `NumPy/` | https://github.com/numpy/numpy |
| OpenCV (com libpng e outras) | 5.1.0 | conferência do PNG gravado | Apache-2.0 e outras | `OpenCV/` | https://github.com/opencv/opencv-python |
| psutil | 7.2.2 | memória disponível | BSD-3-Clause | `psutil/` | https://github.com/giampaolo/psutil |
| Python (com OpenSSL, SQLite, libffi, zlib e outras) | 3.12 | linguagem | PSF License e outras | `Python/` | https://www.python.org/downloads/source/ |
| PyInstaller (inicializador do executável) | 6.22.3 | empacotamento | GPL-2.0 com exceção que permite distribuir sob qualquer licença | `PyInstaller/` | https://github.com/pyinstaller/pyinstaller |
| Compact ICC Profiles | — | perfis de cor incorporados ao PNG | CC0-1.0 | (domínio público) | https://github.com/saucecontrol/Compact-ICC-Profiles |
| YuNet (detector de rostos, OpenCV Zoo), © 2020 Shiqi Yu | 2023mar | triagem: achar rostos | MIT | `YuNet/` | https://huggingface.co/opencv/face_detection_yunet |
| Google MediaPipe Face Mesh V2 e Blendshape V2 (do `face_landmarker.task`) | float16, 2023 | triagem: pontos do rosto e olhos fechados | Apache-2.0 | `MediaPipe/` | https://github.com/google-ai-edge/mediapipe |
| Bibliotecas de execução do Visual C++ | — | usadas pelos componentes acima | termos de redistribuição da Microsoft | — | — |

## Sobre as bibliotecas LGPL (Qt, PySide6 e LibRaw)
Elas ficam em arquivos separados (`_internal\PySide6`, `_internal\shiboken6` e `_internal\rawpy`).
Você pode substituí-los por versões modificadas e compatíveis; o programa passa a usar as suas.
O código-fonte das versões incluídas está nos endereços da tabela.

## ExifTool
O ExifTool é um programa separado, executado pelo AeroRAW e redistribuído sem alteração, em
`_internal\vendor\exiftool`. As licenças do Perl que o acompanha estão em
`_internal\vendor\exiftool\exiftool_files`.

## Modelos de rosto (triagem)
Três arquivos de modelo, redistribuídos sem alteração em `_internal\aeroraw\resources\modelos`, com a origem e o
SHA-256 de cada um em `LEIA-ME.md`. Rodam dentro do programa, pelo OpenCV, sem internet. Servem só para sugerir
fotos borradas ou de olhos fechados: não identificam pessoas e nada é guardado sobre os rostos.

O executável não inclui nenhuma fonte tipográfica: a interface usa a Segoe UI do próprio Windows.
