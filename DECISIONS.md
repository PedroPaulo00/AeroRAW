# DECISIONS.md — Registro de decisões técnicas

Cada decisão traz **evidência medida** (spikes em `spikes/`, executados em 2026-12-07 neste
computador: Windows 11, Python 3.12.10 x64). Status: **Aceita**, **Provisória** (confirmar
em etapa posterior) ou **Aberta**.

---

## D-01 — Linguagem e plataforma: Python 3.12 x64 — Aceita
- Ecossistema RAW/NumPy maduro; o trabalho pesado roda em C (LibRaw, zlib, NumPy).
- Python 3.12.10 já instalado; ambiente isolado em `.venv`.
- Alternativa C++/Qt descartada: menor RAM, porém custo de desenvolvimento/manutenção muito maior,
  e o ganho de memória é pequeno diante do custo dominante (buffers de imagem, ver D-13).

## D-02 — Motor RAW: rawpy 0.28.0 + LibRaw 0.22.2 — Aceita
- `spikes/s01_capacidades_libraw.py`: LibRaw 0.22.2, compilada com OpenMP e LCMS;
  **pacotes GPL2/GPL3 de demosaicing ausentes**.
- A LibRaw vem em **DLL separada** (`rawpy/raw_r.dll`, 1,9 MB) → ligação dinâmica, o que facilita
  cumprir a LGPL-2.1 (o usuário pode substituir a DLL).
- Leitura não altera o original: SHA-256 idêntico antes/depois nos 7 CR2 (`s02`).
- **rawpy não expõe marca/modelo da câmera** → vêm do ExifTool (D-09).

## D-03 — Parâmetros obrigatórios de revelação — Aceita (revista na Etapa 3)
Fixados em `core/pipeline._PARAMETROS_FIXOS` e verificados por teste.

| Parâmetro | Valor | Motivo |
|---|---|---|
| `output_bps` | **16** | o padrão do rawpy é **8** (verificado em `s01`) |
| `gamma` | (1, 1) — saída linear | a curva é aplicada por nós, derivada do ICC (D-07) |
| `no_auto_bright` | True | o auto-brilho padrão corta ~1% das altas luzes |
| `adjust_maximum_thr` | **0,0** | o padrão 0,75 usa o pixel mais claro como branco: é uma exposição automática (D-16) |
| `user_sat` | branco de D-16 **menos o preto** | a LibRaw interpreta `user_sat` já sem o nível de preto (`s21`) |
| `highlight_mode` | Clip (padrão) / Ignore | D-24 |
| `use_camera_wb` | True (padrão) | balanço registrado pela câmera; luz do dia e automático só no Personalizado |
| `output_color` | ProPhoto / sRGB / Adobe | matriz da LibRaw, coerente com o perfil ICC (D-23) |
| `dcb_enhance`, `dcb_iterations`, `fbdd_noise_reduction`, `median_filter_passes`, `noise_thr`, `chromatic_aberration` | desligados | nenhuma melhoria estética, redução de ruído ou correção |
| `half_size`, `four_color_rgb` | False | resolução total |
| `bright`, `exp_shift`, `auto_bright_thr` | 1,0 / None / None | nenhum ajuste de exposição |
| `user_flip` | **0** | revela sem rotação; a orientação é aplicada depois, por visão (D-25). Substitui o `None` da Etapa 1 |

## D-04 — Demosaicing disponível e padrão — Aceita (Etapa 3)
Disponíveis de fato: **LINEAR, VNG, PPG, AHD, DCB, DHT, AAHD**. Indisponíveis: AMaZE, LMMSE,
AFD, VCD, Modified AHD (pacotes GPL não incluídos).

Medição em EOS 5D Mark III, 22 MP (`spikes/s07_demosaic.py`, processo isolado):

| Algoritmo | Tempo | Pico de RAM |
|---|---|---|
| LINEAR | 1,87 s | 377 MB |
| VNG | 4,53 s | 377 MB |
| PPG | 1,53 s | 377 MB |
| **AHD** | **1,97 s** | **377 MB** |
| DCB | 5,62 s | 762 MB |
| DHT | 2,06 s | 528 MB |
| AAHD | 8,01 s | **1086 MB** |

- **AAHD** escala para ~2,5 GB em 50 MP → verificação de memória antes da revelação (D-26).

**Comparação objetiva (Etapa 3, `spikes/s27`):** a referência é uma revelação em meia resolução
de um CR2 real (cada pixel vem de um bloco 2×2 do sensor: R, G e B medidos, sem interpolação).
O mosaico Bayer dessa referência é remontado dentro do buffer de outro CR2 e revelado com cada
algoritmo. Métricas sem 16 px de borda; erro de cor = |Δ(R−G)| e |Δ(B−G)| em codificação sRGB (0–255).

| Algoritmo | 5DS R: PSNR linear | PSNR perceptual | erro de cor | 2000D: PSNR linear | PSNR perceptual | erro de cor |
|---|---|---|---|---|---|---|
| LINEAR | 47,91 | 44,61 | 2,502 | 35,58 | 34,58 | 7,112 |
| VNG | 49,09 | 45,14 | 2,435 | 38,01 | 36,42 | 6,203 |
| PPG | 49,13 | 44,99 | 2,498 | 38,02 | 36,22 | 6,440 |
| **AHD** | **49,17** | **45,04** | **2,463** | **38,08** | **36,20** | **6,372** |
| DCB | 49,24 | 45,11 | 2,478 | 38,14 | 36,25 | 6,618 |
| DHT | 48,57 | 45,09 | 2,455 | 38,28 | 36,67 | 6,177 |
| AAHD | 49,12 | 44,91 | 2,473 | 38,33 | 36,45 | 6,241 |

- Entre VNG, PPG, AHD, DCB, DHT e AAHD a diferença de PSNR linear é de até 0,67 dB; LINEAR fica até
  2,75 dB atrás do melhor.
  Nenhum algoritmo vence em todas as métricas nos dois arquivos.
- Inspeção visual a 100% (`s28`, `docs/etapa3/demosaic_comparacao.png`): DCB gera pontos coloridos
  isolados em texturas finas; LINEAR, serrilhado e franjas de cor.
- **Padrão: AHD** — no grupo de cima em qualidade, entre os mais rápidos e com a menor memória
  (pipeline completo: 350D 161 MB com AHD contra 416 MB com AAHD; 2000D 408 MB contra 1172 MB).
- Limitação do método: a referência em meia resolução é mais suave que uma cena real em resolução
  plena; as diferenças absolutas entre algoritmos podem ser maiores em detalhes muito finos.
- sRAW/mRAW (`raw_type = Stack`) já vêm demosaicados pela câmera: o algoritmo não se aplica (D-15).

## D-05 — Codificador PNG: implementação própria (NumPy + zlib, em faixas) — Aceita
Motivos: controle total dos chunks (`iCCP`, `eXIf`, `iTXt`), escrita em fluxo (memória extra de
poucos MB, independente da resolução), nenhuma dependência extra.

Medição em 5D Mark III 22 MP, dados lineares (`spikes/s03_ida_e_volta.py`):

| Encoder | Nível | Filtro | Codificação | PNG | Pixels idênticos após libpng |
|---|---|---|---|---|---|
| próprio | 1 | Up | 5,23 s | 100,6 MB | sim |
| próprio | 6 | Up | 10,85 s | 99,9 MB | sim |
| próprio | 6 | Paeth | 13,68 s | 99,2 MB | sim |
| próprio | 6 | adaptativo | 18,22 s | 99,2 MB | sim |
| próprio | 9 | adaptativo | 16,69 s | 99,2 MB | sim |
| OpenCV | 1 | (interno) | 5,42 s | 100,0 MB | sim |
| OpenCV | 6 | (interno) | 11,04 s | 99,5 MB | sim |
| OpenCV | 9 | (interno) | 10,96 s | 99,5 MB | sim |

- Desempenho equivalente ao OpenCV/libpng; tamanho varia < 1,5% entre níveis 1 e 9.
- Padrão provisório: **filtro Up, nível 6**. Reavaliar na Etapa 8 com dados já codificados com a
  curva do ICC (comprimem de forma diferente dos lineares) e com deflate paralelo em threads
  (zlib libera o GIL) — possível ganho de 3–4× no tempo de codificação.
- OpenCV como codificador foi descartado: não grava iCCP/eXIf e exige cópia BGR integral + buffer
  comprimido inteiro em memória.
- **Implementação definitiva (Etapa 4):** `core/png_writer.py` — faixas de ~4 MB, aceita visões não
  contíguas, IDAT de até 1 MiB, filtros Nenhum/Up/Paeth/adaptativo, níveis 0–9, cancelamento por
  faixa, progresso. Saída determinística e independente da divisão em faixas (teste). Ordem gravada:
  `IHDR, iCCP, eXIf, tEXt(Software), IDAT…, IEND`.
- Medido com dados já codificados pela curva do ICC (nível 6, filtro Up, acervo completo): 22 MP em
  9,4 s (98,7 MB); 50 MP em 20,9 s (226 MB). Tabela completa em QUALITY_REPORT.md (Etapa 4).
- **Confirmado na Etapa 8:** nível 6 e filtro Up continuam o padrão. Com fotos reais já codificadas,
  os níveis 4 a 9 dão o mesmo tamanho (± 0,01%) e o 6 custa ~6% a mais que o 4 numa linha só; o
  nível 1 é 41% mais rápido, mas o arquivo fica ~1% maior. **Deflate paralelo implementado** (D-36):
  22 MP 7,2 → 1,35 s; 50 MP 16,5 → 3,0 s, com o mesmo tamanho (+0,01%).

## D-06 — Pillow proibido no pipeline de imagem — Aceita
`spikes/s04_pillow_16bits.py`: Pillow 13.0.0 **lê PNG RGB 16 bits como `RGB` uint8** (redução
silenciosa) e **não grava** array uint16 H×W×3 (`TypeError`). Uso permitido somente em testes,
para acessar a LittleCMS (validação de perfis ICC).

## D-07 — Perfis ICC v4 (Compact ICC Profiles, CC0) e curva derivada do perfil — Aceita
- Perfis em `src/aeroraw/resources/icc/` (licença e hashes em `LEIA-ME.md`).
- As versões **v2** usam tabelas aproximadas (42/62 pontos) ou gama pura e **divergem** das v4
  (ex.: AdobeCompat v2 = gama 2,19921875 pura; v4 = gama 2,2 com trecho linear). As **v4** declaram a
  curva paramétrica exata (`para` tipo 3).
- **Regra:** a LUT linear→codificado (65536 posições) é calculada **a partir dos parâmetros do
  próprio perfil incorporado** (`s06`): pixels e perfil coincidem por construção.
- Precisão medida (erro máximo de ida e volta da curva, em níveis de 65535): ProPhoto **0,897**,
  Adobe **1,098**, sRGB **1,133**; LUTs monotônicas. O sensor tem 12–14 bits (passo de 4–16 níveis na escala de 16 bits), portanto a
  quantização da curva fica abaixo da resolução da fonte.
- LittleCMS (via Pillow, só em teste) abre os 3 perfis; neutros permanecem neutros (ProPhoto→sRGB).
- Etapa 3 (teste automatizado): sRGB e ProPhoto coincidem com as fórmulas das normas (IEC 61966-2-1 e
  ROMM) com diferença máxima de **1 nível** em 65535. O AdobeCompat v4 difere da fórmula do Adobe RGB
  (1998) (gama 563/256 pura) em até 1029 níveis **apenas nas sombras profundas** (linear < 0,17%),
  por causa do trecho linear; acima disso segue a gama 2,2 com diferença ≤ 1 nível. Com gerenciamento
  de cor, a imagem é interpretada corretamente (pixels e perfil coincidem por construção).
- **Compatibilidade com visualizadores (Etapa 4, `spikes/s34`, `s35`) — resolvida: manter v4.**
  Imagem de teste com 10 cores conhecidas (cinzas e cores saturadas dentro do gamut sRGB), gravada
  pelo nosso codificador; valor exibido comparado ao sRGB esperado (8 bits):

  | Motor de cor | ProPhoto v4 | sRGB v4 | AdobeCompat v4 | Mesmos pixels SEM perfil |
  |---|---|---|---|---|
  | Windows WIC/ICM (WPF `ColorConvertedBitmap`) | **1**/255 | 1/255 | 1/255 | 68/255 |
  | Firefox 161 (qcms), modo sem janela | **3**/255 | 0/255 | 2/255 | 68/255 |

  Os perfis v2 deram o mesmo resultado (sem vantagem). A coluna "sem perfil" mostra o erro de um
  programa que ignora o ICC: cores dessaturadas — por isso existe o Modo Compatibilidade (sRGB).
- Cuidado registrado: a primeira medição com o WIC acusou falha do v4, mas era o teste — o
  `ColorConvertedBitmap` recusa entrada RGB 48 bits ("formato de pixel sem suporte") e o PowerShell
  seguiu sem converter. Com a entrada em Rgba64 (16 bits/canal), todos os perfis converteram.
- **Não testados** (indisponíveis nesta máquina): o aplicativo Fotos do Windows em si (usa a pilha
  WIC, mas sua interface não foi automatizada), Edge/Chrome, GIMP e Photoshop.

## D-08 — Espaço de cor por modo — Aceita (Etapa 3)
- Fidelidade Máxima: **ProPhoto RGB (ROMM) v4** — gamut amplo, evita cortar cores saturadas.
  Medido (meia resolução, mesmos parâmetros, pixels com algum canal em 0): 7D ISO 1250 — sRGB
  **17,9%**, Adobe 12,7%, ProPhoto **3,7%**; 350D — pixels com algum canal no máximo: sRGB 2,76%,
  Adobe 2,39%, ProPhoto 1,20%. O que é cortado no espaço de saída é perdido de forma irreversível.
- Compatibilidade: **sRGB v4** (ver pendência em D-07).
- Personalizado: sRGB, Adobe RGB (AdobeCompat), ProPhoto. (LibRaw também oferece Wide, XYZ,
  ACES, P3D65, Rec2020 — fora do escopo inicial; sem perfil validado.)

## D-09 — Metadados: ExifTool 13.66 como extrator; injeção pelo nosso codificador — Aceita
- Binário oficial Windows 64 bits, SHA-256 `b9c8cefa…788c` **conferido com o checksum publicado**
  em exiftool.org; em `vendor/exiftool/` (executável renomeado para `exiftool.exe`, o que remove a
  pausa "press ENTER" do nome `exiftool(-k).exe`). Licença: Perl Artistic ou GPL.
- Comando validado: `exiftool -o bloco.exif -tagsFromFile ARQ.CR2 -exif:all -makernotes --IFD1:all
  -Orientation#=1 -ExifImageWidth=W -ExifImageHeight=H` → bloco TIFF de ~9 KB com IFD0, ExifIFD,
  GPS e 246 tags MakerNote Canon.
- O bloco vai no chunk **`eXIf` antes do IDAT**, escrito numa única passada → o arquivo validado é
  exatamente o arquivo final (sem regravação posterior).
- `Orientation` = 1 porque os pixels já saem rotacionados; dimensões EXIF atualizadas; miniatura
  (IFD1) excluída.
- Verificação cruzada (`s06`): ExifTool lê Make/Model/Lens/MakerNotes no PNG; `-validate` = **OK**.
- Custo: ~35 MB em disco. Executado somente durante a conversão (processo de curta duração).
- **Implementado (Etapa 4):** `core/metadata.gerar_bloco_exif` — copia EXIF + MakerNotes, sem IFD1,
  `Orientation=1`, `ExifImageWidth/Height` do PNG e **`ColorSpace` coerente com o ICC** (1 no sRGB;
  65535 "não calibrado" em ProPhoto/Adobe — a câmera grava 1, o que contradiria o perfil). Os 11 PNGs
  do acervo passam no `exiftool -validate` com 0 erros e 0 avisos. Custo medido: ~1,1 s por arquivo
  (partida do ExifTool; otimizável com `-stay_open` na Etapa 8). Opção "sem metadados" disponível.
- O bloco contém dados pessoais quando a câmera os grava (ex.: 5D III: `Artist`, `SerialNumber`,
  `LensSerialNumber`). **Decidido pelo usuário na Etapa 8: a opção existe** — "Remover dados
  pessoais", só no Modo Personalizado, desligada por padrão e ativa só com "Preservar metadados".
  - Saem: `Artist`, `Copyright`, `XPAuthor`, `OwnerName`, `SerialNumber`, `LensSerialNumber`,
    `ImageUniqueID`, o diretório GPS inteiro e as **notas do fabricante (MakerNotes) inteiras**.
    Ficam: marca, modelo, data, exposição, ISO, distância focal e a lente quando a câmera a grava
    no EXIF.
  - MakerNotes inteiras porque a Canon guarda dono e números de série internos em blocos binários
    que o ExifTool não apaga campo a campo (medido: um número de série interno do 5D Mark III
    continuava nos bytes do PNG). Consequência: em câmeras antigas (ex.: 350D), o nome da lente só
    existe nas MakerNotes e também sai; a dica da opção avisa.
  - Conferência antes da publicação (item "Dados pessoais removidos"): o ExifTool lê o `.partial`
    pedindo os campos pessoais, e qualquer chave fora das esperadas reprova. O teste com CR2 reais
    também procura os valores pessoais do CR2 nos bytes do PNG, com contraprova na conversão normal.
  - Sem esta opção, tudo continua preservado (padrão de todos os modos).
- **Etapa 8:** o bloco sai pela saída padrão (`-o -.exif`), sem arquivo temporário, e é gerado numa
  linha de execução ao mesmo tempo que a revelação (D-36). A lista lê os metadados de várias fotos
  numa só partida do ExifTool (`ler_metadados_varios`).

## D-10 — Validação: decodificador independente + CRC + SHA-256 de pixels — Aceita
- Decodificador independente: **OpenCV (libpng no Windows)**, leitura via `np.fromfile` +
  `imdecode` (suporta caminhos com acentos). Importar o cv2 custa só **4 MB** de RAM.
- `s10`: 3 arquivos com 1 byte alterado → OpenCV recusa (`IDAT: CRC error` / `incorrect data
  check`) e nosso leitor de chunks também detecta (CRC-32).
- **pyspng rejeitado** (`s09`): o próprio código desativa a checagem de CRC (`SPNG_CRC_USE`) e
  expande RGB16 para RGBA16 — corrupção **não foi detectada** no teste.
- Prova de integridade: SHA-256 do array uint16 antes da codificação == SHA-256 do array
  decodificado, e `np.array_equal`.
- PSNR/SSIM: num ciclo sem perdas resultam trivialmente em ∞/1,0; usados apenas em testes de
  regressão entre versões, nunca comparando RAW com PNG.
- OpenCV no executável: excluir `opencv_videoio_ffmpeg*.dll` (41 MB, LGPL, não usada).
- **Implementado (Etapa 4), antes da publicação do arquivo** (`core/validator.verificar_png`):
  estrutura e CRCs, IHDR (16 bits, RGB), iCCP e eXIf idênticos byte a byte e antes dos dados, e
  SHA-256 dos pixels decodificados pela libpng == SHA-256 da revelação. Teste: dados comprimidos
  danificados com CRC recalculado passam pela leitura de chunks, mas a libpng recusa — por isso a
  verificação decodifica de verdade.
- **Ampliado (Etapa 5):** cada conferência vira um item com evidência (`ItemVerificacao`) e os
  metadados são lidos de volta por um leitor externo antes da publicação (D-28).

## D-11 — Interface: PySide6-Essentials (Qt Widgets + QSS) — Aceita
- `s08`: janela com gradientes e botão glossy em QSS → **61 MB** de memória em repouso
  (Tkinter: 32 MB). Meta de ≤ 120 MB cumprida com folga; Tkinter não reproduz o visual Aero.
- Qt Widgets, não QML (QML usa grafo de cena em GPU e mais RAM).
- Fonte: **Segoe UI** (presente no sistema, é a fonte do Windows Vista/7) — Frutiger é comercial
  (Linotype/Monotype) e não pode ser redistribuída. Nenhuma fonte será embutida por ora.
  Reconfirmado pelo usuário na reformulação da interface (D-38).
- Licença LGPL-3.0: manter as DLLs Qt separadas (modo *onedir*), permitindo substituição.

## D-12 — Conversão em processo de trabalho isolado — Aceita e implementada (Etapa 2)
- Um travamento da LibRaw num CR2 malformado derrubaria a interface se estivesse no mesmo processo.
- Encerrar/reciclar o processo devolve toda a memória ao Windows.
- Padrão: 1 processo; paralelismo configurável, limitado pela RAM livre (implementado: D-34).
- Implementação (`jobs/worker.py`): `spawn` + `Pipe`; erros tipados voltam como dicionário; queda
  (`os._exit`, falha de segmentação) → `FalhaProcessoTrabalho`; tempo limite → processo morto e
  `TempoEsgotado`; o pedido seguinte usa um processo novo. Partida medida: 0,4–0,55 s; pico de
  memória na inspeção: 52–137 MB.

## D-13 — Metas de memória — Aceita (medição final na Etapa 8)
Pico do ciclo completo (revelação AHD + codificação + verificação independente), medido:

| Arquivo | Resolução | Pico após revelação | Pico total |
|---|---|---|---|
| 5D III sRAW | 2880×1920 | 154 MB | 165 MB |
| 80D sRAW | 3000×2000 | 164 MB | 176 MB |
| 350D | 3474×2314 | 163 MB | 224 MB |
| 5D III mRAW | 3960×2640 | 258 MB | 278 MB |
| 5D III | 5796×3870 | 383 MB | 553 MB |
| 5D IV (DPRAW) | 6744×4502 | 504 MB | 735 MB |
| 5DS R | 8736×5856 | 823 MB | **1211 MB** |

Metas: repouso ≤ 120 MB; conversão 22–24 MP ≤ 800 MB; 50 MP ≤ 1,6 GB (já atendidas no protótipo).
Oportunidade (Etapa 8): liberar o array após o hash e verificar por faixas reduz ~300–400 MB no pico.
Pico só da revelação com o pipeline definitivo (Etapa 3): ver D-26.
**Ciclo completo definitivo (Etapa 4):** a imagem é liberada depois da gravação e antes da
decodificação de verificação. Pico do processo de trabalho: 5DS R (50 MP) **847 MB** (protótipo:
1211 MB); 2000D (24 MP) 437 MB; 350D 172 MB.
**Com a interface (Etapa 6):** janela em repouso **100 MB** ao abrir (meta ≤ 120 MB cumprida) e
115–123 MB com 11 fotos carregadas, inclusive depois de converter e comparar (ligeiramente acima da
meta; conjunto de trabalho privado 52–73 MB). Redução possível na Etapa 8: não carregar NumPy e
rawpy no processo da janela. Pico total convertendo o 5DS R: 897–918 MB.
**Medição final (Etapa 8):** o paralelismo NÃO aumentou o pico (conjunto de trabalho do processo de
trabalho: 5DS R 845 → 849 MB; 5D III 395 → 398 MB; T6 retrato 338 → 342 MB). Memória privada:
`OPENBLAS_NUM_THREADS=1` tira ~363 MB reservados pela OpenBLAS em cada processo (12 linhas), e a
verificação por arquivo mapeado tira a cópia do PNG (5DS R: 1179 → 953 MB privados). O pico que
resta é o da LibRaw na revelação (~822 MB no 5DS R), que não depende do AeroRAW. Com um limite de
memória imposto ao processo, o 5DS R converte com 1000 MB e falha com erro tipado
(`MemoriaInsuficiente`, sem parciais) com 400 e 600 MB. Janela: ver QUALITY_REPORT (Etapa 8).
Remover NumPy/rawpy da janela foi **descartado**: ver D-36.

## D-14 — Escrita atômica, sem sobrescrever — Aceita e implementada (Etapa 4)
`core/gravacao.gravar_atomicamente`: cria `<nome>.png.<aleatório>.partial` com criação exclusiva
(`"xb"`) na pasta de destino → grava → `flush` + `fsync` → verifica (D-10) e confere o SHA-256 do CR2
→ publica. No Windows `os.rename` falha se o destino existe: checagem e publicação são uma única
operação. Qualquer falha, cancelamento ou interrupção apaga o `.partial` (teste com 4 tipos de
falha e disco cheio). `limpar_parciais` remove restos de um processo de trabalho morto à força.
Espaço em disco conferido antes (limite superior do tamanho do PNG + 32 MB).
**Etapa 9:** o nome passou a `<nome>.png.<PID>-<aleatório>.partial` e a limpeza só apaga os parciais
dos PIDs que gravaram aquela foto — nunca os de outra instância do programa (D-37).

## D-15 — sRAW/mRAW — Aceita
3 dos 11 arquivos do acervo são `raw_type = Stack` (YCbCr da câmera). A LibRaw os converte
corretamente (ciclo validado). O relatório informa "já demosaicado pela câmera" (`algoritmo=None`)
e a escolha de algoritmo será desativada para eles na interface.
- Etapa 3: confirmado por teste — AHD e LINEAR produzem saída **idêntica bit a bit** em sRAW.
- Os dados chegam em RGB da câmera **sem balanço**; a LibRaw aplica o balanço uma única vez.
  O branco é o teto do **verde** (D-16), que passa do branco de tabela 16383 (5D III até 17548,
  80D até 19281).
- Limitação (`s25`): na mesma cena (5D III RAW/mRAW/sRAW), o sRAW sai cerca de 13% mais escuro que o
  RAW — o formato não informa o fator de escala exato do Y saturado, e o AeroRAW não aplica fator
  estimado (seria um ajuste de exposição).

## D-16 — Nível de branco (ponto de saturação) — Aceita (Etapa 3)
Implementação: `core/white_level.py`. Evidência: `spikes/s20`–`s25`, `s31`; testes em
`tests/unit/test_white_level.py` e `tests/integration/test_revelacao_corpus.py`.

**Problema (medido):**
- **Branco de tabela da LibRaw** acima do corte real em várias câmeras: 5DS R 15510 vs 14733;
  2000D 16383 vs 15302; 7D a ISO 1250 13584 vs 12651. Áreas estouradas saem **magenta**: nos blocos
  saturados no sensor, o menor canal fica em **0,898** (2000D) e **0,885** (7D) do maior.
- Em outras, **abaixo** do corte real: 60D 12279 vs 13584 → dados reais cortados (3,6× mais pixels
  no máximo, meia resolução).
- **Branco registrado pela câmera** (`SpecularWhiteLevel`/`linear_max`): abaixo do corte real nas 6
  câmeras com corte observável; usá-lo cortaria até ~15% das altas luzes. Hipótese da Etapa 2
  (usar o branco da câmera) **refutada**.
- **Ajuste automático da LibRaw** (`adjust_maximum_thr=0,75`): usa o pixel mais claro da foto como
  branco. Numa foto sem áreas estouradas (6D Mark II), clareia **+19,9%** com base em um pixel.

**Regra adotada** (determinística, só com os dados do próprio arquivo):
1. Se há evidência de corte — acúmulo estreito no topo do histograma, exato (5D III) ou "suave"
   espalhado por ~35 níveis (6D), ou pico isolado sobre fundo denso (60D, 70D) — o branco é o
   **início do acúmulo** (até 3 níveis abaixo do corte, ≤ 0,02% da escala).
2. Sem corte: **branco de tabela**; se uma quantidade relevante de pixels (≥ 64 e ≥ 0,001%) está
   acima dele, sobe até um quantil robusto (≤ 1 pixel por milhão acima). **Nunca clareia** a imagem:
   cortes abaixo de meia escala são rejeitados.
3. Bayer: menor corte entre os 4 sítios do padrão. sRAW/mRAW: só o verde (D-15).
4. `user_sat` = branco − menor preto (a LibRaw subtrai o preto antes, `s21`); `adjust_maximum_thr=0`.

**Validação** (`s31`, 28 CR2 de 23 câmeras): corte detectado em 350D, 5D III (RAW, mRAW, sRAW), 5DS R,
5D IV, 2000D, 60D, 6D, 70D, 7D, 7D II, 100D, G1 X, G5 X, S95; branco de tabela (sem corte) em 1100D,
20D, 40D, 5D, 5D II, 6D II, G12, G7 X; dados acima da tabela no 80D sRAW. Regressão com os valores
dos 11 arquivos do acervo em teste.

**Efeito comprovado em teste:** altas luzes saturadas exatamente neutras (razão 1,0000) no 2000D e
no 7D; 6D II igual ao branco de tabela; 60D e 80D sRAW sem perda dos dados acima da tabela.

**Limitação:** num arquivo sem nenhuma área estourada e com branco de tabela errado para cima, a
imagem sai levemente mais escura que o possível — preferível a clarear por conta própria.

## D-17 — Acervo de testes — Aceita
11 CR2 de 9 câmeras (8–50 MP; RAW, mRAW, sRAW, Dual Pixel RAW), **CC0** do raw.pixls.us, com hashes
conferidos com o repositório. `tools/baixar_corpus.py` recria o acervo. A Etapa 3 acrescentou 2000D,
7D (ISO 1250), 60D e 6D Mark II, que exercitam os casos críticos de D-16. Lacunas: retrato real
(orientação ≠ 1), GPS, arquivo corrompido real.

## D-18 — Distribuição — Provisória (Etapa 10)
PyInstaller em modo *onedir* (não *onefile*: extração a cada execução é lenta e gera falsos
positivos de antivírus) para a versão portátil; Inno Setup para instalador por usuário, sem
administrador e sem inicialização automática. Avaliar Nuitka. Sem certificado de assinatura de código,
o SmartScreen exibirá aviso.

## D-19 — Área exportada: recorte oficial da câmera — Aceita (Etapa 3)
- **Padrão: o mesmo enquadramento do JPEG da câmera** (aceito pelo usuário ao autorizar a Etapa 3).
  A área visível completa da LibRaw (alguns pixels a mais nas bordas; 5D III 5796×3870 contra
  5760×3840) fica como opção do Modo Personalizado.
- **Fonte do recorte: bordas do sensor registradas pela Canon** (`SensorLeft/Top/Right/BottomBorder`,
  inclusivas, lidas pelo ExifTool). Coordenadas na área visível: x = esquerda − `left_margin`,
  y = topo − `top_margin`, largura = direita − esquerda + 1.
- Evidência (`s33`): as bordas da Canon produzem exatamente o tamanho do JPEG da câmera em **25 de 25**
  CR2 (23 modelos). O recorte da LibRaw (`sizes.crop_*`) erra **1 pixel** em 350D, 1100D, 2000D, 20D,
  40D e 5D, e está **errado** na PowerShot G12 (3:2 em vez de 4:3).
- Teste: nos 11 arquivos do acervo (inclusive sRAW/mRAW) o recorte = `ExifImageWidth × ExifImageHeight`.
- Cascata com aviso no relatório: bordas da Canon → recorte da LibRaw → área visível completa.

## D-20 — Detecção de arquivos inválidos/corrompidos — Aceita (Etapa 2)
Duas camadas: (1) `core/cr2_structure.py`: assinatura CR2, todos os IFDs e blocos dentro do arquivo,
bloco RAW com marcadores JPEG FFD8/FFD9; (2) descompactação pela LibRaw.
- A camada 1 é necessária: a LibRaw **aceita sem erro** um CR2 sem os 2 últimos bytes (`s12`).
- Corrupções aleatórias no fluxo RAW (`s13`, 350D, 20 casos por tamanho): 16 e 512 bytes → 20/20
  detectadas; 1 byte → 18/20.
- **Limite:** o CR2 não tem soma de verificação; 2 alterações de 1 byte mudaram pixels sem nenhum
  erro. A interface não deve prometer "arquivo íntegro", e sim "decodificado sem erros".
- Falsos positivos: **nenhum** em 25 CR2 reais de 23 câmeras (7 do acervo + 18 de `s17`).

## D-21 — Leitura rápida × completa — Aceita (Etapa 2)
No rawpy 0.28 só `sizes`, `color_desc` e `num_colors` vêm do cabeçalho; níveis, balanço, `other`,
`raw_type` etc. **descompactam o sensor implicitamente** (e um `unpack()` posterior falha).
- `ler_dimensoes` (1–2 ms) para listar a fila; não detecta corrupção nos dados.
- `ler_info_sensor` (0,4–2,3 s) descompacta e valida os dados.
- Um teste impede que a leitura rápida volte a descompactar.

## D-22 — Ordem do pipeline e uso de memória — Aceita (Etapa 3)
`core/pipeline.revelar`: LibRaw (linear, 16 bits, sem rotação) → LibRaw liberada → recorte (visão) →
curva do perfil por LUT **sobre o próprio array**, em faixas de 256 linhas → orientação (visão) →
estatísticas em faixas. Nenhuma cópia integral extra da imagem; o resultado pode ser uma visão não
contígua (o codificador PNG e o hash trabalham por faixas).
- Teste: a saída é **pixel a pixel** igual à saída linear da LibRaw com os mesmos parâmetros,
  recortada e codificada pela LUT — nenhum outro ajuste.
- Determinismo: o mesmo SHA-256 dos pixels em execuções repetidas, no processo de trabalho e no
  processo dos testes.
- `core/hashing.sha256_pixels`: SHA-256 dos pixels em ordem de linhas, uint16 little-endian,
  independente da disposição na memória — base da comparação "antes da gravação × PNG decodificado".

## D-23 — Conversão de cor pela matriz da LibRaw — Aceita (Etapa 3)
A LibRaw converte câmera → espaço de saída em linear; não reimplementamos a matriz em ponto flutuante.
- Evidência: ajustando por mínimos quadrados a matriz sRGB → Adobe/ProPhoto sobre os pixels da LibRaw
  e comparando com a derivada dos colorantes dos perfis ICC: maior diferença de coeficiente
  **0,00008** (5D III, 350D, 7D); discrepância p99 de **0,0015–0,0027%** do fundo de escala (teste
  automatizado no 350D).
- Consequência aceita: valores fora do gamut são cortados em 0/65535 no espaço escolhido (D-08).
- **Etapa 9, de ponta a ponta:** nos PNG finais (curva + perfil incorporado, lidos por um leitor de
  ICC independente), ProPhoto × Adobe × sRGB: ΔE2000 média 0,004–0,008, p99 ≤ 0,030, máximo ≤ 0,074
  (350D e 7D ISO 1250). Teste permanente em `test_auditoria_corpus.py` (D-37).

## D-24 — Altas luzes — Aceita (Etapa 3)
- **Recortar** (`HighlightMode.Clip`, padrão): áreas estouradas ficam brancas e neutras. Canais com
  multiplicador de balanço > 1 atingem o máximo um pouco antes do sensor (`s26`: ≤ 0,23% dos pontos
  não saturados).
- **Preservar sinal** (`Ignore`, Modo Personalizado): nenhum canal passa do máximo, mas a imagem fica
  ~1 EV mais escura (350D: média codificada 0,663× e pixels no máximo de 1,26% para 0,039%) e áreas
  estouradas podem ficar rosadas. Útil para edição posterior.
- Blend/Reconstruir não são oferecidos: inventam cor nas áreas estouradas (dado que o sensor não
  registrou), contrariando a regra de nenhuma correção estética.

## D-25 — Orientação por visão do NumPy — Aceita (Etapa 3)
Revela-se com `user_flip=0`, recorta-se e então gira-se com `core/geometry.orientar` (bit 1 =
espelho horizontal, bit 2 = vertical, aplicados antes; bit 4 = transposição).
- Evidência: `s30` e teste automatizado — nos **8 códigos** (cópias com EXIF Orientation 1–8), o
  resultado é **idêntico bit a bit** à rotação feita pela própria LibRaw; no pipeline, a revelação
  de uma cópia com Orientation=6 é idêntica à revelação original girada.
- Ganho: nenhuma cópia da imagem; o recorte é aplicado nas coordenadas do sensor, sem conversão.

## D-26 — Estimativa e verificação de memória — Aceita (Etapa 3)
Estimativa conservadora do pico do processo de trabalho: 80 MB + fator × pixels do sensor × 1,15.
Fator: Bayer conforme o algoritmo (15,3–46,9 bytes/pixel, `s07`); sRAW/mRAW **22,4**. Verificada
após a descompactação (quando o tipo é conhecido), descontando a memória já ocupada pelo processo;
se faltar memória, `MemoriaInsuficiente` com mensagem em português (o usuário pode optar por seguir).

Medido na Etapa 3 (processo de trabalho novo, só a revelação; base do processo 36 MB):

| Arquivo | Algoritmo | Estimativa | Pico medido |
|---|---|---|---|
| 350D (8 MP) | AHD / AAHD | 217 / 501 MB | 161 / 416 MB |
| 2000D (24 MP) | AHD / AAHD | 494 / 1350 MB | 408 / 1172 MB |
| 5D III (22 MP) | AHD | 472 MB | 383 MB |
| 6D Mark II (26 MP) | AHD | 532 MB | 439 MB |
| 5D IV (30 MP) | AHD | 605 MB | 503 MB |
| 5DS R (50 MP) | AHD | 964 MB | 822 MB |
| 5D III mRAW / sRAW, 80D sRAW | — | (fator 22,4) | 257 / 153 / 163 MB |

Contraprova: com o fator Bayer aplicado ao mRAW, a estimativa (255 MB) ficou **abaixo** do pico real
(257 MB) — motivo do fator próprio. Teste automatizado: pico ≤ estimativa no mRAW e no 5DS R.

**Etapa 8:** a fila passa a usar o tipo previsto pela lista (`SRAWQuality` lido pelo ExifTool: 0 ou
ausente = Bayer; 1 ou 2 = reduzido) em vez do pior caso; a previsão conferiu com o tipo real nos 16
CR2 disponíveis. Foto ainda não lida continua com o pior caso. A revelação confere de novo com o tipo
real. Falta de memória dentro da LibRaw 0.22 chega como `LibRawMemPoolOverflowError` (medido com
limite de memória): agora traduzida como `MemoriaInsuficiente`, o que aciona a repetição sozinha da
fila (D-34).

## D-27 — Nomes duplicados — Aceita (Etapa 4)
- **Renomear (padrão):** `foto.png` → `foto (1).png`, `foto (2).png`… — nunca perde trabalho e nunca
  "faz nada em silêncio" numa segunda conversão com outras opções.
- **Pular:** verificado ANTES da revelação (não gasta tempo) e de novo na publicação.
- **Substituir:** só por escolha explícita do usuário (requisito "nunca sobrescrever sem autorização").

## D-28 — Relatório técnico por conversão e metadados lidos de volta — Aceita (Etapa 5)
- **Leitura de volta antes da publicação:** o `.partial` é lido pelo ExifTool (leitor independente
  do nosso codificador) e conferido: dimensões, 16 bits, RGB, descrição do perfil ICC ('ROMM',
  'A98C', 'sRGB', extraída do próprio perfil); com EXIF, também Orientation=1, dimensões EXIF,
  ColorSpace coerente e Make/Model/DateTimeOriginal iguais aos do CR2; sem EXIF, nenhuma tag
  IFD0/ExifIFD pode aparecer. Qualquer divergência → `FalhaVerificacao` → nada publicado.
  Custo medido: ver QUALITY_REPORT (Etapa 5).
  **Etapa 9:** DateTimeOriginal só é conferida quando a do CR2 é uma data válida; a inválida ou
  desconhecida (relógio nunca ajustado) fica registrada na evidência (D-37).
- **Itens com evidência:** cada conferência registra nome, resultado (aprovado / não se aplica) e a
  evidência medida (SHA-256, versões, contagens). "Não se aplica" sempre traz o motivo (PSNR/SSIM
  num ciclo sem perdas; EXIF desligado pelo usuário).
- **Profundidade efetiva:** mais de 256 níveis distintos em cada canal prova que não houve etapa de
  8 bits no caminho; imagens com poucos tons ficam como "não conclusivo", nunca como aprovadas.
- **Formato:** um dicionário (`core/relatorio.montar_relatorio`) com chaves em português e
  `versao_formato`; JSON para o histórico local (`%LOCALAPPDATA%\AeroRAW\relatorios`, gravado de
  forma atômica e sem sobrescrever) e texto legível em pt-BR para a interface. Falhas, arquivos
  pulados e cancelamentos também geram relatório (`relatorio_de_falha`).
- **Ambiente registrado:** versões do AeroRAW, Python, rawpy, LibRaw, NumPy, zlib, OpenCV/libpng,
  ExifTool e do Windows — o mínimo para reproduzir uma conversão.
- **Parâmetros fixos no JSON:** o relatório inclui `_PARAMETROS_FIXOS` da LibRaw, como evidência
  verificável de que não há ajuste automático (brilho, ruído, nitidez).
- **Quem grava:** por ora, `tools/converter.py`; na Etapa 7 a fila/histórico passa a gravá-lo.

## D-29 — Métricas de comparação e regressão de pixels — Aceita (Etapa 5)
- **Onde PSNR/SSIM se aplicam:** só entre DUAS conversões (outra versão, outro algoritmo, outro
  computador). Entre a revelação e o PNG a exigência é igualdade bit a bit; RAW × PNG nunca.
- **PSNR** com pico 65535 sobre os 3 canais. **SSIM** de Wang et al. (janela gaussiana 11×11,
  σ=1,5, K1=0,01, K2=0,03, L=65535), média dos canais, **excluindo a faixa de 5 pixels da borda**
  (convenção do código original e do scikit-image). Primeira versão incluía a borda e divergia do
  scikit-image em até 1,6·10⁻⁴; corrigida, coincide até ~10⁻¹⁵ (QUALITY_REPORT, Etapa 5).
- **Memória:** cálculo em faixas de 256 linhas com margem de 8 (≥ raio 5): resultado idêntico ao
  da imagem inteira (teste com faixas de 1 a 10 000 linhas).
- **scikit-image não é dependência:** foi usado uma vez, em ambiente separado, como referência;
  os valores ficam congelados no teste com imagens determinísticas (LCG próprio, sem depender do
  gerador do NumPy).
- **Regressão:** `tests/regressao/referencias.json` guarda o SHA-256 dos pixels dos 11 CR2 do
  acervo no Modo Fidelidade Máxima, com o ambiente que os gerou. Gerado só por
  `tools/gerar_referencias.py` (que se recusa a substituir sem `--substituir`). Mudança de
  referência = decisão registrada, depois de medir a diferença com `tools/comparar.py`.

## D-30 — Arquitetura e comportamento da interface — Aceita (Etapa 6)
- **Dois canais** (`ui/executor.Canal`: uma linha de execução + um processo de trabalho cada):
  "leve" (lista e prévia, com prioridade para a foto selecionada; o processo é encerrado após 20 s
  ocioso) e "pesado" (conversão e comparação; processo encerrado após CADA tarefa, devolvendo a
  memória). A janela nunca chama a LibRaw.
- **Relatório gerado no processo de trabalho** (`converter_com_relatorio`), também nas falhas. Se o
  processo cair, a janela apaga o `.partial` e pede o relatório de falha a um processo novo.
- **Fechar durante a conversão:** pergunta antes; mata o processo, apaga o `.partial`.
- **Substituir** pede confirmação a cada arquivo existente e **nunca é lembrado** entre sessões.
  "Converter com pouca memória" também vale só na sessão.
- **Modos fixos** mostram os valores efetivos com os controles travados; destino e nomes duplicados
  valem em todos (não afetam pixels). Compressão e metadados só no Personalizado, como na
  especificação.
- **Temas:** Aero claro, Aero escuro e Simplificado, só com QSS (sem desfoque nem janela
  transparente); contraste de texto ≥ 4,5 conferido por teste; ícones originais desenhados com
  QPainter (nenhum recurso gráfico de terceiros); fonte Segoe UI (D-11). **Aparência revista em D-38**;
  a restrição "sem desfoque nem janela transparente" deixa de valer na Etapa U2, por decisão do usuário.
- **Diálogos destruídos ao fechar** e referências soltas no canal: achados por medição de memória
  (a janela chegava a 264 MB depois de duas comparações).

## D-31 — Imagens para a tela — Aceita (Etapa 6)
- **Lista e prévia:** JPEG embutido pela câmera (3–70 ms; presente nos 11 do acervo, `s37`), com a
  orientação aplicada por nós. A interface avisa que NÃO é a revelação; nunca é fonte da conversão.
- **Comparação:** revela o CR2 com as mesmas opções e decodifica o PNG pela libpng. A igualdade é
  decidida pelo SHA-256 de todos os pixels; só se divergirem, PSNR/SSIM são calculados (D-29).
  Detalhe a 100% em 9 regiões pré-calculadas (evita revelar de novo a cada clique).
- **Cores na tela:** perfil → sRGB pelo motor do Qt (`QColorSpace`), a partir de 16 bits; o lado do
  PNG usa o perfil lido do próprio arquivo. Máximo 1/255 contra a LittleCMS nos 3 perfis (`s36` e
  teste). Supõe monitor sRGB.
- **Redução** por média de blocos em NumPy (só para exibição; o PNG não é redimensionado).

## D-32 — Espera do processo de trabalho — Aceita (Etapa 6)
- `ProcessoTrabalho.executar` espera a resposta **ou** o fim do processo
  (`multiprocessing.connection.wait` com o *sentinel*). Esperando só pelo canal, um filho morto ainda
  durante a partida não gerava EOF no Windows e o pedido ficava preso até o tempo limite
  (reproduzido pelo teste de `Canal.parar`; corrigido e conferido com mortes em 8 instantes).
- `interromper()` mata o filho sem esperar a trava; quem aguarda recebe `FalhaProcessoTrabalho`.

## D-33 — Progresso e cancelamento cooperativo — Aceita (Etapa 7)
- `core/progresso.py`: a conversão informa a etapa e consulta o pedido de cancelamento em pontos em
  que parar não deixa nada no destino (inclusive a cada faixa do PNG). O último ponto vem logo antes
  da publicação: pedido posterior não desfaz um PNG já verificado, e a foto conta como convertida.
- O pedido segue por um canal de mão única, separado do canal de respostas. Um `Event` do
  `multiprocessing` foi descartado: matar o filho enquanto ele segura a trava interna poderia travar
  o processo principal.
- A revelação da LibRaw não é interrompível. Sem resposta em 5 s, o processo é encerrado e os
  parciais apagados (insistindo por até 3 s). Medido na 5DS R: 0,8–3,8 s fora da revelação;
  6,2 s durante a revelação (encerramento forçado).
- **Etapa 8 — trechos encerráveis:** trechos em que nada foi gravado no destino (hoje: a revelação)
  ficam dentro de `progresso.encerravel()`. Enquanto o trecho está aberto, uma linha de vigia do
  próprio processo de trabalho consulta o pedido a cada 50 ms e encerra o processo
  (`os._exit(0xAE)`); o principal traduz esse código em `ConversaoCancelada`. A decisão é do próprio
  filho (que sabe que está no trecho), nunca do principal por uma mensagem atrasada. Medido no 5DS R:
  **31–94 ms** em três pedidos durante a revelação (antes: 6,2 s).
- As frações são aproximadas (pesos fixos por etapa) e nunca andam para trás.

## D-34 — Fila de conversão em lote — Aceita (Etapa 7)
- `jobs/fila.py`, sem Qt. Um processo por foto, encerrado ao terminar. Uma falha não para a fila.
- Paralelismo padrão 1, máximo 4. Acima de 1, outra foto só entra se a soma das estimativas de
  memória (D-26) mais 512 MB couber na RAM livre; a ordem da lista é mantida. Falta de memória com
  companhia: uma única repetição, sozinha.
- Duas fotos com o mesmo destino nunca rodam juntas (a limpeza de um `.partial` apagaria o do outro).
- "Substituir" vale só para os arquivos que existiam quando o usuário autorizou; PNG gerado pelo
  próprio lote e arquivo surgido depois da pergunta são preservados (renomeia).
- Pastas: varredura recursiva no processo de trabalho, sem seguir links ou junções, ignorando a
  lixeira, até 5000 fotos por importação.
- "Converter todas" pula o que já saiu com as mesmas opções e cujo PNG ainda existe.
- As opções são fixadas no início do lote (o painel fica desativado até o fim).
- **Etapa 8:** cada conversão recebe `nucleos = núcleos da máquina ÷ conversões simultâneas`
  (mínimo 1), para as linhas de execução de várias conversões não disputarem a mesma CPU; o
  resultado não depende disso (teste). A estimativa usa o tipo do RAW (D-26).

## D-35 — Histórico local — Aceita (Etapa 7)
- SQLite (`historico.db` na pasta de dados): um resumo por conversão tentada, com o caminho do
  relatório JSON completo. Fotos canceladas antes de começar não entram.
- Ordem pela data e hora de início (a mostrada), não pela de gravação.
- Falha no histórico não vira falha de conversão; banco ilegível é informado e **não** é apagado.
- "Limpar histórico" apaga só as linhas: PNGs, CR2 e relatórios JSON ficam.

## D-36 — Paralelismo dentro da conversão e memória — Aceita (Etapa 8)
Perfil antes da etapa (5D Mark III, 22 MP, 15,1 s): gravação 7,4 s (49%), revelação 3,1 s (LibRaw
~1,8 s + curva 0,5 s + estatísticas 0,9 s), ExifTool 2,7 s em 4 partidas, verificação 1,4 s. Só a
LibRaw é sequencial por natureza; o resto roda em C que solta o GIL (zlib, NumPy, hashlib).
- **Linhas de execução, não processos:** a imagem não é copiada entre processos e a memória extra
  fica limitada pela janela de tarefas em andamento (`core/paralelo.em_ordem`). Núcleos: os da
  máquina, até 8; com conversões simultâneas, divididos entre elas (D-34).
- **Regra:** o resultado nunca depende do número de núcleos. O PNG é dividido em segmentos fixos de
  ~4 MB (técnica do pigz, D-05); as estatísticas são somas e uniões por faixa. Testes com 1 a 8
  linhas e faixas de 1 linha até a imagem inteira; regressão dos 11 CR2 com SHA-256 idêntico.
- **Sobreposição:** com as dimensões finais conhecidas antes de revelar (`pipeline.planejar`), o
  bloco EXIF (ExifTool, ~1 s) é gerado durante a revelação; a leitura de volta dos metadados e o
  SHA-256 dos pixels correm junto com a decodificação pela libpng. Se a revelação discordar do
  plano, o bloco é refeito (nunca aconteceu nos 16 CR2; a regressão confere o plano).
- **Cancelamento:** trechos encerráveis (D-33): 6,2 s → 31–94 ms durante a revelação de 50 MP.
- **Processo de trabalho:** prioridade abaixo do normal (a janela e o resto do Windows continuam
  fluidos com todos os núcleos ocupados) e Job Object com "encerrar ao fechar": um ExifTool
  ocupado morre junto com o processo encerrado à força (contraprova sem o Job: 2 de 2 processos do
  ExifTool continuaram vivos).
- **Memória:** `OPENBLAS_NUM_THREADS=1` (a OpenBLAS reservava ~30 MB por núcleo em cada processo e o
  AeroRAW não faz álgebra linear); verificação lendo o PNG mapeado (D-13). O paralelismo não
  aumentou o pico: as faixas são de 1–2 MB e a janela tem no máximo núcleos + 1 tarefas.
- **Resultado:** 22 MP 15,1 → 5,5 s; 50 MP 28,5 → 11,9 s; 18 MP em retrato 11,1 → 4,6 s; pixels
  idênticos (SHA-256) aos da versão anterior nos três e nos 11 da regressão.
  Detalhes: `docs/PERFORMANCE_REPORT.md`.
- **Janela sem NumPy/rawpy — descartado:** a janela abre com 101 MB de conjunto de trabalho e fica
  em 110 MB com 16 fotos (meta ≤ 120 MB, D-13); o que pesava era a memória comprometida da
  OpenBLAS (407 → 57 MB privados ao abrir, contraprova na mesma máquina), já resolvida. Tirar o
  NumPy da janela exigiria reescrever a conversão das imagens para a tela sem ganho medido.
- **Lista em grupos:** primeiro grupo de 4 (miniaturas aparecem logo), depois 12 (a prévia pedida
  pelo usuário não espera muito). Um grupo que falha inteiro (processo caiu, tempo) é relido foto a
  foto. 300 fotos: 158 → 60 s.

## D-37 — Auditoria de segurança e robustez — Aceita (Etapa 9)
Achados medidos e o que foi decidido para cada um (números completos no QUALITY_REPORT, Etapa 9):
- **Fuzzing permanente:** `tools/fuzz_cr2.py` gera cópias danificadas reproduzíveis (semente fixa) e
  passa cada uma pela lista e pela conversão no processo de trabalho. Violação = exceção não tipada,
  `.partial` restante, CR2 alterado ou ExifTool órfão. Quedas e travamentos da LibRaw são aceitos
  SÓ isolados no processo de trabalho; vão para análise junto com `falha_verificacao` (um PNG
  recusado pode ser defeito da conferência — foi assim que o defeito das datas apareceu). Uma
  amostra de 24 casos roda na suíte.
- **Data de captura inválida não recusa mais a foto (D-28):** com `0000:00:00 00:00:00` ou data em
  branco (relógio da câmera nunca ajustado), o ExifTool não copia a data, e a conferência exigia
  igualdade — TODA foto dessa câmera era recusada. Medido com 6 danos: o ExifTool também "conserta"
  (`14:51?02` → `14:51:02`) e inventa (`2008:05:2X` → `2008:05:02`). Regra: só a data válida no
  calendário é conferida; a inválida fica na evidência com o valor que o PNG recebeu. A data
  inventada pelo ExifTool é aceita como limitação (só ocorre com a data já danificada no CR2).
- **Parciais com o PID de quem grava (D-14):** a limpeza depois de uma queda apagava QUALQUER
  `foto.png.*.partial` da pasta — inclusive o de outra instância do programa gravando o mesmo nome
  (dois `IMG_0001.CR2` de cartões diferentes para a mesma pasta). Agora
  `foto.png.<PID>-<aleatório>.partial` e `limpar_parciais(final, pids)`; o `ProcessoTrabalho` guarda
  os PIDs que iniciou. Duas filas simultâneas gravando o mesmo nome: `IMG_0001.png` e
  `IMG_0001 (1).png`, pixels iguais à referência, nada sobrescrito.
- **Ambiente do ExifTool:** sem variáveis `PERL*` e com a pasta de trabalho no próprio ExifTool.
  Medido: `PERL5OPT` no ambiente do usuário (resto de outra instalação de Perl) fazia TODA chamada
  falhar; `PERL5LIB` fazia o Perl embutido carregar e EXECUTAR um módulo de outra pasta. Ao esgotar
  o tempo, o `exiftool.exe` leva junto o `perl.exe` (0 processos restantes, chamada volta em 2,0 s).
  O Perl embutido (5.32.1) não tem "." no `@INC`; `-config ""` impede arquivo de configuração.
- **Caminhos longos:** com `LongPathsEnabled = 0` (padrão do Windows, o desta máquina), nada acima
  de 259 caracteres abre. O Windows dizia "arquivo não encontrado" para uma foto que existe, e um
  destino em que o PNG cabia mas o `.partial` (~25 caracteres a mais) não só falhava depois da
  revelação. Agora `errors.caminhos_longos_ativos()` pergunta ao próprio Windows
  (`RtlAreLongPathsEnabled`), as mensagens dizem o que fazer e `gravacao.conferir_comprimento`
  recusa o destino antes da revelação. Suporte a caminhos longos (prefixo `\\?\` em todas as
  bibliotecas) não foi implementado: LibRaw, ExifTool e OpenCV precisariam ser verificados um a um.
- **Nomes difíceis convertem:** emoji e outros alfabetos, nome começando com "-", `[1] #2 %20 ;&'`,
  nomes reservados do DOS (`CON`, `NUL`, `COM1`, `AUX` — o Windows 11 aceita com extensão) e CR2
  somente leitura; destino sem permissão, inexistente ou que é um arquivo → erro tipado, sem resto.
- **Sem rede, sem outros programas, sem registro:** ganchos de auditoria do Python (PEP 578) durante
  lista + conversão (processo de trabalho) e lista + conversão pela interface (processo principal):
  nenhum evento de rede, de shell ou de escrita no registro; o trabalho só inicia o ExifTool, e a
  interface só inicia o processo de trabalho. O gancho achou um `socket.gethostname()`:
  `platform.platform()` lia o **nome do computador** (que costuma conter o nome da pessoa) para
  montar a versão do Windows do relatório. Trocado por `sys.getwindowsversion()`; o texto continua
  `Windows-11-10.0.26200`. Varredura do código: nenhum módulo de rede, `winreg` ou `QSettings`.
- **Relatório do histórico é dado de fora:** fica na pasta do usuário e pode ter qualquer conteúdo.
  300 mutações de um relatório real acharam um `AttributeError` que escapava da interface. Agora
  qualquer falha ao ler ou montar vira aviso ("não pôde ser lido"), o diálogo lê tudo antes de
  existir (nada pela metade preso à janela), arquivos acima de 4 MB não são lidos na linha da
  interface (um relatório real tem ~6 KB) e o texto é mostrado sempre como texto puro.
- **Cor de ponta a ponta (D-23):** o mesmo CR2 em ProPhoto, Adobe e sRGB, lido pelo perfil
  incorporado em cada PNG com um leitor de ICC independente (conferido contra a LittleCMS):
  ΔE2000 máximo 0,074 entre os espaços nos pixels que nenhum cortou (diferença perceptível ≈ 1).
- **Preto em ISO alto:** o preto da LibRaw é a média da área mascarada do sensor com diferença
  ≤ 1,01 DN (arredondamento do valor inteiro) de ISO 100 a 3200 — 4 fotos do usuário em ISO 3200.

## D-38 — Fundação visual Aero UI Kit — Aceita (Etapa U1)
Reformulação pedida pelo usuário, com `aero-ui-kit/` como referência **visual** (não de layout).
- **Nada do kit é copiado para o programa:** nem fontes, nem imagens. O kit avisa que não comprova
  licença de redistribuição. Orbes, símbolos, logo e setas são desenhos próprios, feitos por código a
  partir das medidas e cores do manual.
- **Orbes** (`ui/aero/orbes.py`): só os quatro materiais do kit, cada ação sempre com o mesmo, em
  todas as telas (`icones.MATERIAL`): Lima = converter/concluído; Safira = adicionar/foto/pasta;
  Âmbar = cancelar/atenção; Obsidiana = utilidades. "Erro" é uma placa vermelha, e não um orbe: o kit
  não tem orbe vermelho, e a forma diferente ajuda quem não distingue as cores.
- **CSS → QPainter:** sombra com desfoque B é uma gaussiana de sigma B/2 (perfil `erfc` num disco);
  `radial-gradient(ellipse)` tem raios = lado mais distante × √2. Conferido contra o CSS do kit
  desenhado pelo Firefox; 15 pontos por material ficam fixados em `tests/unit/test_aero.py`.
- **Cores só em `ui/aero/tokens.py`**, com os pares de contraste conferidos por teste. Um desvio do
  kit: o texto-guia dos campos no tema claro passou de `#526B80` (4,47:1) para `#4E667B` (4,81:1).
- **Fundo das fotos cinza neutro (R=G=B)** nos três temas, apesar do azulado do kit: cor ao redor da
  foto altera a percepção das cores dela.
- **Fonte: Segoe UI** (decisão do usuário; Frutiger é comercial, D-11). Três fatos medidos:
  1. `app.setFont` só alcança componentes criados DEPOIS dela. Antes, quase toda a janela ficava na
     fonte padrão do Qt. Agora o tema é aplicado antes de construir a janela.
  2. Listas, cabeçalhos e menus recebem uma fonte própria do Windows (neste computador, personalizada).
     Por isso família e tamanho também vão na folha de estilo.
  3. No Windows 11, o peso 700 da Segoe UI vira "Segoe UI Black". O destaque é sempre 600.
- **Movimento:** 220 ms, só durante a interação; em repouso não há temporizador nem objeto de animação.
  Respeita "Efeitos de animação" desligado no Windows.
- **Foco:** anel só quando vem do teclado.
- **Simplificado:** discos chapados e sem gradientes; o logo é o mesmo nos três temas.
- **Descartado do kit** por não servir a um conversor: navegação voltar/avançar, busca, segundo logo,
  barra de situação decorativa, menu Iniciar.
- **Aprovado para as próximas etapas:** vidro em três modos (desfoque = padrão; translúcido; opaco), com
  queda automática para opaco quando a transparência do Windows está desligada (U2); doca de vidro
  embaixo para converter/progresso/resultado (U3).
- **Protótipo do vidro (medido, ainda fora do programa):** manter os estilos nativos da janela e
  responder a `WM_NCCALCSIZE`, sem `FramelessWindowHint` (que a torna *layered*). Maximizar, restaurar
  e minimizar funcionaram; 120 redimensionamentos a 10,8 / 11,2 / 10,7 ms cada (nativa / translúcida /
  desfoque), mesma memória. Não testados: encaixe arrastando, vários monitores, Windows 10.

## D-39 — Moldura Aero e modos de vidro — Aceita (Etapa U2)
- **A janela continua sendo do Windows.** Todos os estilos nativos ficam; só a área da barra de título passa
  a ser nossa (`WM_NCCALCSIZE` devolve 0) e `WM_NCHITTEST` diz ao sistema o que há em cada ponto. Mover,
  redimensionar, encaixar, animações e Alt+Espaço são feitos pelo Windows, não imitados.
  `FramelessWindowHint` foi recusado: tira estilos e torna a janela *layered*.
- **Botão maximizar = `HTMAXBUTTON`**, como a Microsoft pede para o Windows 11 mostrar o menu de encaixe.
  Consequência: ele recebe mensagens do Windows, e não eventos de mouse do Qt (`_mouse_no_maximizar`).
- **Botão direito no título:** sem a barra nativa o Windows não abre mais o menu do sistema; aberto por
  `GetSystemMenu`/`TrackPopupMenu`.
- **Transparência exige `DwmEnableBlurBehindWindow` com região vazia** (documentada). Sem ela, o compositor
  mostra a janela sobre PRETO, mesmo com `WA_TranslucentBackground` (medido). Desligar o desfoque desfaz o
  pedido; por isso ele é refeito.
- **Desfoque: `SetWindowCompositionAttribute`, NÃO documentada.** É a única que desfoca a área de trabalho
  atrás de uma janela comum com a nossa cor por cima. Riscos aceitos: pode mudar ou sumir. Se faltar ou
  recusar, o modo vira "sem desfoque" e o motivo é mostrado. A leitura do título nunca depende dela: os
  oito halos brancos do kit garantem ≥ 4,5:1 até sobre preto (teste).
- **Troca automática para opaco:** transparência desligada no Windows, alto contraste, Área de Trabalho
  Remota, economia de bateria ou tema Simplificado. O seletor mostra o modo que está VALENDO e a dica explica
  o motivo; a escolha do usuário fica guardada e volta sozinha.
- **Preferência de transparência pela API oficial** (`UISettings.AdvancedEffectsEnabled`, por ctypes), e não
  pelo registro, que a interface nunca toca (Etapa 9). Custo: 18 ms na primeira consulta, 25 µs depois.
- **Opacidade de grupo sem imagem auxiliar:** as camadas são compostas opacas direto na janela e o conjunto
  recebe os 60% por `DestinationIn`. Só a borda é pintada; mudança só no interior não redesenha a moldura.
- **Pixels inteiros:** em escala fracionada as linhas de fora seguem o tamanho real da janela
  (`GetClientRect`) e as de dentro, o interior como o Qt o arredonda. Sem isso a linha interna sumia em 4
  de 11 tamanhos a 125%.
- **Desvios do kit:** linha do conteúdo em cor fixa (`#414242`) para não variar com o fundo; sem foco, estrias
  e luzes a 50% e fechar sem vermelho (o kit não define esse estado); cantos retos no Windows 10, quando
  encaixada e quando maximizada; maximizada, o botão fechar encosta no canto da tela.
- **Diálogos** continuam com a moldura nativa até a U4.

## D-40 — Tela principal — Aceita (Etapa U3)
- **Organização:** barra de ações em cima (importar à esquerda; examinar e painéis à direita), lista, prévia com
  dados, opções, e a **doca de vidro** embaixo com o que está acontecendo e os botões de converter. O kit
  proíbe rodapé decorativo; a doca tem função e foi aprovada pelo usuário.
- **A doca é parte da moldura** (`Moldura.definir_doca`): a margem de baixo cresce e o mesmo desenho do vidro a
  cobre. Os 8 pixels da borda continuam livres para redimensionar.
- **Texto da doca num mostrador opaco**, nas cores do tema. Texto direto no vidro dependeria do que está atrás e
  exigiria refazer o halo a cada porcentagem. Só os rótulos fixos dos botões ficam no vidro, com o halo do título.
- **Cancelar toma o lugar dos botões de converter** durante o lote (nunca valem ao mesmo tempo).
- **Cartões de modo** são `QRadioButton` com outra pintura: grupo, setas do teclado e leitor de tela continuam.
  A cor de saída mostrada vem de `opcoes_do_modo`, não de um texto fixo que poderia divergir.
- **Ajustes recolhidos nos modos fixos**, com resumo; abertos, mostram os valores travados. "Aceitar pouca
  memória" saiu dali para "Lote e memória", porque vale em todos os modos.
- **Dados do PNG só depois da conversão.** Antes, 6 dos 11 campos mostravam apenas "—".
- **Janela estreita (< 930):** opções fechadas; abertas, ocupam o lugar da prévia. Mínimo 680 × 560 (antes 956 ×
  644): cabe na metade de uma tela de 1366.
- **Lista desenhada por um delegado** (`partes.DesenhoDaFoto`): situação colorida, selo e andamento por foto. O texto
  do item continua "nome\nsituação". Ler do modelo, não de `o.text`: ali o Qt troca a quebra de linha por U+2028.
- **Foco só depois da seleção:** uma lista sem item atual, ao receber o foco, torna o primeiro atual SEM o
  selecionar, e os botões ficavam apagados. Só aparecia com a janela ativa de verdade.
- **Aviso de término:** `QApplication.alert` (o botão na barra de tarefas pisca se o programa estiver sem foco).
- **Tema e Moldura** ficam em "Aparência", no fim das opções, até o menu do logo da U4.

## D-41 — Janelas auxiliares, mensagens e menu do logo — Aceita (Etapa U4)
- **Uma base só:** relatório, comparação, histórico, "Sobre" e mensagens herdam `auxiliares.JanelaAuxiliar`, um
  `QDialog` com a `Moldura` da janela principal e o mesmo modo de vidro. Cabeçalho, corpo e rodapé com botões.
- **Só os botões que existem:** relatório e mensagens têm apenas fechar; comparação e histórico também maximizam.
  Sem botão de maximizar, o duplo clique no título não faz nada e o menu do sistema mostra o item apagado.
- **Mensagens próprias no lugar do `QMessageBox`:** o botão diz a ação ("Substituir", "Sair", "Limpar"). Foco,
  Enter, Esc e fechar escolhem sempre o caminho seguro. Para confirmar é preciso ir até o botão da ação.
- **A pergunta de substituir mostra TODOS os arquivos**, numa lista com rolagem, com a pasta de cada um.
- **Erro inesperado:** uma mensagem por vez (um defeito que se repete não empilha janelas); se a janela própria
  falhar, o `QMessageBox` do Qt ainda aparece.
- **Menu do logo:** coluna única com tema (três amostras), moldura, histórico, destino e "Sobre". Não copia o
  menu Iniciar do kit nem repete o logo. Abre pelo logo da barra de título ou por F10.
- **Tema escuro:** existia desde a U1, mas estava escondido numa lista. Ganhou o botão Claro/Escuro na barra e
  Ctrl+T, que volta ao último tema claro usado (Aero claro ou Simplificado).
- **Comparação pelo teclado:** as setas escolhem a região ampliada.
- **Altura mínima das janelas** pela conta de `totalMinimumHeightForWidth`: o `minimumSizeHint` do Qt ignora as
  linhas a mais de um texto que quebra, e elas se sobrepunham.
- **Escolher arquivo, pasta e "Salvar como"** continuam sendo as janelas do Windows.

## D-42 — Revisão final da interface — Aceita (Etapa U5)
- **Mensagens com o número certo** ("1 foto adicionada", "3 fotos adicionadas"), por `janela._n`. Nada de "(s)": há
  teste que varre `ui/`. Decimais com vírgula também na comparação.
- **Caminho comprido** perde o começo, não o fim (`pecas.CampoDeCaminho`); com o foco, volta a ser um campo comum.
- **Título de grupo** usa a margem inteira: o Qt apaga a borda sob o retângulo do título se os dois se tocarem.
- **Escalas simuladas:** `QT_SCALE_FACTOR` sem `QT_FONT_DPI=96` aumenta a letra em cerca de 20% neste computador. Serve
  para testar folga com letra grande; para ver 100% ou 150% como são, definir `QT_FONT_DPI=96`.
- **Dados dos testes:** `conftest.dados_da_sessao` desvia `AERORAW_DADOS` desde o início da sessão. O desvio por teste
  não alcançava os preparos de módulo, e cada suíte gravava uma linha no histórico real do usuário.
- **Teste pelo executável** por Automação da Interface do Windows (nomes acessíveis), sem mouse.

---

## D-43 — Distribuição — Aceita (Etapa 10)
- **Licença MIT** (escolha do usuário, © 2026 Pedro Paulo de Lima). É compatível com as dependências porque as LGPL
  (Qt, PySide6, LibRaw) vão como DLLs separadas e trocáveis, e o ExifTool é um programa à parte. O pacote do rawpy
  usado não traz os algoritmos GPL (`DEMOSAIC_PACK_GPL2/GPL3 = False`) e o pacote gerado não contém módulos do Qt
  exclusivamente GPL.
- **Avisos e textos:** `AVISOS_DE_TERCEIROS.md` na raiz; os textos completos são copiados das bibliotecas instaladas
  para `licencas/` por `tools/montar_distribuicao.py`, que para com erro se faltar algum.
- **Versão 1.0.0**, definida em `aeroraw/__init__.py` e gravada nas propriedades do executável.
- **Pasta, não arquivo único** (mantém a decisão do executável de teste; também é o que a LGPL pede).
- **Instalador Inno Setup, só para o usuário atual** (sem administrador), em `%LOCALAPPDATA%\Programs`. Atalhos no
  menu Iniciar e, opcional, na Área de Trabalho. Nada inicia com o Windows. A desinstalação não apaga as
  configurações nem o histórico. `AppId` fixo: uma versão nova atualiza a anterior.
- **ZIP portátil** com a mesma pasta, e `SHA256SUMS.txt` para conferência.
- **Sem assinatura digital** (certificado é pago): o SmartScreen avisa na primeira execução, e o manual explica.
  Publicação na Microsoft Store fica para depois (decisão do usuário).
- **Logo** passa a ser a arte do usuário (`AeroRAW_logo.png`), preparada por `tools/preparar_logo.py` (limpa a
  transparência quase invisível, recorta e reduz para 256 px); substitui o desenho por código da U1.
- **Fora do pacote:** FFmpeg do OpenCV e `opengl32sw.dll` (a interface não usa OpenGL).
- **Repositório:** `.gitignore` exclui todo `.CR2`, o corpus do usuário e o `aero-ui-kit/` (tem fontes comerciais).

---

## D-44 — Triagem técnica: métodos, modelos e limites — Aceita (Etapas 11 e 12)
Medido com `spikes/s38_rostos_olhos.py`, `s39_nitidez.py` e `s40_triagem_prototipo.py` em 30 fotos: 19 do usuário
(`fotos_treinamento/`, locais, uma só câmera) e as 11 do acervo CC0. Os rótulos visuais ficaram fora do projeto.
A Etapa 12 implementou a triagem (`aeroraw/triagem/`, `jobs/triagem.py`). As mudanças em relação à proposta da
Etapa 11 estão no bloco **"Etapa 12"** no fim desta decisão; quando houver conflito, vale o que está lá.

- **Escopo (decisão do usuário, antes da Etapa 11):** sem nuvem. Ficam a triagem offline e, nas Etapas 14 e 15, só a IA
  local (localhost).
- **Fonte:** a prévia JPEG da câmera, por `jobs/previa.previa_camera(caminho, 2592)`, só para ANALISAR (nunca para
  converter). Com 1280, a redução por blocos de `previa.reduzir` levava cerca de 0,22 s e entregava 864 px. Com 2592
  a decodificação reduzida pela metade já cabe, e leva cerca de 0,09 s. As reduções seguintes são por
  `cv2.resize(INTER_AREA)`.
- **Rostos:** detector YuNet (`cv2.FaceDetectorYN`, já incluído no opencv-python-headless) a 1280 px. Depois,
  Face Mesh V2 (478 pontos) em cada rosto, por `cv2.dnn`. Isso não traz dependência nova de Python.
  - O recorte para a malha sai da imagem de **1280 px**, não da prévia. O `warpAffine` não filtra na redução, e o
    serrilhado fazia a malha perder rostos.
  - **Lado do recorte = 1,4 × a caixa do YuNet** e girado pela linha dos olhos. Com 1,5 a malha perdia o rosto
    da IMG_6773. Presença por margem: 1,3→1,00, 1,4→1,00, 1,5→0,55, 1,7→0,30, 2,0→0,00.
  - Só conta rosto com **presença da malha ≥ 0,9**: isso eliminou os falsos positivos do YuNet (lâmpada, tambor,
    tatuagem). Também é preciso ter **≥ 40 px entre os olhos** na prévia de 2592.
  - Rostos **relevantes** são o maior e os que têm pelo menos 60% do tamanho dele. A plateia desfocada fica de fora.
  - Segunda passada da malha, com o recorte refeito pelos pontos como faz o MediaPipe: testada e **recusada**. Não
    estabilizou a nota de piscar e fez a malha perder dois rostos.
- **Olhos fechados:** média de eyeBlinkLeft/Right do modelo de expressões do MediaPipe (52 notas; entrada: 146
  pontos da malha, em pixels). A foto é marcada se **qualquer** rosto relevante passar do limite. Sem rosto relevante,
  o resultado é **"N/A"**, sem penalizar.
  - O EAR (Soukupová e Čech, 2016) foi recusado: separou pior (um olho fechado mediu 0,216 e abertos começam em
    0,217) e não tem sentido para o olho mais distante num rosto de perfil.
- **Nitidez:**
  - Com rosto relevante, usa a medida de **Crete et al. (2007)** no miolo do maior rosto, numa escala fixa
    (40 px entre os olhos). Ela não depende da textura: pele lisa em foco deu 0,425, e o laplaciano simples
    confundia pele lisa com borrão.
  - Sem rosto, usa a **variância do laplaciano por blocos 8×8 a 640 px (percentil 90)**, depois de um
    GaussianBlur σ=0,8.
  - Crete por blocos na imagem inteira foi instável e ficou recusado.
- **Limites propostos ("Média"):** Crete < 0,345 = borrada; laplaciano p90 < 40 = borrada; piscar ≥ 0,25 = olhos
  fechados. As outras sensibilidades estão no QUALITY_REPORT (Etapa 11).
  - Atenção: os limites foram calibrados nos mesmos dados avaliados, e a folga é estreita. Com rosto, a nítida mais
    baixa deu 0,354 e a borrada mais alta deu 0,318.
  - Proposta para a Etapa 12: uma faixa "incerta" perto de cada limite, em vez de forçar sim ou não.
- **Modelos** (cerca de 6,0 MiB no total; vão para `src/aeroraw/resources/` na Etapa 12):

  | Arquivo | Bytes | SHA-256 | Licença / origem |
  |---|---|---|---|
  | `face_detection_yunet_2023mar.onnx` | 232.589 | `8f2383e4…2552fa4` | MIT, © 2020 Shiqi Yu; huggingface.co/opencv/face_detection_yunet |
  | `face_landmarks.onnx` (Face Mesh V2) | 4.920.979 | `d16e5a55…1e3e9` | Apache-2.0; conversão do MediaPipe por terceiro (huggingface fernandotonon/QtMeshEditor-facemesh-onnx) |
  | `face_blendshapes.onnx` | 1.094.706 | `37cf54d3…c66` | Apache-2.0 (NOTICE: conversão do Google MediaPipe Face Landmarker); fernandotonon/QtMeshEditor-models |

  SHA-256 completos: `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`,
  `d16e5a55e6a480284d468ee32469692464049518c311662ab3956681de31e3e9`,
  `37cf54d3ccf671f8936427437a1a0b627799e16f20439de3cc35aa189ad40c66`.
- **Pendências para a Etapa 12** (todas resolvidas, ver o bloco "Etapa 12"; as conversões ONNX acima saíram):
  - Conferir a paridade das duas conversões de terceiros contra o `mediapipe` oficial, num ambiente temporário
    fora do projeto. A página oficial do Google não informa a licença do `.task`; o Apache-2.0 vem do repositório
    do MediaPipe e do NOTICE do conversor.
  - Registrar a licença e o NOTICE em `AVISOS_DE_TERCEIROS.md` e em `montar_distribuicao._licencas`.
  - Conferir no executável empacotado que `cv2.dnn` e o `FaceDetectorYN` funcionam.
  - Cobrir a triagem com o gancho de auditoria de rede (D-37).
- **PNG já convertido** (o prompt pede suporte opcional): ainda não medido. A nitidez de origem é outra (sem a
  nitidez da câmera) e decodificar um PNG de 16 bits é lento. **Decisão do usuário (Etapa 12):** fica para depois,
  com calibração própria.

### Etapa 12 — o que mudou na implementação
- **Modelos oficiais do Google em vez das conversões ONNX de terceiros.** O OpenCV 5.1 do projeto lê os `.tflite`
  pelo `cv2.dnn.readNetFromTFLite`. Paridade medida em ambiente temporário (mediapipe 1.4.0, fora do projeto), nas
  fotos do usuário: 46 rostos na comparação ONNX × TFLite e 17 rostos achados pelo MediaPipe oficial:
  - Malha, ONNX × TFLite oficial com o mesmo recorte: diferença máxima de 0,0007 px (em 256).
  - Expressões, ONNX × TFLite com a mesma entrada: diferença < 0,00001.
  - Expressões com os pontos do MediaPipe oficial × as do próprio MediaPipe: diferença máxima de 0,00001.
  - Ponta a ponta, as diferenças vêm só do recorte, porque o detector do MediaPipe é outro. O MediaPipe oficial,
    com o mesmo limite, acharia 5 de 7 fotos de olhos fechados; o AeroRAW acha 6 de 7.

  Os modelos oficiais são menores e saem da fonte original: 3,6 MiB em vez de 6,0. Custam cerca de 5 ms a mais
  por rosto (malha: 9,9 ms contra 4,3 ms no ONNX). As conversões ONNX ficaram de fora.
- **Licença confirmada nas fichas oficiais** (PDFs em storage.googleapis.com/mediapipe-assets, idênticos aos do
  espelho litert-community): Face Mesh V2 e Blendshape V2 dizem "LICENSED UNDER Apache License, Version 2.0".
  - Usos fora do escopo, segundo as fichas: decisões críticas para a vida humana, e reconhecimento ou
    identificação. A triagem só sugere fotos para revisar.
- **Modelos em `resources/modelos/`**, com origem, SHA-256 e licenças em `LEIA-ME.md`:

  | Arquivo | Bytes | SHA-256 |
  |---|---|---|
  | `face_detection_yunet_2023mar.onnx` | 232.589 | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` |
  | `face_landmarks_detector.tflite` | 2.553.590 | `c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5` |
  | `face_blendshapes.tflite` | 955.312 | `4f36dded049db18d76048567439b2a7f58f1daabc00d78bfe8f3ad396a2d2082` |

- **Carga pelos bytes, conferidos pelo SHA-256** (`triagem/modelos.py`). Há duas razões:
  - O OpenCV do Windows não abre caminho com acentos. Medido: os dois importadores falham em
    `...\Usuário João\...`, e o programa instalado fica na pasta do usuário.
  - O arquivo conferido é o mesmo que é usado.

  Modelo ausente ou alterado dá `ModeloIndisponivel` e o pedido inteiro falha; a conversão continua.
- **Prévia sem `previa_camera`.** `jobs/triagem.imagem_da_camera` lê o tamanho do JPEG no cabeçalho e decodifica
  com a maior redução do próprio JPEG (1, 2, 4 ou 8) que ainda deixa pelo menos 2592 px. Prévias de 3456 px (350D,
  60D, 7D) são decodificadas inteiras: reduzi-las à metade, como o s40 fazia, perderia detalhe. Para as fotos do
  usuário (5184 px) o resultado é o mesmo do s40. Foto sem prévia JPEG dá `TriagemIndisponivel`.
- **Segunda medida de nitidez no rosto: a faixa dos olhos** (`medidas.faixa_dos_olhos`).
  - **Defeito achado:** uma foto de `tests/corpus_usuario` tem um rosto grande (229 px entre os olhos) e tremido
    que o Crete do miolo dava como nítido (0,409). A redução de quase 6× até 40 px apaga um tremido de poucos
    pixels.
  - **Escalas testadas:** medir o miolo na escala original, a 60 ou a 80 px não resolve. A nítida mais baixa e a
    borrada mais alta se cruzam em todas.
  - **A faixa dos olhos e sobrancelhas** (pontos da malha), na mesma escala de 40 px, separa todas as borradas da
    amostra. A folga é mínima: borrada até 0,360, nítida a partir de 0,368.
  - **Regra adotada:** a foto é **borrada** se o miolo OU a faixa ficar abaixo do limite de baixo, e **nítida**
    só se os dois passarem do de cima.
- **Faixa "incerta"** em cada medida, e três sensibilidades (`triagem/resultado.LIMITES`):

  | | Crete do miolo | Crete dos olhos | Laplaciano (sem rosto) | Piscar |
  |---|---|---|---|---|
  | Baixa | 0,29–0,32 | 0,30–0,34 | 20–30 | 0,30–0,40 |
  | Média | 0,33–0,35 | 0,33–0,37 | 35–70 | 0,22–0,28 |
  | Alta | 0,345–0,37 | 0,35–0,39 | 50–100 | 0,18–0,24 |

  Abaixo da faixa, borrada (ou olhos abertos); acima, nítida (ou fechados); dentro, incerta. Com rostos, olhos
  "fechados" basta em um rosto relevante; "incerto" vale só se nenhum estiver fechado. A nota de 0 a 100 é para
  mostrar e ordenar: 50 fica no meio da faixa da Média e usa a pior das duas medidas do rosto.
- **Medir uma vez e classificar à parte:** as medidas (`MedidasTriagem`) não dependem da sensibilidade. Trocar a
  sensibilidade só reclassifica. `triagem/resultado.py` não importa OpenCV nem NumPy (teste), para a interface
  poder usá-lo. `METODO` sobe quando uma medida muda, para invalidar resultados guardados.
- **Processo de trabalho:** `jobs/triagem.analisar_fotos(caminhos)` devolve (medidas, erro) por foto, como
  `itens_da_lista`.
  - O lote inteiro fica num trecho `progresso.encerravel`, porque não grava nada, e o cancelamento encerra na
    hora.
  - O progresso vai na etapa "triagem".
  - O resultado não muda com o número de linhas de execução do OpenCV (teste com 1 e 4) nem entre processos.
- **Calibração futura:** `tools/avaliar_triagem.py --rotulos R.json PASTAS` mede acerto, incertas, tempo e
  memória nas três sensibilidades. Os rótulos ficam fora do projeto.

---

**Recalibração (Etapa 17).** Com 36 fotos rotuladas pelo nome, subiu só o limite de cima do laplaciano (Média
110, Alta 125): borradas sem rosto mediam 87 e 97. O de baixo ficou (35 e 50): entre a borrada de 55,6 e a boa de
61 não há folga para um limite confiável. Os limites de rosto não mudaram.

## D-45 — Triagem na tela — Aceita (Etapa 13)

**Onde fica.** No painel das fotos, sem janela nova. O botão "Analisar" (Ctrl+Shift+A) fica no título da lista. O
filtro, a sensibilidade e "Converter aprovadas" só aparecem depois de a triagem ser usada, para não pesar a tela de
quem só converte. As decisões estão em `ui/triagem_na_tela.py`; a aparência, em `ui/partes.py`.

**Aprovada.** É a foto que entra em "Converter aprovadas". A sugestão do programa só tira o que ele tem certeza de
que está ruim: borrada ou de olhos fechados. A duvidosa continua aprovada e aparece como "Revisar". Converter uma
foto a mais custa tempo; deixar uma boa de fora sem avisar é pior. A foto analisada que não pôde ser julgada (sem
prévia) também fica. A foto sem análise não entra, e o programa diz quantas ficaram de fora. Arquivo inválido
nunca é aprovado.

**Marca do usuário.** A caixa no canto da miniatura, a tecla Espaço ou o menu do botão direito. A marca vale mais
que a sugestão e não muda com a sensibilidade. "Usar a sugestão do programa" a apaga. As marcas e as análises não
são gravadas em disco: valem enquanto o programa está aberto.

**Filtros.** Todas, Nítidas, Borradas, Olhos fechados e Aprovadas. O `PROMPT_NOVAS_FUNCIONALIDADES.md` chamava o
último de "Selecionadas", mas "selecionada" já é a linha marcada na lista, com um botão "Converter N selecionadas"
na doca. Dois sentidos para a mesma palavra levariam a converter o conjunto errado. "Borradas" e "Olhos fechados"
incluem os casos duvidosos. O que o filtro esconde sai da seleção: remover e "Converter selecionada" nunca alcançam
o que não está à vista. "Converter todas" continua sendo a lista inteira.

**Análise.** Canal próprio (`Canal("triagem")`), em grupos de 4 fotos, um grupo por vez. O andamento avança e o
"Cancelar" da doca vale de imediato: o grupo em curso termina sozinho e o resultado dele é descartado. A leitura
da lista e a prévia não esperam. Se um grupo falha (processo caiu ou demorou demais), as fotos dele são refeitas
uma a uma. Análise e conversão não rodam juntas, para não somar memória.

**Importação leve.** A interface importa `jobs/triagem.py` para enviar a função ao processo de trabalho. Por isso o
OpenCV passou a ser importado dentro das funções: o processo da janela não o carrega.

---

## D-46 — Avaliação por IA local — Aceita (Etapa 14)

**Só este computador.** A nuvem saiu do plano (decisão do usuário). `ia/endereco` aceita apenas `http` para
`localhost`, `127.0.0.1` ou `::1`, sem usuário, consulta ou caminho além de `/v1`. A conexão é feita sempre ao
endereço literal de retorno: do texto do usuário só se aproveita a porta. O `localhost` não passa pela resolução de
nomes. `http.client` não usa o proxy do sistema nem segue redirecionamentos.

**Um endereço local não garante processamento local.** A documentação do Ollama (lida em 12/12/2026) diz que
modelos com o sufixo `:cloud` são repassados pelo servidor local ao ollama.com, pelo mesmo endereço. Por isso,
imediatamente antes de cada envio, `cliente.exigir_local` identifica o servidor de novo e confere o modelo:

- recusa nome terminado em `:cloud` ou `-cloud`;
- no Ollama, exige o modelo em `/api/tags` e `/api/show` sem `remote_model` nem `remote_host`, e a capacidade
  `vision` quando há imagem;
- se um pedaço da resposta vier marcado como remoto, interrompe;
- na dúvida, não envia.

Num servidor apenas compatível com a API da OpenAI só há o nome para conferir. É uma limitação.

**O que é enviado.** A prévia JPEG da câmera, girada, reduzida a 1024 px no lado maior e gravada de novo em JPEG
(qualidade 90), sem EXIF, sem o nome do arquivo. A comparação de várias fotos envia só texto (nomes e avaliações).
O CR2 só é lido.

**Raciocínio desligado.** Modelos que "pensam" antes de responder gastavam todo o limite de tokens sem produzir a
avaliação. No Ollama vai `think: false`; nos compatíveis, `reasoning_effort: "none"`, repetido sem o campo se o
servidor responder 400 (medido no `/v1` do Ollama com `qwen3.5:4b`).

**Instruções e formato.** O texto de sistema é a cópia exata do bloco do `PROMPT_NOVAS_FUNCIONALIDADES.md`. A
resposta é pedida num esquema JSON (`format` no Ollama, `response_format` nos compatíveis), com temperatura 0.
Mesmo assim ela é tratada como dado de fora: lida por `resultado.interpretar`, com limites de tamanho, notas de 0 a
10 e pelo menos 3 critérios com nota. Resposta cortada, incompleta ou fora do formato vira erro com mensagem clara,
nunca uma avaliação pela metade.

**Nota geral.** É calculada pelo programa, pelos pesos do pedido (25, 20, 15, 20, 10, 10), e não pelo modelo.
Critério sem nota redistribui o peso. O ranking também é do programa; o modelo só comenta.

**Desligada por padrão.** Com `ia_ativada` falso, nem a foto é lida nem há conexão. O cliente de rede e o OpenCV
só são importados dentro das funções: o processo da janela não os carrega.

**Cancelamento.** A geração pode levar minutos e roda num trecho encerrável: cancelar mata o processo de trabalho e
a conexão fecha junto. Nada é gravado dentro desse trecho.

**Onde fica o resultado.** `%LOCALAPPDATA%\AeroRAW\avaliacoes\<SHA-256 do CR2>.json`, gravação atômica. O arquivo
pode ser alterado por fora, então é lido como dado não confiável: inválido ou grande demais vira aviso. A nota geral
não é gravada; é recalculada na leitura.

---

## D-47 — IA local na tela — Aceita (Etapa 15)

**O AeroRAW não traz nem baixa a IA** (decisão do usuário, 12/12/2026): quem quiser instala o Ollama e um modelo. A
janela detecta se há servidor e, se não houver, explica o que instalar, o tamanho e o tempo. Embutir um motor
levaria o pacote para além do limite de 2 GB por arquivo das Releases; baixar pelo programa exigiria internet.

**Janela própria**, "Avaliação por IA", aberta por "Avaliar" (Ctrl+Shift+I) com as fotos selecionadas. A lista
principal não muda. Ela fica por cima da janela principal, então IA, conversão e triagem nunca disputam memória; o
preço é não poder converter durante uma avaliação longa. Ordenar e filtrar pela nota ficam nela.

**Sem pedir, nada.** Desligada, a janela só lê as avaliações já guardadas. Ligar é a caixa "Usar a IA deste
computador", lembrada nas configurações. Acima de 3 fotos, o tempo previsto é perguntado antes.

**Uma foto por vez, canal próprio.** Cancelar ou fechar descarta o canal e o processo; a conexão fecha e o servidor
para de gerar. Erro de uma foto marca a linha e segue; erro do servidor ou do modelo para tudo. O andamento mostra a
foto, a contagem e o tempo decorrido: o modelo não informa quanto falta.

**Texto do modelo é texto puro** em todos os rótulos. A tabela de critérios é uma grade de rótulos (a
`QTableWidget` cortava as observações).

## D-48 — Auditoria da 1.1.0 — Aceita (Etapa 16)

**Guardar a avaliação é secundário.** Se o disco recusar o JSON (cheio, sem permissão), a avaliação de minutos
volta mesmo assim para a janela. Sem isso, um disco cheio jogava fora o trabalho do modelo.
- `armazenamento.salvar` apaga o temporário e repassa o erro.
- `jobs/avaliacao.avaliar_e_guardar` devolve `FotoAvaliada(avaliacao, nao_guardada)`. Só o processo da janela escreve
  no registro, então o motivo precisa voltar pela conexão: um `log` no processo de trabalho se perderia (achado ao
  conferir a primeira versão desta correção).
- A janela registra o motivo e acrescenta ao "Pronto: …" que a avaliação some ao fechar.
- `avaliar_foto` (linha de comando e testes) continua devolvendo só a `Avaliacao`.

**A comparação mostra a ordem que o modelo recebe.** O texto do modelo fala em "foto 1", "foto 2"…; a janela lista os
mesmos números com nome e nota, vindos de `avaliacao.ordem_da_comparacao` (a mesma função que monta o pedido). A
comparação envia nomes de arquivo e notas, só para o servidor local; o manual diz isso.

**Rede e processos auditados com a interface inteira.** O teste com ganchos de auditoria (PEP 578) agora cobre lista,
conversão, triagem e a janela da IA desligada; uma conexão posta de propósito foi apanhada (contraprova).

**Custo conhecido, aceito.** Para achar as avaliações guardadas, a janela calcula o SHA-256 de cada CR2: ~0,9 GB/s
medido com os arquivos em cache. Mil fotos de 25 MB levam uns 30 s, mais em disco lento; a espera pode ser
cancelada fechando a janela. Guardar pelo caminho seria mais rápido, mas erraria com foto movida ou trocada.

**Teste da fila.** No Windows, o modo "a" do Python não é atômico entre processos (medido: 4 processos, 8000
linhas, ~2700 perdidas). O dublê `tests/dubles_fila._anotar` passou a usar `msvcrt.locking`. O programa não
grava arquivos compartilhados dessa forma.

---

## Licenças verificadas (metadados instalados, 2026-12-07)
| Componente | Versão | Licença | Observação |
|---|---|---|---|
| rawpy | 0.28.0 | MIT | inclui `LICENSE.LibRaw` |
| LibRaw | 0.22.2 | LGPL-2.1 ou CDDL-1.0 | DLL separada |
| NumPy | 2.5.5 | BSD-3 (+0BSD, MIT, Zlib, CC0) | |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | traz FFmpeg (LGPL) em DLL — excluir no pacote |
| PySide6-Essentials / shiboken6 | 6.12.1 | LGPL-3.0 / GPL | usar LGPL, ligação dinâmica |
| psutil | 7.2.2 | BSD-3 | |
| ExifTool | 13.66 | Artistic ou GPL | programa separado, redistribuído sem alteração |
| Compact ICC Profiles | — | CC0-1.0 | |
| YuNet (OpenCV Zoo) | 2023mar | MIT (© 2020 Shiqi Yu) | triagem; texto em `resources/modelos` (Etapa 12) |
| MediaPipe Face Mesh V2 e Blendshape V2 | `face_landmarker.task` float16 | Apache-2.0 (fichas oficiais) | triagem; conferido em 2026-12-12 |
| pytest (dev) | 9.2.0 | MIT | não distribuído |
| Pillow (dev) | 13.0.0 | MIT-CMU | não distribuído |
| Segoe UI | sistema | Microsoft | não redistribuída (já existe no Windows) |
