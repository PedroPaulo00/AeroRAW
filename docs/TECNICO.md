# Documentação técnica e compilação

Para quem vai modificar ou compilar o AeroRAW. O uso do programa está em [MANUAL.md](MANUAL.md); os
motivos de cada escolha, com as medições, em [DECISIONS.md](../DECISIONS.md).

## Organização do código (`src/aeroraw/`)
| Pasta | Conteúdo | Pode usar Qt? |
|---|---|---|
| `core/` | Leitura do CR2, revelação, cor, gravação do PNG, metadados, verificação e relatório | Não |
| `jobs/` | Processo de trabalho isolado, fila de conversão, prévia e histórico | Não |
| `config/` | Modos, opções, configurações salvas e caminhos | Não |
| `ui/` | Interface PySide6; `ui/aero/` é a aparência (cores, botões, moldura, vidro) | Sim |
| `resources/` | Perfis ICC (CC0) e o logo | — |

## Caminho de uma conversão
1. A janela monta um lote em `jobs/fila.Lote`. A conversão roda em outro processo (`jobs/worker`):
   a interface nunca chama a LibRaw.
2. `core/raw_decoder.abrir_raw` confere a estrutura do CR2 e o abre somente para leitura. O SHA-256
   do original é calculado antes e depois.
3. `core/pipeline` revela em 16 bits, sem brilho automático, nitidez ou redução de ruído. Nível de
   branco em `core/white_level`, recorte e orientação em `core/geometry`, curva de cor derivada do
   próprio perfil ICC em `core/color`.
4. `core/png_writer` grava em um arquivo `.partial`, com o perfil ICC e o EXIF (via ExifTool).
5. `core/validator` decodifica o PNG com a libpng (OpenCV) e compara os pixels com a revelação.
6. Só então o `.partial` recebe o nome final, sem sobrescrever (`core/gravacao`).
7. `core/relatorio` guarda a evidência de cada conferência.

## Preparar o ambiente
Windows 10/11 de 64 bits e Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python tools\baixar_corpus.py     # 11 CR2 CC0 de teste (única parte que usa a internet)
.\.venv\Scripts\python -m pytest                  # suíte completa; leva de 10 a 25 minutos
.\.venv\Scripts\python tools\abrir.py             # interface, direto do código
```

O ExifTool já vem em `vendor/exiftool/`.

## Gerar o instalador e a versão portátil
Precisa também do Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

```powershell
.\.venv\Scripts\python -X utf8 tools\montar_distribuicao.py
```

Saída em `dist/` (fora do controle de versão):

| Arquivo | O que é |
|---|---|
| `AeroRAW Converter\` | A pasta do programa (PyInstaller, receita em `packaging/aeroraw.spec`) |
| `AeroRAW-Converter-X.Y.Z-instalador.exe` | Instalador (`packaging/instalador.iss`), sem administrador |
| `AeroRAW-Converter-X.Y.Z-portatil.zip` | A mesma pasta, compactada |
| `SHA256SUMS.txt` | SHA-256 dos dois arquivos, para publicar junto |

O número da versão fica só em `src/aeroraw/__init__.py` (e em `pyproject.toml`).

## Publicar uma versão
1. Aumente a versão e atualize o `CHANGELOG.md` e o nome dos arquivos citados no `docs/MANUAL.md`.
2. Rode a suíte completa.
3. Rode `montar_distribuicao.py` e teste o instalador.
4. Publique o instalador, o ZIP e o `SHA256SUMS.txt` (no GitHub: em "Releases").

Os arquivos não têm assinatura digital: o Windows avisa que o editor é desconhecido na primeira
execução. O manual explica isso ao usuário.

## O logo
A arte original é `AeroRAW_logo.png`, na raiz. Depois de trocá-la:

```powershell
.\.venv\Scripts\python -X utf8 tools\preparar_logo.py     # gera src/aeroraw/resources/logo/logo.png
.\.venv\Scripts\python packaging\gerar_icone.py           # gera packaging/aeroraw.ico
```

## Licenças
O código do AeroRAW é MIT. As dependências têm licenças próprias; a lista está em
[AVISOS_DE_TERCEIROS.md](../AVISOS_DE_TERCEIROS.md). Ao acrescentar uma dependência, inclua-a ali e em
`_licencas()` de `tools/montar_distribuicao.py`. As bibliotecas LGPL precisam continuar como arquivos
separados (distribuição em pasta, nunca em arquivo único), para poderem ser trocadas.
