# Receita do PyInstaller para o AeroRAW Converter (pasta única, sem console).
# Para gerar o instalador e o ZIP, use tools/montar_distribuicao.py, que chama esta receita.
# Só o executável: .venv\Scripts\pyinstaller packaging\aeroraw.spec --distpath PASTA --workpath PASTA_TEMP
#
# Decisões:
# - Pasta (onedir), não arquivo único: o arquivo único se extrai na pasta temporária a cada
#   abertura (lento, ~300 MB) e o processo de trabalho seria outra extração.
# - Sem console: o ExifTool já é chamado com CREATE_NO_WINDOW; o processo de trabalho é o próprio
#   executável (multiprocessing + freeze_support).
# - A DLL do FFmpeg do OpenCV (LGPL, ~28 MB) fica de fora: o AeroRAW usa o OpenCV só para
#   decodificar PNG (libpng), nunca vídeo.
# - Pillow e pytest ficam de fora: Pillow nunca pode estar no pipeline (reduz RGB16 para 8 bits).
# - opengl32sw.dll (desenho 3D por software, 20 MB) fica de fora: a interface não usa OpenGL.
import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

RAIZ = Path(SPECPATH).parent
SRC = RAIZ / "src"

# Identificação do executável (Propriedades > Detalhes no Windows)
VERSAO = re.search(r'__version__ = "([^"]+)"', (SRC / "aeroraw" / "__init__.py").read_text(encoding="utf-8")).group(1)
_numeros = tuple(int(n) for n in VERSAO.split(".")) + (0,)
identificacao = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numeros, prodvers=_numeros),
    kids=[
        StringFileInfo([StringTable("041604B0", [  # português do Brasil, Unicode
            StringStruct("CompanyName", "Pedro Paulo de Lima"),
            StringStruct("FileDescription", "AeroRAW Converter"),
            StringStruct("FileVersion", VERSAO),
            StringStruct("ProductName", "AeroRAW Converter"),
            StringStruct("ProductVersion", VERSAO),
            StringStruct("LegalCopyright", "© 2026 Pedro Paulo de Lima. Licença MIT."),
            StringStruct("OriginalFilename", "AeroRAW Converter.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0416, 1200])]),
    ],
)

dados = [
    (str(SRC / "aeroraw" / "resources" / "icc" / "*.icc"), "aeroraw/resources/icc"),
    (str(SRC / "aeroraw" / "resources" / "icc" / "LEIA-ME.md"), "aeroraw/resources/icc"),
    (str(SRC / "aeroraw" / "resources" / "logo" / "*.png"), "aeroraw/resources/logo"),
    # Triagem (D-44): modelos de rosto, licenças e origem. Carregados por bytes (conferidos pelo SHA-256).
    (str(SRC / "aeroraw" / "resources" / "modelos" / "*.onnx"), "aeroraw/resources/modelos"),
    (str(SRC / "aeroraw" / "resources" / "modelos" / "*.tflite"), "aeroraw/resources/modelos"),
    (str(SRC / "aeroraw" / "resources" / "modelos" / "*.txt"), "aeroraw/resources/modelos"),
    (str(SRC / "aeroraw" / "resources" / "modelos" / "LEIA-ME.md"), "aeroraw/resources/modelos"),
    (str(SRC / "aeroraw" / "ui" / "imagens_qss" / "*.svg"), "aeroraw/ui/imagens_qss"),
    (str(RAIZ / "vendor" / "exiftool"), "vendor/exiftool"),  # exiftool.exe + Perl embutido
]

a = Analysis(
    [str(RAIZ / "packaging" / "iniciar.py")],
    pathex=[str(SRC)],
    datas=dados,
    hiddenimports=["aeroraw.jobs.worker", "aeroraw.jobs.tasks", "aeroraw.jobs.previa", "aeroraw.jobs.triagem",
                   "aeroraw.jobs.avaliacao", "aeroraw.ia.cliente",
                   "aeroraw.resources.modelos"],
    excludes=["tkinter", "PIL", "pytest", "_pytest", "IPython", "matplotlib", "setuptools"],
    noarchive=False,
)
# Remove a DLL de vídeo (FFmpeg) do OpenCV e o OpenGL por software do Qt.
a.binaries = [b for b in a.binaries
              if not any(nome in b[0].lower() for nome in ("opencv_videoio_ffmpeg", "opengl32sw"))]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AeroRAW Converter",
    icon=str(RAIZ / "packaging" / "aeroraw.ico"),
    version=identificacao,
    console=False,
    upx=False,  # UPX costuma disparar falsos positivos de antivírus
)
coll = COLLECT(exe, a.binaries, a.datas, name="AeroRAW Converter", upx=False)
