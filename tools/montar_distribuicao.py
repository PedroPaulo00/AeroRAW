"""Monta tudo o que se entrega: o programa, o ZIP portátil, o instalador e os SHA-256.

Uso:
    .venv\\Scripts\\python -X utf8 tools\\montar_distribuicao.py

Precisa do PyInstaller (requirements-dev.txt) e do Inno Setup 6. A saída vai para ``dist/``
(fora do controle de versão):
    AeroRAW Converter\\                          a pasta do programa
    AeroRAW-Converter-X.Y.Z-portatil.zip
    AeroRAW-Converter-X.Y.Z-instalador.exe
    SHA256SUMS.txt
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from aeroraw import __version__  # noqa: E402

SAIDA = RAIZ / "dist"
PROGRAMA = SAIDA / "AeroRAW Converter"
BIBLIOTECAS = Path(sysconfig.get_paths()["purelib"])

# Documentos que acompanham o programa: (origem, nome na pasta do programa)
DOCUMENTOS = (
    ("LICENSE", "LICENSE.txt"),
    ("AVISOS_DE_TERCEIROS.md", "AVISOS_DE_TERCEIROS.txt"),
    ("docs/MANUAL.md", "MANUAL.txt"),
)


def _licencas() -> dict[str, list[Path]]:
    """Pasta em ``licencas/`` -> arquivos de licença daquele componente (os da versão instalada)."""
    gnu = RAIZ / "packaging" / "licencas"
    modelos = RAIZ / "src" / "aeroraw" / "resources" / "modelos"  # triagem (D-44)

    def da_dist(padrao: str) -> list[Path]:
        pastas = sorted(BIBLIOTECAS.glob(padrao))
        if len(pastas) != 1:
            raise SystemExit(f"esperada exatamente uma pasta {padrao} em {BIBLIOTECAS}, há {len(pastas)}")
        return sorted(p for p in pastas[0].rglob("*") if p.is_file()
                      and any(t in p.name.upper() for t in ("LICEN", "COPYING", "NOTICE")))

    return {
        "Qt": [gnu / "lgpl-3.0.txt", gnu / "gpl-3.0.txt"],
        "LibRaw": [*(p for p in da_dist("rawpy-*.dist-info") if p.name == "LICENSE.LibRaw"), gnu / "lgpl-2.1.txt"],
        "rawpy": [p for p in da_dist("rawpy-*.dist-info") if p.name == "LICENSE"],
        "ExifTool": [RAIZ / "vendor" / "exiftool" / "exiftool_files" / "LICENSE"],
        "NumPy": da_dist("numpy-*.dist-info"),
        "OpenCV": da_dist("opencv_python_headless-*.dist-info"),
        "psutil": da_dist("psutil-*.dist-info"),
        "Python": [Path(sys.base_prefix) / "LICENSE.txt"],
        "PyInstaller": da_dist("pyinstaller-6*.dist-info"),
        "YuNet": [modelos / "LICENSE-YuNet.txt"],
        "MediaPipe": [modelos / "LICENSE-Apache-2.0.txt", modelos / "LEIA-ME.md"],
    }


def copiar_documentos(destino: Path) -> None:
    for origem, nome in DOCUMENTOS:
        shutil.copyfile(RAIZ / origem, destino / nome)
    for componente, arquivos in _licencas().items():
        if not arquivos:
            raise SystemExit(f"nenhum texto de licença encontrado para {componente}")
        pasta = destino / "licencas" / componente
        pasta.mkdir(parents=True, exist_ok=True)
        for arquivo in arquivos:
            nome = arquivo.name
            if (pasta / nome).exists():  # o NumPy tem vários "LICENSE.md", um por subpasta
                nome = f"{arquivo.parent.name}-{nome}"
            if (pasta / nome).exists():
                raise SystemExit(f"duas licenças com o mesmo nome: {componente}/{nome}")
            shutil.copyfile(arquivo, pasta / nome)


def compilador_do_inno() -> Path:
    candidatos = [Path(os.environ.get(v, "")) / sub / "ISCC.exe" for v, sub in (
        ("LOCALAPPDATA", "Programs/Inno Setup 6"), ("ProgramFiles(x86)", "Inno Setup 6"),
        ("ProgramFiles", "Inno Setup 6"))]
    for c in candidatos:
        if c.is_file():
            return c
    raise SystemExit("Inno Setup 6 não encontrado (winget install JRSoftware.InnoSetup)")


def sha256(arquivo: Path) -> str:
    with arquivo.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main() -> int:
    iscc = compilador_do_inno()  # antes do trabalho demorado
    SAIDA.mkdir(exist_ok=True)  # só o que este script gera é refeito; o resto da pasta fica

    with tempfile.TemporaryDirectory() as trabalho:
        subprocess.run([sys.executable, "-m", "PyInstaller", str(RAIZ / "packaging" / "aeroraw.spec"),
                        "--noconfirm", "--log-level", "WARN", "--distpath", str(SAIDA), "--workpath", trabalho],
                       check=True, cwd=RAIZ)
    copiar_documentos(PROGRAMA)

    zipado = SAIDA / f"AeroRAW-Converter-{__version__}-portatil.zip"
    with zipfile.ZipFile(zipado, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for arquivo in sorted(PROGRAMA.rglob("*")):
            if arquivo.is_file():
                z.write(arquivo, arquivo.relative_to(SAIDA).as_posix())

    subprocess.run([str(iscc), "/Qp", f"/DVersao={__version__}", f"/DOrigem={PROGRAMA}", f"/DSaida={SAIDA}",
                    str(RAIZ / "packaging" / "instalador.iss")], check=True)
    instalador = SAIDA / f"AeroRAW-Converter-{__version__}-instalador.exe"

    linhas = [f"{sha256(a)}  {a.name}" for a in (instalador, zipado)]
    (SAIDA / "SHA256SUMS.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")

    tamanho = sum(p.stat().st_size for p in PROGRAMA.rglob("*") if p.is_file())
    print(f"\nprograma: {tamanho / 2**20:.0f} MB em {PROGRAMA}")
    for a in (instalador, zipado):
        print(f"{a.name}: {a.stat().st_size / 2**20:.1f} MB")
    print("\n".join(linhas))
    return 0


if __name__ == "__main__":
    sys.exit(main())
