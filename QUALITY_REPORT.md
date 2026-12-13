# QUALITY_REPORT.md — Relatório de qualidade

Somente resultados **efetivamente executados** são registrados aqui. Nada é estimado ou presumido.

## Etapa 1 — Validação de viabilidade (protótipos em `spikes/`, 2026-12-07)

> Estes resultados vêm de **protótipos**, não do código final. Servem para comprovar que a
> arquitetura escolhida atende aos requisitos. A validação definitiva ocorre nas Etapas 5 e 9.

### 1. Original intacto
`spikes/s02_inspecao_cr2.py`: SHA-256 calculado antes e depois da abertura/leitura completa pela
LibRaw → **idêntico nos 7 arquivos**. Os hashes conferem com os publicados pelo raw.pixls.us.

### 2. Ciclo completo 16 bits (revelação → PNG → decodificação independente)
`spikes/s03_ida_e_volta.py` (AHD, WB da câmera, ProPhoto, linear, sem auto-brilho), decodificado
pela **libpng via OpenCV**, comparado por `np.array_equal` e SHA-256 do array:

| Arquivo | Dimensões exportadas | IHDR profundidade / tipo de cor | Pixels idênticos | SHA-256 dos pixels idêntico |
|---|---|---|---|---|
| EOS 350D | 3474×2314 | 16 / 2 (RGB) | ✅ | ✅ |
| EOS 5D Mark III | 5796×3870 | 16 / 2 | ✅ (8 configurações) | ✅ |
| EOS 5D Mark III mRAW | 3960×2640 | 16 / 2 | ✅ | ✅ |
| EOS 5D Mark IV (DPRAW) | 6744×4502 | 16 / 2 | ✅ | ✅ |
| EOS 5DS R | 8736×5856 | 16 / 2 | ✅ (2 encoders) | ✅ |
| EOS 5D Mark III sRAW | 2880×1920 | 16 / 2 | ✅ | ✅ |
| EOS 80D sRAW | 3000×2000 | 16 / 2 | ✅ (+3 espaços de cor em `s06`) | ✅ |

**7 de 7 arquivos** com pixels idênticos após a decodificação independente.

Resolução exportada = área visível informada pela LibRaw (`sizes.width × sizes.height`) em todos
os casos; nenhum arquivo do acervo tem orientação ≠ 1 (lacuna registrada).

### 3. PNG com ICC e EXIF (`spikes/s06_png_completo.py`, EOS 350D; repetido no EOS 80D com sRGB, AdobeCompat e ProPhoto — os três com pixels idênticos, ICC idêntico e `-validate` OK)
- Ordem dos chunks: `IHDR, iCCP, eXIf, IDAT…, IEND`.
- Perfil ICC extraído do PNG **idêntico byte a byte** ao original; aberto pela LittleCMS ("ROMM").
- ExifTool lê no PNG: Make, Model, Orientation=1, ExifImageWidth/Height = 3474×2314,
  CanonModelID (MakerNotes preservadas), BitDepth=16, ColorType=RGB.
- `exiftool -validate`: **OK**.
- Curvas derivadas dos perfis — erro máximo de ida e volta (níveis de 65535): ProPhoto 0,897,
  Adobe 1,098, sRGB 1,133; LUTs monotônicas.

### 4. Detecção de corrupção (`spikes/s10_opencv_corrupcao.py`)
1 bit alterado em 3 posições distintas do IDAT → OpenCV/libpng **recusou os 3**
(`CRC error` / `incorrect data check`); leitor de chunks próprio **detectou os 3** pelo CRC-32.

### 5. Ferramentas reprovadas (evidência)
- Pillow 13.0.0: lê PNG RGB16 como 8 bits; não grava uint16 RGB (`s04`).
- pyspng 0.2.0: não detectou corrupção (CRC desativado no código) e expande para RGBA (`s09`).

### Pendências de qualidade
- Fidelidade de cor/altas luzes (D-16) — Etapa 3.
- Orientação ≠ 1, GPS, ISO alto — falta material no acervo.
- Suíte pytest automatizada — a partir da Etapa 2.

---

## Etapa 2 — Motor de leitura RAW (código em `src/aeroraw`, 2026-12-07)

### Testes automatizados
`python -m pytest`: **72 passaram, 0 falharam, 0 pulados** (~59 s).
- Unidade: erros tipados, SHA-256, estrutura CR2 (contêiner sintético, truncamentos, ciclos,
  300 mutações), configurações, logs, ExifTool, processo de trabalho (queda real por falha de
  segmentação, saída abrupta, tempo limite).
- Integração (CR2 reais): 7 inspeções com SHA-256 igual ao publicado antes e depois; orientações
  1/3/6/8; caminho com acentos e japonês; arquivo somente leitura; 11 tipos de dano; fuzzing.
- Contraprova: ao reintroduzir de propósito o `unpack` implícito, ou remover a verificação
  estrutural, os testes correspondentes **falharam** (código restaurado em seguida).

### Compatibilidade entre câmeras
Inspeção completa sem erro nem aviso em **25 CR2 de 23 modelos**: acervo (350D, 5D III, 5D IV,
5DS R, 80D) e, em verificação pontual (`spikes/s17`, não faz parte da suíte): 20D, 40D, 5D, 5D II,
6D, 6D II, 7D, 7D II, 60D, 70D, 100D, 1100D, 2000D, PowerShot G1 X, G5 X, G7 X, G12, S95.

### Tempos medidos (processo de trabalho, `spikes/s15`)
| Arquivo | Cabeçalho | Descompactação | Inspeção completa¹ | Pico RAM do filho |
|---|---|---|---|---|
| 350D (8 MP) | 0,002 s | 0,43 s | 0,98 s | 52 MB |
| 5D III (22 MP) | 0,002 s | 0,97 s | 1,36 s | 81 MB |
| 5D IV (30 MP) | 0,001 s | 1,19 s | 1,78 s | 96 MB |
| 5DS R (50 MP) | 0,002 s | 2,33 s | 2,56 s | 137 MB |

¹ SHA-256 (antes e depois) + descompactação + ExifTool.

### Limitações
- Alteração de poucos bytes no fluxo RAW pode passar despercebida (2 de 20 casos de 1 byte).
- Orientação testada com a tag alterada em uma **cópia**, não com foto tirada em retrato.
- O fuzzing é leve (40 variações nos primeiros 10 mil bytes; apenas 1 gerou erro, as demais
  continuaram legíveis); o fuzzing amplo fica para a Etapa 9.
- Nenhuma revelação ou exportação de produção existe ainda.

---

## Etapa 3 — Pipeline de processamento (código em `src/aeroraw`, 2026-12-07)

> A revelação produz o array RGB uint16 final na memória. A gravação do PNG é a Etapa 4; a
> verificação pixel a pixel do arquivo gravado, a Etapa 5.

### Testes automatizados
`python -m pytest`: **174 passaram, 0 falharam, 0 pulados** (127 s). 102 testes novos:
- `unit/test_white_level.py` (18): detector de branco com dados sintéticos — corte exato, corte
  "suave", pico pequeno sobre fundo denso, cortes diferentes por sítio, pixels quentes, dados acima
  da tabela, foto escura (não clareia), imagem vazia, sRAW, estabilidade com 5 sementes.
- `unit/test_color.py` (18): hash dos 3 perfis ICC, LUT (monotônica, extremos, somente leitura,
  > 40 mil níveis), fidelidade às normas, ida e volta, aplicação em visão não contígua.
- `unit/test_geometry_modes.py` (23): 8 códigos de orientação, cascata de recorte, modos,
  catálogo de algoritmos, estimativa e verificação de memória, parâmetros invioláveis, hash de pixels.
- `integration/test_revelacao_corpus.py` (43): itens abaixo.

### Revelação dos 11 arquivos do acervo
`tools/revelar.py tests/corpus/*.CR2` — Fidelidade Máxima (AHD, ProPhoto, balanço da câmera,
altas luzes recortadas, recorte da câmera), processo de trabalho. **11 de 11 sem erro e sem aviso;
SHA-256 do original igual antes e depois em todos.**

| Arquivo | Saída | Recorte (x, y) | Branco (origem; tabela LibRaw) | Pixels c/ canal no máximo | Menor nº de níveis distintos por canal | Tempo¹ |
|---|---|---|---|---|---|---|
| 350D | 3456×2304 | 10, 5 | 4069 (corte; 4095) | 1,2615% | 51 060 | 1,91 s |
| 2000D | 6000×4000 | 12, 11 | 15300 (corte; 16383) | 0,1211% | 49 846 | 6,25 s |
| 5D III | 5760×3840 | 18, 16 | 15461 (corte; 15488) | 0,0135% | 28 789 | 4,01 s |
| 5D III mRAW | 3960×2640 | 0, 0 | 17545 (corte; 16383) | 0,0065% | 24 708 | 1,99 s |
| 5D III sRAW | 2880×1920 | 0, 0 | 17548 (corte; 16383) | 0,0075% | 21 978 | 1,31 s |
| 5D IV (DPRAW) | 6720×4480 | 12, 12 | 16381 (corte; 16383) | 0,0008% | 23 924 | 5,26 s |
| 5DS R | 8688×5792 | 36, 36 | 14731 (corte; 15510) | 0,0338% | 46 951 | 8,35 s |
| 60D | 5184×3456 | 10, 4 | 13583 (corte; 12279) | 0,0184% | 49 233 | 3,34 s |
| 6D Mark II | 6240×4160 | 12, 12 | 14558 (tabela; 14558) | 0,0000% | 37 217 | 4,37 s |
| 7D ISO 1250 | 5184×3456 | 10, 4 | 12646 (corte; 13584) | 0,0058% | 15 860 | 3,40 s |
| 80D sRAW | 3000×2000 | 0, 0 | 19262 (dados acima; 16383) | 0,2354% | 51 251 | 1,42 s |

¹ Inclui leitura de metadados (ExifTool), revelação, curva, estatísticas; processo já aquecido.

### Comprovações sobre os dados reais (`tests/integration/test_revelacao_corpus.py`)
- **Altas luzes neutras** — blocos 2×2 saturados no próprio sensor (2000D: 227; 7D: 100): razão
  menor/maior canal = **1,0000 em todos** com o branco detectado; com o branco de tabela, **0,898**
  (2000D) e **0,885** (7D) — o magenta que o detector elimina. No 5D III e no 350D a diferença é
  pequena (0,9975 e 0,9989 com a tabela).
- **Nenhum dado real cortado** — 60D: com a tabela, 0,0709% dos pixels no máximo contra 0,0197%;
  80D sRAW: 3,18% contra 0,235%.
- **Nenhum clareamento automático** — 6D Mark II (sem áreas estouradas; maior valor bruto 12223 com
  tabela 14558): AeroRAW usa a tabela; o padrão da LibRaw sairia **19,9% mais claro**.
- **Recorte** = `ExifImageWidth × ExifImageHeight` nos **11 de 11** arquivos (inclusive sRAW/mRAW).
- **Orientação**: nos **8 códigos** (cópias com EXIF Orientation 1–8), idêntica bit a bit à rotação
  da LibRaw; revelação de uma cópia com Orientation=6 = revelação original girada, bit a bit.
- **Nenhum ajuste oculto**: a saída do pipeline (350D) é **pixel a pixel** igual à saída linear da
  LibRaw com os mesmos parâmetros, recortada e codificada pela LUT do perfil.
- **Determinismo**: mesmo SHA-256 dos pixels em duas execuções no processo de trabalho e no processo
  do teste.
- **Opções do Personalizado** (350D): Preservar sinal → média 0,663× e pixels no máximo 1,26% →
  0,039%; sRGB → 2,50% de pixels no máximo contra 1,26% em ProPhoto; balanço luz do dia e automático
  alteram os pixels; LINEAR difere de AHD; área visível completa = 3474×2314. Em sRAW, AHD e LINEAR
  dão saída idêntica (não há demosaicing).
- **Matrizes LibRaw × ICC**: maior diferença de coeficiente 0,00008; discrepância p99 0,0015% do
  fundo de escala (350D; 7D: 0,0027%).
- **Curvas ICC**: sRGB e ProPhoto a ≤ 1 nível das fórmulas das normas; AdobeCompat ≤ 1 nível da gama
  2,2 fora do trecho linear (D-07); ida e volta ≤ 1,133 nível.
- **Memória**: pico medido ≤ estimativa no mRAW e no 5DS R (processo novo). Tabela completa em D-26.

### Benchmark de demosaicing (`spikes/s27`, referência real, ver D-04)
AHD: PSNR linear 49,17 dB (5DS R) e 38,08 dB (2000D). Os seis algoritmos de alta qualidade ficam
dentro de 0,67 dB entre si; LINEAR fica até 2,75 dB atrás. AHD permanece o padrão.

### Contraprovas (defeito introduzido de propósito, código restaurado e conferido com `cmp`)
| Defeito introduzido | Resultado |
|---|---|
| `adjust_maximum_thr=0,75` | 1 de 2 testes falhou (parâmetros invioláveis). O teste do 6D II continuou passando: o `user_sat`, sempre definido pelo pipeline, prevalece sobre o ajuste automático da LibRaw — proteção dupla |
| Detector de branco desligado (sempre a tabela) | **18** de 33 testes falharam |
| Curva do perfil não aplicada | o teste de equivalência pixel a pixel falhou |
| Transposição antes dos espelhos na orientação | **4** de 10 testes falharam |

### Limitações
- **sRAW/mRAW** sai ~13% mais escuro que o RAW da mesma cena (D-15); nenhum fator estimado é aplicado.
- Valores abaixo do preto (ruído) e cores fora do gamut viram 0 (PNG não tem valores negativos):
  7D ISO 1250 em ProPhoto tem 3,87% dos pixels com algum canal em 0 (ruído e gamut não separados).
- O detector de branco foi validado em 28 CR2 de 23 câmeras; num modelo com padrão de corte
  diferente, o pior caso é cair no branco de tabela (comportamento da LibRaw), nunca clarear.
- O benchmark de demosaicing usa referência em meia resolução (mais suave que uma cena real).
- Orientação testada com a tag alterada em **cópias**, não com foto real em retrato.
- A comparação visual dos algoritmos (`docs/etapa3/demosaic_comparacao.png`) é uma folha de contato em
  8 bits **apenas para documentação**; não faz parte do pipeline.

---

## Etapa 4 — Exportação PNG 16 bits (código em `src/aeroraw`, 2026-12-07)

### Testes automatizados
`python -m pytest`: **241 passaram, 0 falharam, 0 pulados** (164 s). 67 testes novos:
- `unit/test_png_writer.py` (32): 4 filtros × 4 níveis, dimensões extremas (1×1, 1×513, 517×1),
  ordem dos bytes, visões recortadas e giradas, determinismo, vários IDAT ≤ 1 MiB, ordem e conteúdo
  dos chunks, cancelamento e progresso, entradas inválidas (8 bits e RGBA recusados), danos
  detectados (CRC, truncamento, lixo após o IEND, assinatura), limite superior do tamanho.
  **Todo arquivo gravado é decodificado pela libpng**, nunca pelo nosso código.
- `unit/test_gravacao_validator.py` (23): renomear/pular/substituir, nenhum resto após falha na
  verificação, cancelamento, interrupção, erro qualquer e disco cheio; limpeza de parciais; o
  verificador reprova dimensão, ICC, ICC ausente ou depois dos dados, EXIF, **um único nível de um
  único canal diferente** e PNG de 8 bits.
- `integration/test_conversao_corpus.py` (12): conversão real no processo de trabalho, numa pasta
  com acentos e japonês; ExifTool `-validate`; LittleCMS abre o perfil extraído; renomear/pular com o
  existente intacto; compressão 0 × 9 com pixels idênticos; sRGB; sem metadados; foto em retrato;
  sem espaço em disco e falha na verificação sem nenhum arquivo publicado; pular sem revelar;
  `np.array_equal` entre o PNG decodificado e a revelação.

### Conversão dos 11 arquivos do acervo
`tools/converter.py tests/corpus/*.CR2` — padrão (Fidelidade Máxima, compressão 6, filtro Up).
**11 de 11 convertidos e verificados**: libpng decodificou pixels com SHA-256 **idêntico** ao da
revelação (os mesmos valores registrados na Etapa 3), perfil ICC e EXIF idênticos, CR2 inalterado,
nenhum `.partial` restante. `exiftool -validate`: **0 erros, 0 avisos nos 11**; Orientation=1 e
dimensões EXIF iguais às do PNG em todos.

| Arquivo | PNG | Tamanho | Revelação | Metadados | Gravação | Verificação | Total |
|---|---|---|---|---|---|---|---|
| 350D | 3456×2304 | 37,7 MB | 1,88 s | 1,07 s | 2,95 s | 0,52 s | 6,51 s |
| 2000D | 6000×4000 | 118,8 MB | 6,11 s | 1,33 s | 8,31 s | 1,50 s | 17,69 s |
| 5D III | 5760×3840 | 98,7 MB | 3,96 s | 1,10 s | 9,37 s | 1,45 s | 16,10 s |
| 5D III mRAW | 3960×2640 | 43,7 MB | 2,05 s | 1,13 s | 5,50 s | 0,70 s | 9,48 s |
| 5D III sRAW | 2880×1920 | 23,8 MB | 1,37 s | 1,12 s | 2,63 s | 0,38 s | 5,57 s |
| 5D IV (DPRAW) | 6720×4480 | 130,6 MB | 5,24 s | 1,15 s | 13,62 s | 2,03 s | 22,36 s |
| 5DS R | 8688×5792 | 226,0 MB | 8,34 s | 1,13 s | 20,88 s | 3,28 s | 34,11 s |
| 60D | 5184×3456 | 82,6 MB | 3,36 s | 1,12 s | 6,93 s | 1,12 s | 12,70 s |
| 6D Mark II | 6240×4160 | 119,6 MB | 4,38 s | 1,17 s | 10,49 s | 1,66 s | 17,95 s |
| 7D ISO 1250 | 5184×3456 | 88,6 MB | 3,41 s | 1,12 s | 6,21 s | 1,12 s | 12,13 s |
| 80D sRAW | 3000×2000 | 29,0 MB | 1,50 s | 1,07 s | 2,17 s | 0,40 s | 5,23 s |

Pico de memória do processo de trabalho (o mesmo processo para os 11): **847 MB**, atingido no 5DS R;
350D sozinho: 172 MB. "Revelação" inclui a leitura de metadados para o recorte (ExifTool).

### Compatibilidade do ICC v4 com visualizadores (`spikes/s34`, `s35`; D-07)
Windows WIC/ICM: diferença máxima de **1/255** em ProPhoto, sRGB e AdobeCompat v4; Firefox 161:
**3/255**. Os mesmos pixels sem perfil: 68/255 nos dois (prova de que o teste discrimina). Não
testados: interface do app Fotos, Edge/Chrome, GIMP, Photoshop (indisponíveis/não automatizáveis).

### Contraprovas (defeito introduzido de propósito, código restaurado e conferido com `cmp`)
| Defeito introduzido | Resultado |
|---|---|
| Amostras gravadas em little-endian | **24** de 32 testes do codificador falharam |
| "Renomear" substituindo o existente (`os.replace`) | 2 testes falharam (renomear e pular) |
| Verificador sem a comparação dos pixels | o teste de "um nível diferente" falhou |
| EXIF sem `Orientation=1` | o teste da foto em retrato falhou |

### Limitações
- Gravação com nível 6 é a etapa mais lenta (~60% do tempo); deflate paralelo fica para a Etapa 8.
- ExifTool custa ~1,1 s por arquivo, mais a leitura para o recorte (dois processos por conversão).
- O app Fotos do Windows, Chrome/Edge, GIMP e Photoshop não foram testados diretamente.
- Programas sem gerenciamento de cor mostram ProPhoto dessaturado (o ICC é ignorado); para eles,
  usar o Modo Compatibilidade (sRGB).
- O cancelamento existe no codificador (por faixa); o acionamento a partir da interface depende da
  fila da Etapa 7.

---

## Etapa 5 — Validação de qualidade (código em `src/aeroraw`, 2026-12-07)

### Testes automatizados
`python -m pytest`: **305 passaram, 0 falharam, 0 pulados** (263 s). 64 testes novos:
- `unit/test_metricas.py` (17): SSIM igual ao do scikit-image em 3 níveis de ruído (tolerância
  10⁻¹²), cálculo por faixas (1 a 10 000 linhas) igual ao da imagem inteira, SSIM decrescente com o
  ruído, PSNR pela definição, imagens idênticas (∞ e 1), visões não contíguas, diferença máxima sem
  estouro, entradas incompatíveis recusadas.
- `unit/test_relatorio.py` (15): versões do ambiente, modo inferido das opções, conversão para JSON,
  relatório de falha / arquivo pulado / cancelamento, arquivo ausente, gravação no histórico local
  com nome acentuado e japonês **sem sobrescrever** (" (1)"), JSON inválido (NaN) não é gravado, item
  de profundidade efetiva (aprovado só com > 256 níveis em cada canal).
- `unit/test_gravacao_validator.py` (+16): itens com evidência na ordem esperada, versão da libpng,
  metadados conferidos e **cada uma de 10 divergências reprovada** (dimensões, 8 bits, RGBA, perfil,
  Orientation, dimensão EXIF, ColorSpace, modelo, data, fabricante ausente), sRGB, sem EXIF, falha do
  leitor externo.
- `integration/test_conversao_corpus.py` (+4): relatório de uma conversão real (JSON e texto),
  PNG com o modelo adulterado pelo ExifTool é reprovado, divergência de metadados durante a conversão
  não publica nada (e a leitura foi feita no `.partial`), comparação AHD × DHT.
- `regressao/test_regressao_pixels.py` (12): SHA-256 dos pixels dos 11 CR2 do acervo igual à
  referência (`tests/regressao/referencias.json`), além do SHA-256 de cada CR2 e das dimensões.

### Referências de regressão
`tools/gerar_referencias.py` calculou os 11 SHA-256 (Modo Fidelidade Máxima; rawpy 0.28.0,
LibRaw 0.22.2, NumPy 2.5.5, Python 3.12.10). **Todos os 11 coincidem** com os prefixos registrados
nas Etapas 3 e 4, em outra sessão — a revelação é determinística neste ambiente.

### SSIM conferido contra uma referência independente
scikit-image 0.26.0, instalado **só num ambiente temporário separado** (não é dependência), sobre
imagens determinísticas 420×300:

| Ruído (amplitude) | scikit-image | AeroRAW (1ª versão) | AeroRAW (corrigido) | PSNR (ambos) |
|---|---|---|---|---|
| ±200 | 0,99756099 | 0,99755831 | 0,99756099 | 55,109875 dB |
| ±2000 | 0,80516728 | 0,80500944 | 0,80516728 | 35,122368 dB |
| ±12000 | 0,10926053 | 0,10919720 | 0,10926053 | 19,685744 dB |

A 1ª versão incluía a borda de 5 pixels na média (diferença de até 1,6·10⁻⁴); corrigida para a
convenção de Wang/scikit-image, a diferença caiu para ≤ 5·10⁻¹⁵ (D-29). PSNR idêntico desde o início.

### Relatório técnico numa conversão real
350D, padrão: 11 itens — 10 aprovados e "PSNR / SSIM: não se aplica" (pixels idênticos bit a bit).
JSON de 6,2 KB no histórico local; texto legível com original, câmera (ISO 100, 1/30 s, f/4.5,
160 mm), PNG, revelação aplicada (branco 4069 detectado; tabela 4095), verificações e ambiente.

### Custo da validação ampliada
| Arquivo | Revelação | Metadados | Gravação | Verificação (Etapa 4 → 5) | Total | Pico |
|---|---|---|---|---|---|---|
| 350D | 1,46 s | 1,01 s | 2,52 s | 0,52 s → **1,07 s** | 6,55 s | 172 MB |
| 5DS R | 7,62 s | 1,08 s | 19,46 s | 3,28 s → **3,45 s** | 32,59 s | 848 MB |

Leitura de volta pelo ExifTool isolada (350D, 5 repetições): **0,37–0,39 s**. A leitura dos
metadados do CR2 agora é feita uma vez e reaproveitada (antes, dentro da revelação). Pico de memória
inalterado (172 e 848 MB contra 172 e 847 MB na Etapa 4).

### PSNR/SSIM onde se aplicam: entre duas conversões (350D)
| Comparação | Pixels diferentes | Diferença máxima | PSNR | SSIM |
|---|---|---|---|---|
| AHD × DHT | 99,17% | 9142 | 49,65 dB | 0,995424 |
| AHD × VNG | 99,31% | 13817 | 45,06 dB | 0,994368 |
| Branco detectado × branco de tabela (contraprova) | 99,69% | 6559 | 59,94 dB | 0,999852 |
| Compressão 0 × 9 (`tools/comparar.py`, sRAW) | 0 | 0 | ∞ | 1 |

Cálculo de PSNR+SSIM em 8 MP: ~3,5 s. **Observação importante:** trocar o nível de branco (uma
mudança de brilho real, de até 6559 níveis) ainda dá SSIM 0,99985 e PSNR 59,9 dB — números "altos"
que esconderiam uma regressão. Por isso a regressão exige SHA-256 idêntico, e PSNR/SSIM servem só
para medir o tamanho de uma diferença já detectada.

### Contraprovas (defeito introduzido de propósito, arquivo restaurado e conferido por SHA-256)
| Defeito introduzido | Resultado |
|---|---|
| Conversão sem a leitura de volta dos metadados | 2 testes falharam (divergência publicada; itens) |
| Conferência sem comparar o modelo da câmera | 2 falharam (unitário e PNG adulterado real) |
| SSIM incluindo a borda | 4 falharam (os 3 do scikit-image e imagem pequena) |
| SSIM por faixas sem margem de contexto | 7 falharam (faixas ≠ imagem inteira) |
| Profundidade "aprovada" com ≤ 256 níveis | 2 falharam (teste criado nesta etapa: antes, nenhum cobria o caso) |
| Branco de tabela no lugar do detectado (350D) | SHA-256 dos pixels ≠ referência: a regressão detecta |

### Limitações
- A leitura de volta acrescenta ~0,4 s por arquivo (um terceiro processo do ExifTool por conversão;
  agrupar as chamadas fica para a Etapa 8).
- As referências de regressão valem para este ambiente: outra versão da LibRaw ou do NumPy pode
  mudar pixels legitimamente — nesse caso o teste falha, a diferença é medida com
  `tools/comparar.py` e a referência só é substituída por decisão registrada.
- O relatório é gravado por `tools/converter.py`; a gravação automática pelo histórico é da Etapa 7.
- PSNR/SSIM não detectam mudanças sistemáticas pequenas (ver observação acima); não são critério de
  aprovação de nenhuma conversão.
- O acervo continua sem foto real em retrato e com GPS (Etapa 9).

---

## Etapa 6 — Interface gráfica (código em `src/aeroraw/ui`, 2026-12-07)

### Testes automatizados
`python -m pytest`: **375 passaram, 0 falharam, 0 pulados** (303 s). 70 testes novos:
- `unit/test_interface.py` (59): contraste dos 3 temas (≥ 4,5), folhas de estilo aceitas pelo Qt,
  ícones; configurações (ida e volta, inválidos campo a campo, "substituir" não lembrado); painel de
  opções nos 3 modos; cores na tela contra a LittleCMS (≤ 1/255); redução e regiões; resumo do
  relatório (item ausente ou reprovado nunca aparece como aprovado); executor (resultado, erro,
  prioridade, memória liberada, parada e queda do processo); janela (arrastar e soltar, inválido,
  fechamento).
- `integration/test_interface_corpus.py` (11), com CR2 reais: prévia e orientação; **conversão pela
  interface com SHA-256 dos pixels igual ao da regressão**; relatório; comparação idêntica e com um
  único nível alterado detectado; confirmação ao substituir; pular e Compatibilidade; CR2 que some;
  queda do processo durante a gravação e fechamento durante a gravação sem deixar `.partial`.

### Responsividade
Convertendo o sRAW (6 s), a maior pausa do laço de eventos da interface foi de **13–14 ms** (duas
execuções). Teste automatizado exige < 1 s.

### Memória (conjunto de trabalho; janela + processos filhos), duas execuções
| Situação | Janela | Filhos | Total |
|---|---|---|---|
| Recém-aberto (privado: 52 MB) | 100 MB | 0 | **100 MB** |
| 11 fotos lidas, processo leve ainda vivo | 117 MB | 42 MB | 158 MB |
| Em repouso com 11 fotos e prévias vistas | 120 MB | 0 | 120 MB |
| Pico convertendo 350D | 120 MB | 180 MB | 300 MB |
| Pico convertendo 5DS R (50 MP) | 122–123 MB | 775–795 MB | 897–918 MB |
| Pico comparando 5DS R | 120–121 MB | 807–820 MB | 926–942 MB |
| Repouso depois de converter e comparar | 121–123 MB | 0 | 121–123 MB |

A primeira execução depois de alterar o código marcou 130–132 MB ao abrir; as seguintes, 100 MB
(inferência: compilação dos módulos na primeira vez).

Antes das correções, a janela chegava a **264 MB** depois de duas comparações (diálogos não
destruídos) e retinha ~40 MB do último resultado no canal.

### Tempos
11 fotos lidas para a lista (dados + miniatura): 7,3–7,5 s. Comparação: 3,4–3,6 s (350D) e
14–15 s (5DS R).

### Visual
Capturas da janela real (plataforma nativa, sem exibir na tela) nos 3 temas, em 1180×720 e no
mínimo 940×600. Defeitos encontrados e corrigidos: botões de opção não marcados invisíveis, rolagem
horizontal na lista, caminho longo quebrado, "Destino" abaixo da dobra, miniatura selecionada tingida
pelo Qt (cores falseadas).

### Defeito encontrado no motor
Processo de trabalho morto durante a partida deixava o pedido preso até o tempo limite (30 min na
interface). Corrigido (D-32); mortes em 0, 2, 10, 30, 80, 150, 300 e 800 ms após o início passaram a
falhar em ≤ 0,02 s.

### Contraprovas (defeito introduzido de propósito, arquivo restaurado e conferido por SHA-256)
| Defeito introduzido | Resultado |
|---|---|
| Fechar sem apagar o PNG parcial | o teste de fechamento falhou |
| Diálogo não destruído ao fechar | o teste da comparação falhou |
| Canal retendo o último resultado | o teste de memória do canal falhou |
| Worker esperando só pelo canal | o teste de parada falhou |
| Substituir sem perguntar | o teste de confirmação falhou |
| Prévia sem aplicar a orientação | o teste de orientação falhou |

### Pontos de entrada
`tools/abrir.py` e `python -m aeroraw` com um CR2: abertos por 8 s (sem tela), sem erro; o processo
de trabalho carregou a LibRaw e **não** carregou o Qt.

### Limitações e não verificado
- Não testados à mão: arrastar do Explorador com o mouse, escala de tela (DPI) diferente da deste
  computador, leitor de tela, uso só pelo teclado, monitor de gama ampla.
- Cores na tela supõem monitor sRGB; a prévia da lista é o JPEG da câmera sem gerenciamento de cor.
- Com fotos carregadas a janela fica em 115–123 MB, ligeiramente acima da meta de 120 MB (Etapa 8).
- Uma conversão por vez, sem progresso percentual nem botão cancelar (Etapa 7).
- O detalhe a 100% da comparação usa 9 regiões fixas, não um ponto livre.

## Etapa 7 — Conversão em lote (2026-12-08)

Máquina das medições: 6 núcleos (12 threads), 15,4 GB de RAM, ~4,5 GB livres.

### Testes automatizados
`python -m pytest`: **431 passaram** (9 min 24 s), código de saída 0. São 56 novos:
31 em `test_fila.py`, 12 em `test_interface_lote.py` e 13 em `test_lote_corpus.py`.

A primeira execução completa teve **2 falhas**, ambas em testes, corrigidas antes da execução acima:
- ordem do histórico mudada nesta etapa, com um teste que ainda supunha a antiga;
- `test_memoria_insuficiente_interrompe_a_revelacao` (Etapa 3) dependia da memória já ocupada pelo
  processo do pytest. Reproduzido: passa sem lastro, falha com 400 MB de lastro; corrigido e passa.

### Lote com os 11 CR2 do acervo, pela janela (sem tela)
| Conversões simultâneas | Tempo | Pico total (janela + filhos) | Maior pausa da interface | Pixels = referência |
|---|---|---|---|---|
| 1 | 154,8 s | 892 MB | 63 ms | 11/11 |
| 2 | 89,9 s | 1079 MB | 78 ms | 11/11 |
| 3 | 64,1 s | 1384 MB | 141 ms | 11/11 |

Em todos: 0 falhas, 0 `.partial`, nenhum processo filho depois do fim. **4 simultâneas não medido.**

### Cancelamento (5DS R, 50 MP; duas execuções por etapa)
| Cancelado durante | Até a fila parar | Processo encerrado à força | Sobrou no destino |
|---|---|---|---|
| Leitura | 0,91 s | não | nada |
| Revelação (LibRaw) | 6,19 s | **sim** (prazo de 5 s) | nada |
| Gravação do PNG | 0,77 s | não | nada |
| Verificação | 3,45–3,81 s | não | nada |
| Conferência dos metadados | 1,02–1,03 s | não | nada |

Fechar com 2 conversões em andamento: sem `.partial`, sem processo órfão. Nenhuma pasta temporária
do ExifTool ficou para trás depois dos encerramentos.

### Muitas fotos
- Pasta com 300 CR2 (links para o mesmo arquivo de 8 MB, em 6 subpastas), sem tela: na lista em
  0,58 s; todas lidas com miniatura em 140 s; maior pausa 32 ms; janela de 76 para 112 MB.
- 5000 arquivos falsos (mede só a janela): adicionar 1,0 s; iniciar o lote 0,47 s; cancelar 0,19 s;
  remover todas 0,07 s.

### Memória da janela (plataforma nativa)
Ao abrir 101 MB (privado 53; Etapa 6: 100 e 52); com 11 fotos 108 MB; depois do lote de 11, 111 MB;
repouso 112 MB, sem processos filhos. A primeira execução após alterar o código marcou 111–131 MB.

### Defeitos encontrados durante a etapa (corrigidos)
| Defeito | Como apareceu |
|---|---|
| Barra de progresso recuava 0,1% (0,33 + 0,52 > 0,85 em ponto flutuante) | teste do lote real |
| `KeyError` ao remover várias fotos; o Qt só imprimia e o teste passava | medição com 500 fotos |
| Seleção e cancelamento quadráticos (com milhares de fotos não terminava em minutos) | medição com 5000 fotos |
| Histórico fora de ordem com conversões simultâneas | captura de tela |

Para o segundo não se repetir, exceções em eventos do Qt agora reprovam qualquer teste.

### Contraprovas (defeito introduzido de propósito, arquivo restaurado)
| Defeito introduzido | Resultado |
|---|---|
| Duas fotos com o mesmo destino em paralelo | detectado |
| Paralelismo sem limite de memória | detectado |
| Substituir sem conferir a autorização | detectado |
| Substituir um PNG gerado pelo próprio lote | detectado |
| Parcial não apagado após encerrar o processo | detectado |
| Pedido de cancelamento não chega ao processo | detectado |
| Sem repetição após falta de memória | detectado |
| Conversão sem pontos de conferência | **não detectado na 1ª rodada** (o codificador também cancela); criado teste por etapa, que detecta |
| Sem o último ponto antes de publicar | detectado |

### Visual
Capturas na plataforma nativa (sem exibir na tela) durante e depois de um lote com 2 simultâneas, nos
3 temas, em 1180×720 e 940×600, e do histórico nos temas claro e escuro.

### Limitações e não verificado
- Cancelar durante a revelação de 50 MP leva ~6 s (encerramento forçado).
- A estimativa de memória do paralelismo é conservadora (~1,4 GB para 50 MP contra 0,78–0,85 GB
  medidos na Etapa 6) e soma as em curso mesmo já alocadas: pode rodar menos fotos do que caberiam.
- O limite de memória só foi testado com valores simulados; não houve teste em computador de 4 GB.
- Pastas grandes: a leitura para a lista levou ~0,47 s por foto (a conversão não precisa esperar).
- Com 5000 fotos, adicionar ou iniciar trava a janela por 0,5–1 s.
- As conferências de "arquivo já existe" são feitas pela janela: em pasta de rede lenta podem travá-la.
- Não testados: "Abrir pasta de destino" abrindo de fato o Explorador (os testes substituem a chamada),
  diálogo "Pasta…" e arrastar pastas com o mouse, cartão de memória ou pasta de rede, disco cheio no
  meio de um lote.

## Etapa 8 — Otimização (2026-12-08)

Máquina das medições: 6 núcleos (12 linhas), 15,4 GB de RAM. Números completos em
`docs/PERFORMANCE_REPORT.md`.

### Testes automatizados
`python -m pytest`: **512 passaram** em 7 min 46 s (Etapa 7: 431 em 9 min 24 s), código de saída 0.
São 81 novos, entre eles `test_paralelo.py` (paralelismo, curva + estatísticas), `test_etapa8_corpus.py`
(lista em grupo, dados pessoais em 3 CR2, cancelamento na LibRaw, núcleos, 5 fotos do usuário,
retrato ponto a ponto), Job Object/prioridade/OpenBLAS em `test_worker.py`, opção e lista em grupos
em `test_interface.py`, núcleos e estimativa em `test_fila.py`. A regressão passou a conferir também
as dimensões do plano.

### Fidelidade preservada
- Regressão: os 11 CR2 do acervo com SHA-256 dos pixels **idêntico** à referência da Etapa 5, e as
  dimensões do plano (`planejar`, usadas no EXIF antes da revelação) iguais às da revelação.
- Comparação com o código da Etapa 7 (mesmo script, antes e depois): SHA-256 dos pixels igual no
  5D Mark III, no 5DS R e numa foto do usuário em retrato.
- O PNG é idêntico byte a byte com 1, 2, 3 ou 8 linhas de execução (teste); a curva e as
  estatísticas são iguais às sequenciais com faixas de 1 linha até a imagem inteira, inclusive numa
  vista recortada (fora do recorte nada é tocado); conversão real com 1 e 8 núcleos: mesmos pixels,
  mesmas estatísticas, mesmos dados IDAT.
- Retrato real (foto do usuário, Orientation 8): PNG decodificado pela libpng igual, elemento a
  elemento, à revelação com 1 núcleo; as 5 fotos do usuário convertidas com todos os itens aprovados
  e dimensões do plano, do PNG e do EXIF coerentes.

### Desempenho (antes → depois)
| Medida | Antes | Depois |
|---|---|---|
| Conversão 22 MP (5D Mark III) | 15,1 s | 5,5 s |
| Conversão 50 MP (5DS R) | 28,5 s | 11,7–12,0 s |
| Conversão 18 MP em retrato (foto do usuário) | 11,1 s | 4,5–4,6 s |
| Pico do processo de trabalho, 50 MP | 845 MB | 849 MB |
| Janela ao abrir (conjunto de trabalho / privada) | — / 406–407 MB* | 101 / 57 MB |
| Lista de 300 fotos | 158,1 s | 59,7 s |
| Cancelar na revelação de 50 MP | 6,2 s | 31–94 ms |

\* contraprova medida agora, com a OpenBLAS no padrão.

### Remover dados pessoais (D-09)
Com CR2 reais: 350D (dono e número de série só nas MakerNotes), 80D (autor, direitos autorais,
dono e números de série no EXIF) e uma foto do usuário. Em cada um: os valores pessoais do CR2 são
achados nos bytes do PNG normal (contraprova embutida) e **nenhum** nos bytes do PNG com a opção;
o ExifTool não enxerga GPS, MakerNotes, autor, dono nem números de série; marca, modelo, data,
exposição, abertura, ISO, lente do EXIF e orientação iguais aos do PNG normal; pixels iguais; item
"Dados pessoais removidos" aprovado com evidência; CR2 intacto. Os testes não guardam valores
pessoais (só nomes de tags).

### Robustez
- **Memória limitada à força** (Job Object no processo de trabalho, 5DS R): 400 e 600 MB →
  "Memória insuficiente…" em 2,2–2,7 s, sem parciais; 1000 e 1600 MB → convertido, pixels iguais à
  referência, pico privado 816 MB.
- **Cancelar durante a revelação**: 62, 31 e 94 ms (3 pedidos); nada no destino.
- **ExifTool órfão**: com o Job Object, o ExifTool ocupado (e o `perl.exe` que ele inicia) morre
  junto com o processo de trabalho encerrado à força.
- **Grupo da lista que derruba o processo**: as fotos são relidas uma a uma e cada uma mostra o
  próprio resultado (teste).

### Defeitos encontrados durante a etapa (corrigidos)
| Defeito | Como apareceu |
|---|---|
| Falta de memória na LibRaw aparecia como "falha de decodificação" (sem a repetição da fila) | medição com memória limitada |
| `ctypes` sem tipos: o pseudo-identificador do processo estourava e o processo de trabalho caía ao partir | primeira execução dos testes unitários |
| `-Canon:…=` não apaga campos quando as MakerNotes são copiadas em bloco; um número de série interno continuava nos bytes | busca dos valores nos bytes do PNG |
| Teste do Job Object não provava nada: um ExifTool que só espera a entrada sai sozinho quando o pai morre | contraprova sem o Job (0 de 2 vivos) |
| Último segmento do PNG consultava o cancelamento depois de tudo gravado | teste de cancelamento do codificador |

### Contraprovas (defeito introduzido de propósito, arquivo restaurado e conferido por SHA-256)
| Defeito introduzido | Resultado |
|---|---|
| "Remover dados pessoais" sem excluir as MakerNotes | detectado (valores achados nos bytes do PNG) |
| Conferência dos campos pessoais desligada | detectado |
| Trecho encerrável sem vigia (cancelamento volta a esperar a LibRaw) | detectado |
| Segmentos do PNG dependentes do número de núcleos | detectado |
| Processo de trabalho sem Job Object | detectado |
| Fila sem dividir os núcleos entre conversões simultâneas | detectado |
| Fila sem o tipo do RAW na estimativa de memória | detectado |
| Falta de memória da LibRaw (mempool) sem tradução | detectado |
| Grupo da lista que falha não é relido foto a foto | detectado |
| Curva aplicada só na primeira faixa | detectado |

Na primeira rodada, 2 das 10 não foram executadas (o trecho procurado tinha `\n` e os arquivos usam
CRLF); o script foi corrigido e as 2 rodaram e foram detectadas.

### Limitações e não verificado
- Não testado num computador de 4 GB nem com 2 núcleos: a falta de memória foi simulada com limite
  imposto ao processo de trabalho.
- Com 3 fotos ao mesmo tempo o lote ganhou pouco (20,5 s contra 23,1 s com 2): as partes que
  sobraram são sequenciais. O padrão continua 1.
- A primeira miniatura da lista demora 0,96 s (grupo de 4) contra 0,63 s antes (1 foto).
- O lote completo de 11 fotos pela janela (Etapa 7) não foi repetido; o de 6 fotos foi medido pela
  fila, sem a janela.
- Medições com os arquivos no cache do Windows; disco lento, cartão de memória ou rede não medidos.
- ExifTool com tempo esgotado: `subprocess.run` mata só o `exiftool.exe`; o `perl.exe` filho pode
  continuar (dentro do processo de trabalho o Job Object o encerra no fim). A Etapa 9 mede.
  (Medido na Etapa 9: o `perl.exe` termina junto; nenhum processo restante.)

---

## Etapa 9 — Testes e auditoria (2026-12-08)

Decisões e regras resultantes: D-37 (e adendos em D-14, D-23, D-28).

### Testes automatizados
`python -m pytest`: **545 passaram** em 9 min 46 s (Etapa 8: 512 em 7 min 46 s), código de saída 0,
executada depois de todas as correções e da segunda campanha de fuzzing. São 33 novos: 22 em
`tests/integration/test_auditoria_corpus.py` (amostra do fuzzing, cor nos três espaços, preto ×
área mascarada, GPS, ganchos de auditoria no processo de trabalho e na janela, duas instâncias,
caminhos difíceis e longos, relatório adulterado, data de captura danificada), 8 em
`test_gravacao_validator.py` (parcial com PID, caminho longo, datas inválidas), 1 em `test_fila.py`
(queda que não apaga o parcial de outra instância) e 2 em `test_config_logs_metadata.py`
(variáveis do Perl, ExifTool com tempo esgotado). A regressão (SHA-256 dos pixels dos 11 CR2) passou.

### Fuzzing com CR2 danificados (`tools/fuzz_cr2.py`)
Cópias danificadas de forma reproduzível (semente 9) de três CR2 — 350D (RAW 12 bits), 80D (sRAW)
e 5D Mark III (sRAW2) —, 120 por arquivo + 10 casos especiais (vazio, 1 byte, só cabeçalho, PNG,
JPEG, texto, TIFF big-endian, CR2 v3, cabeçalho + lixo, CR2 duplicado). Danos: truncamento, bytes
trocados no cabeçalho/no RAW/em qualquer lugar, blocos zerados ou preenchidos, diretórios TIFF com
tipo/contagem/valor adulterados (inclusive EXIF, MakerNotes e GPS), ciclos de IFD, bytes inseridos
ou removidos. Cada caso passa pela lista e pela conversão completa no processo de trabalho.

| Campanha (370 casos) | Antes das correções | Depois das correções |
|---|---|---|
| Lista: lida / corrompido / não é CR2 / não suportado | 250 / 104 / 15 / 1 | 250 / 104 / 15 / 1 |
| Conversão: convertida / corrompido / não é CR2 / não suportado | 153 / 200 / 15 / 1 | **154** / 200 / 15 / 1 |
| Conversão: PNG recusado na verificação | **1** (caso 18) | 0 |
| Violações | 0 | 0 |
| Queda do processo de trabalho / tempo esgotado / falha inesperada | 0 / 0 / 0 | 0 / 0 / 0 |
| ExifTool órfão no fim | 0 | 0 |
| Maior tempo: lista / conversão | 0,88 s / 3,36 s | 0,83 s / 2,91 s |
| Tempo total | 664 s | 638 s |

Violação = exceção não tipada no processo principal, `.partial` restante, CR2 alterado ou ExifTool
órfão no fim. Em nenhum caso a LibRaw derrubou o processo de trabalho ou travou. O único caso "para
analisar" da primeira campanha (n.º 18, `falha_verificacao`) era um defeito real — abaixo.
Amostra de 24 casos (semente 2026) roda na suíte.

### Defeitos encontrados (corrigidos)
| Defeito | Como apareceu | Correção |
|---|---|---|
| Data de captura inválida no CR2 recusava a foto ("não passou na verificação de integridade") — inclusive `0000:00:00 00:00:00` e data em branco, gravadas por câmeras com o relógio nunca ajustado: TODA foto dessas câmeras | fuzzing (caso 18: um `:` da data trocado) + medição com 6 danos | só a data válida é conferida; a inválida vai para a evidência |
| A limpeza depois de uma queda apagava o `.partial` de OUTRA instância do programa gravando o mesmo nome | leitura do código + teste com um parcial alheio | parcial com o PID de quem grava; limpeza só desses PIDs |
| `PERL5OPT` no ambiente quebrava TODA chamada ao ExifTool; com `PERL5LIB`, o Perl embutido executava um módulo de outra pasta (arquivo-marcador gravado) | experimento | ExifTool sem variáveis `PERL*` e com pasta de trabalho própria |
| Foto em caminho > 259 caracteres: "Arquivo não encontrado" (a foto existe); destino em que o PNG cabia mas o parcial não: falha só depois da revelação | experimento com caminhos difíceis | mensagens claras; destino recusado antes da revelação |
| O relatório lia o nome do computador (`platform.platform()` → `socket.gethostname()`), embora não o gravasse | gancho de auditoria no processo de trabalho | `sys.getwindowsversion()` |
| Relatório JSON alterado na pasta do usuário: `AttributeError` escapava da janela de histórico; um arquivo enorme seria lido na linha da interface | 300 mutações de um relatório real | qualquer falha vira aviso; diálogo montado só com o relatório já lido; limite de 4 MB; texto puro |

### Cor de ponta a ponta
O mesmo CR2 em ProPhoto, Adobe e sRGB; cada PNG decodificado pela libpng e lido pelo perfil ICC
incorporado NELE, com um leitor de ICC próprio dos testes (`tests/auditoria_cor.py`), conferido
antes contra a LittleCMS (ΔE00 máx. 0,58–0,82 nos três perfis = quantização da saída Lab de 8 bits
da LittleCMS) e o ΔE2000 contra a tabela de Sharma et al. (diferença 4·10⁻⁵). Pixels que nenhum dos
três cortou (1 de cada 9):

| CR2 | Comparados | ProPhoto × Adobe | ProPhoto × sRGB | Adobe × sRGB |
|---|---|---|---|---|
| 350D | 97,5% | média 0,0080 · p99 0,030 · máx 0,068 | 0,0076 · 0,028 · 0,064 | 0,0046 · 0,014 · 0,034 |
| 7D ISO 1250 | 84,3% | média 0,0046 · p99 0,026 · máx 0,074 | 0,0053 · 0,025 · 0,070 | 0,0037 · 0,013 · 0,033 |

Branco (1,1,1) de cada perfil = D50; perfis v4. Contraprova no próprio teste: os pixels sRGB lidos
com o perfil Adobe dão p99 > 2. Pixels cortados: ProPhoto 1,27% / 3,88%, Adobe 2,09% / 11,46%,
sRGB 2,49% / 15,69% (350D / 7D) — coerente com D-08.

### Lacunas do acervo
- **GPS:** cópia do 350D com coordenadas fictícias gravadas pelo ExifTool. Lista acusa GPS; PNG
  padrão com as tags GPS idênticas às do CR2; com "Remover dados pessoais", nenhuma tag GPS e item
  "Dados pessoais removidos" aprovado; pixels iguais nos dois.
- **ISO alto (preto):** preto da LibRaw × média da área mascarada do sensor (pixels sem luz), por
  canal. ISO 100 (350D, 60D, 5D Mark IV), 400 (2000D), 800, 1250 (7D) e 3200 (4 fotos do usuário,
  desvio do ruído 31–53 DN): diferença máxima **1,01 DN** (arredondamento do preto inteiro;
  ≤ 0,02 σ em ISO 3200). Teste com o 7D, o 350D e as 5 fotos do usuário.

### Segurança
- **Rede, programas e registro:** ganchos de auditoria do Python durante lista + conversão no
  processo de trabalho e lista + conversão pela janela no processo principal. Nenhum evento de
  rede, shell ou escrita no registro; o trabalho iniciou só o ExifTool (cada partida vista); a janela
  iniciou só processos de trabalho. Nota: no Python 3.12 os argumentos do evento
  `_winapi.CreateProcess` chegam corrompidos; o programa é conferido pelo `subprocess.Popen`.
  Varredura do código: nenhum módulo de rede, `winreg`, `QSettings` ou início automático;
  `os.startfile` só em pastas (barra final), `subprocess` só no ExifTool.
- **ExifTool:** tempo esgotado → a chamada volta em 2,0 s e nem o `exiftool.exe` nem o `perl.exe`
  continuam (teste); argumentos pela entrada padrão em UTF-8, quebras de linha recusadas, caminhos
  absolutos (nunca começam com "-"), `-config ""`; Perl 5.32.1 sem "." no `@INC`.
- **Caminhos** (lista + conversão, CR2 intacto, verificação aprovada, pixels = referência): emoji e
  outros alfabetos com nome começando com "-"; `foto [1] #2 %20 ;&'`; `CON`, `NUL`, `COM1`, `AUX`
  (o Windows 11 aceita com extensão); pasta chamada `CON`; CR2 somente leitura. Destino sem permissão
  (ACL negada), inexistente (unidade Q:) ou que é um arquivo → `falha_gravacao`, sem resto.
- **Duas instâncias** (duas filas independentes, ao mesmo tempo, dois `IMG_0001.CR2` → mesma pasta):
  `IMG_0001.png` e `IMG_0001 (1).png`, ambos aprovados, pixels = referência, nada sobrescrito.
- **SQLite:** consultas parametrizadas (teste com `'; DROP TABLE` no nome, Etapa 7); banco ilegível
  não é apagado nem impede a conversão.
- **Dependências:** consulta pública (2026-12-08) — o lote de CVEs da LibRaw de abril de 2026
  (CVE-2026-5318/-20911 no `HuffTable::initval`, CVE-2026-24450 no DNG de ponto flutuante,
  CVE-2026-5342 no NEF) afeta até a 0.22.0 e foi corrigido na 0.22.1; o AeroRAW usa a **0.22.2**. O
  defeito do `xtrans_interpolate` é da 0.22.3 e de sensores X-Trans (Fujifilm). Qualquer falha de
  memória da LibRaw fica isolada no processo de trabalho (D-12) e o fuzzing não achou nenhuma.

### Contraprovas (defeito introduzido de propósito, arquivo restaurado e conferido por SHA-256)
| Defeito introduzido | Resultado |
|---|---|
| ExifTool sem a limpeza das variáveis do Perl | detectado |
| Limpeza volta a apagar o parcial de qualquer processo (unidade e fila) | detectado (2 testes) |
| Destino longo demais só falha depois da revelação | detectado |
| Foto em caminho longo volta a dizer "arquivo não encontrado" | detectado |
| Data de captura inválida volta a ser exigida (unidade e CR2 real) | detectado (2 testes) |
| Relatório volta a ler o nome do computador | detectado (gancho de auditoria) |
| Adobe RGB revelado com a matriz do sRGB (pixels e perfil discordam) | detectado (auditoria de cor) |
| GPS descartado mesmo sem a opção | detectado |
| Publicação que sobrescreve (duas instâncias, mesmo nome) | detectado |
| Relatório adulterado com exceção não tratada no histórico | detectado |
| Relatório enorme lido na linha da interface | detectado |

13 de 13 detectadas, todas na mesma rodada final (depois da suíte completa); cada arquivo alterado
foi restaurado e conferido por SHA-256.

### Limitações e não verificado
- Caminhos longos não são suportados (só avisados): com o suporte ligado no Windows, LibRaw,
  ExifTool e OpenCV precisariam ser verificados um a um (a interface pergunta ao Windows e não
  bloqueia nesse caso, mas a combinação não foi testada — o registro desta máquina não foi alterado).
- Com a data de captura danificada no CR2, o ExifTool pode inventar outra ao copiar
  (`2008:05:2X` → `2008:05:02`); o relatório registra a original.
- O fuzzing danifica arquivos válidos; um CR2 danificado de verdade (erro de cartão) não está no
  acervo. Corrupção de poucos bytes no fluxo RAW continua podendo passar sem aviso (D-20): a imagem
  sai com o defeito que o arquivo tem.
- Cena dominada por altas luzes estouradas: ainda sem CR2 no acervo.
- Exatidão absoluta de cor (contra uma carta de cores fotografada) não verificável sem essa foto: a
  auditoria prova que os três espaços descrevem as mesmas cores, não que elas são as da cena.
- Pasta de rede (UNC) e disco removível não testados.
- Consulta de vulnerabilidades feita só para a LibRaw (a biblioteca que lê o arquivo de fora);
  OpenCV/libpng, zlib, Qt e Python não foram consultados.

---

## Etapa U1 — Fundação visual (código em `src/aeroraw/ui`, 2026-12-10)
`core/` e `jobs/` não foram alterados.

### Testes automatizados
- Suíte completa: **577 passaram em 10 min 58 s** (32 novos), inclusive a regressão dos pixels dos 11 CR2.
- Um teste antigo foi adaptado: exigia que o ícone do programa mudasse com o tema; agora o logo é o mesmo
  em todos, e o teste confere isso.

### Orbes contra o CSS do kit (Firefox, diferença média absoluta, escala 0–255)
| Região | Diferença |
|---|---|
| Interior do disco | 0,74 a 1,26 |
| Sombra externa | 0,29 a 2,61 |
| Aro de 1 px na borda | 9,8 a 13,5 (só a suavização da borda) |

### Contraste (menor valor de cada tema)
| Tema | Texto (65 pares, mínimo 4,5) | Foco e limites (4 pares, mínimo 3) |
|---|---|---|
| Aero claro | 4,81 | 4,11 |
| Aero escuro | 4,95 | 8,75 |
| Simplificado | 5,37 | 5,61 |

### Custo da interface (janela vazia, 6 execuções alternadas de cada, mesma sessão)
| | Antes | Depois |
|---|---|---|
| Abrir e desenhar | 0,87–0,95 s | 0,84–0,87 s |
| Conjunto de trabalho | 102,6–103,5 MB | 98,6–99,2 MB |
| Memória privada | 56,2–57,1 MB | 57,1–57,9 MB |

### Visual
- Galeria capturada a 100%, 125%, 150% e 200%; janela real com conversão de 2 fotos (antes, durante e
  depois), relatório, histórico e comparação capturados nos três temas. Também na largura mínima (940 × 600).
- Defeito achado nas capturas e corrigido: nome do tema Simplificado cortado no seletor.

### Contraprovas (defeito introduzido de propósito, arquivo restaurado e conferido byte a byte)
Sombra com perfil errado; luz circular em vez de elíptica; foco visível com o mouse; movimento reduzido
ignorado (2 pontos); rótulo medido antes da folha; fonte das listas deixada com o Windows; peso 700; tema
aplicado depois da janela; orbe brilhante no Simplificado; contraste original do texto-guia.
**11 de 11 detectadas.** Na primeira rodada foram 9: dois testes eram fracos e foram reforçados.

### Limitações e não verificado
- As capturas foram feitas sem mostrar a janela: passar o mouse, apertar e animar foram conferidos por teste,
  não por uma pessoa.
- Escalas de 100%, 150% e 200% conferidas pela galeria; a janela inteira, só a 125% (a desta tela).
- Windows 10 e leitores de tela não testados.
- O botão-orbe está pronto, mas a tela principal ainda não o usa (entra na U3). O ícone fica muito perto do
  texto nos botões atuais.
- O executável instalado continua com a interface antiga.

---

## Etapa U2 — Moldura de vidro (código em `src/aeroraw/ui/aero`, 2026-12-10)
`core/` e `jobs/` não foram alterados.

### Testes automatizados
- Suíte completa: **622 passaram em 12 min 49 s** (45 novos), inclusive a regressão dos pixels dos 11 CR2. Um dos testes
  novos cria a janela com o Windows de verdade, num processo próprio e sem mostrá-la.
- Um teste da U1 foi ajustado: media os seletores na largura mínima, mas sem tela as letras são quase duas
  vezes mais largas. Agora mede com folga; na largura mínima real, a captura mostra os textos inteiros.

### Moldura contra o CSS do kit (Firefox, 600 × 400, diferença média absoluta, escala 0–255)
| Região | Vidro sobre branco | Vidro sobre preto | Opaca |
|---|---|---|---|
| Barra de título | 2,75 | 1,79 | 2,77 |
| Laterais | 0,87 | 0,53 | 0,39 |
| Linhas | 0,52 | 0,57 | 0,38 |
| Cantos (só suavização da curva) | 6,69 | 7,23 | 8,52 |

Os botões não entram na tabela: os símbolos são desenhos próprios. Foram comparados ampliados, lado a lado.

### Comportamento nativo, com mouse e teclado reais (modo com desfoque)
Todos corretos: ativar; arrastar pelo título; redimensionar por 4 lados e 1 canto; ponteiro sobre cada botão e
brilho que apaga ao sair; maximizar e restaurar pelo botão; apertar e soltar fora não maximiza; duplo clique no
título; arrastar a janela maximizada; arrastar ao topo; Win+Esquerda, Win+Cima, Win+Baixo; menu de encaixe do
Windows 11 (fotografado); botão direito no título; clique no logo; Alt+Espaço; Alt+F4.

Por mensagens enviadas à janela: 14 zonas; 5 ciclos maximizar/restaurar sem deslocar; minimizar e voltar (normal e
maximizada); bloqueio com diálogo aberto; tamanho mínimo; troca para opaco e volta.

### Transparência de verdade (cor do vidro sobre fundo branco / preto)
| Modo | Sobre branco | Sobre preto |
|---|---|---|
| Com desfoque | `#65c5c5` | `#1b7b7b` |
| Sem desfoque | `#71d1d1` | `#187878` |

### Custo (mesma sessão, execuções alternadas)
| | U1 (moldura nativa) | U2 |
|---|---|---|
| Abrir (5 execuções) | 1,41–1,59 s | 1,34–1,55 s |
| Memória privada, janela vazia | 57,2–57,8 MB | 58,8–59,6 MB |
| Conjunto de trabalho, janela vazia | 98,8–99,3 MB | 101,4–102,0 MB |
| Redimensionar, por quadro (3 execuções) | 22,6–28,3 ms | 30,5–33,0 ms (os três modos) |
| CPU em 4 s parada | 0 ms | 0–16 ms |
| Converter o 80D (mediana de 5) | 4,03–4,14 s | 3,99–4,18 s |

### Contraprovas (defeito introduzido de propósito, arquivo restaurado e conferido byte a byte)
**20 de 20 detectadas**: opacidade errada; opaco transparente; ângulo das estrias; linhas sem ajuste de pixel; halo
removido; sem menu de encaixe; maximizada redimensionável; soltar sem apertar; barra de tarefas oculta presa; moldura
redesenhada a cada progresso; barra nativa de volta; janela *layered*; aviso do Windows ignorado; troca automática
gravada por cima da escolha; transparência desligada ignorada; recusa do desfoque escondida; API ausente; fundo preto
(2 pontos); botão direito sem menu.

### Limitações e não verificado
- **Este computador usa DWMBlurGlass e Windhawk, que modificam o compositor do Windows.** O desfoque funciona aqui,
  mas não foi possível conferir num Windows sem modificações. Se não aparecer, o vidro fica sem desfoque; nesse caso
  o programa só consegue avisar se o Windows recusar o pedido, e não se aceitar e ignorar.
- A troca para opaco foi conferida simulando a resposta do Windows, sem mexer nas configurações do usuário.
- Não testados: Windows 10, mais de um monitor, barra de tarefas que se oculta, toque, leitor de tela.
- Uso da GPU não medido. As escalas de 100%, 150% e 200% foram simuladas; só 125% é desta tela.
- Frestas de 1 pixel: conferidas por capturas em 11 tamanhos a 125%, sem teste permanente.
- Encaixada em metade desta tela, a janela fica mais larga que a metade (mínimo de 956; já era 940 antes).

---

## Etapa U3 — Tela principal (código em `src/aeroraw/ui`, 2026-12-10)
`core/`, `jobs/` e `config/` não foram alterados (comparados arquivo a arquivo com a cópia do fim da U2).

### Testes automatizados
- Suíte completa: **645 aprovados, 0 falhas, em 15 min 3 s** (23 novos), inclusive a regressão dos pixels dos 11 CR2.
- O teste da U1 que media o painel de opções na largura mínima agora o abre antes (ele começa fechado).
- **Contraprovas: 24 de 24 detectadas**, numa cópia do projeto. Na primeira rodada foram 23: o teste da
  comparação não via o botão de converter sumir e foi completado.

### Conferência visual
- Capturas sem mostrar a janela: vazia, arrastando, com fotos, Personalizado, convertendo, terminado e janela
  mínima; tema claro a 125% e 200%, escuro a 150%, Simplificado a 100%.
- Janela de verdade na tela: normal, maximizada e em metade da tela (768 de largura: agora cabe).
- Textos cortados com as fontes reais: **0** em 4 larguras, 3 temas, 4 escalas, com e sem fotos, com opções abertas e
  fechadas. A 100% e 150%, 3 escolhas do Personalizado ainda usam reticências (inteiras na lista aberta e na dica).
- Ordem do Tab: barra, lista, opções de cima para baixo, doca.

### Lista com 5000 fotos (tempo na linha da interface, leitura dos arquivos desligada)
| | U2 | U3 |
|---|---|---|
| Adicionar 5000 | 486 ms | 460 ms |
| Selecionar todas | 33 ms | 32 ms |
| Rolar, por quadro | 22 ms | 24 ms |
| Marcar 5000 como "Na fila" | 58 ms | 52 ms |
| Evento de progresso, com desenho | 6,3 ms | 7,0 ms |
| Remover 5000 | 68 ms | 50 ms |

### Custo (execuções alternadas, vidro com desfoque)
| | U2 | U3 |
|---|---|---|
| Abrir (4 execuções) | 1,06–1,52 s | 1,01–1,49 s |
| Memória privada, janela vazia | 59,2–59,5 MB | 59,5–60,3 MB |
| Memória privada depois de 5 conversões | 66–69 MB | 74 MB |
| Redimensionar, por quadro (3 execuções) | 25,8–33,4 ms | 27,9–35,3 ms |
| CPU em 4 s parada | 0 ms | 0 ms |
| Converter o 80D (mediana de 5) | 4,04–4,11 s | 4,05–4,11 s |

### Limitações e não verificado
- Arrastar do Explorador só foi testado com eventos simulados, sem o mouse real.
- Não testados: leitor de tela, toque, Windows 10, mais de um monitor. GPU não medida.
- Abaixo de 1360 × 1120 pixels a 200% (680 × 560 unidades), a janela não cabe na tela.
- As janelas auxiliares (relatório, comparação, histórico, confirmações) continuam como antes até a U4.

---

## Etapa U4 — Janelas auxiliares (código em `src/aeroraw/ui`, 2026-12-10)
`core/`, `jobs/`, `config/` e `resources/` não foram alterados (comparados com a cópia do fim da U3).

### Testes automatizados
- Suíte completa, numa cópia congelada do projeto: **670 aprovados, 0 falhas, em 19 min 8 s** (25 novos), inclusive a regressão dos pixels
  dos 11 CR2.
- **Contraprovas: 31 de 33 detectadas.** As outras duas mostraram código repetido (o Qt já fecha o menu com Esc
  e devolve o foco); ele foi retirado.

### Conferência visual
- Capturas de todas as janelas (menu, "Sobre", histórico vazio e cheio, quatro mensagens, relatório aprovado e
  com falha, comparação, tamanhos mínimos): claro a 125% e 150%, escuro a 150%, Simplificado a 100%.
- Janelas de verdade na tela, com o vidro ligado, nos temas claro e escuro.

### Mouse e teclado reais (usuário ausente): 24 de 24
- Menu, troca de tema pelos quatro caminhos, arrastar, redimensionar e maximizar o histórico, janela de trás
  bloqueada enquanto há um diálogo, Enter e Esc seguros nas mensagens.
- **Arrastar e soltar real entre processos:** o realce aparece, soltar acrescenta as fotos e sair sem soltar
  apaga o realce. A origem foi um programa auxiliar, não o próprio Explorador.

### Limitações e não verificado
- Leitor de tela, toque, Windows 10, mais de um monitor e Windows sem programas que alteram o vidro.
- As janelas de escolher arquivo e pasta seguem o tema do Windows, não o do programa.

---

## Etapa U5 — Revisão final da interface (2026-12-10)
`core/`, `jobs/`, `config/` e `resources/` continuam idênticos aos do fim da U3.

### Testes automatizados
- Suíte completa: **681 aprovados, 0 falhas, em 22 min 43 s** (11 novos), inclusive a regressão dos pixels dos 11 CR2. O código foi conferido por
  SHA-256 antes e depois: é o mesmo que gerou o executável.
- **Contraprovas: 8 de 10 detectadas na primeira rodada.** As outras duas (título do grupo e alinhamento dos dados)
  mostraram que um teste era fraco e que uma correção não atacava a causa. Refeitos, os dois falham sem a correção.
- O desvio dos dados dos testes também foi conferido: sem ele, o teste novo falha.

### Conferência visual
- Capturas nos 3 temas, da tela cheia à janela mínima. Textos cortados com a letra real a 100%, 125%, 150% e 200%: **0**.
- Com a letra cerca de 20% maior, alguns rótulos da barra perdem 1 unidade da folga, sem cortar letra.

### Custo (execuções alternadas, vidro com desfoque)
| | Antes da reformulação | U3 | U5 |
|---|---|---|---|
| Abrir (4 execuções) | 1,75–1,87 s | 1,88–2,30 s | 1,88–1,97 s |
| Memória privada, janela vazia | 56,2–56,5 MB | 59,8–60,1 MB | 61,6–61,9 MB |

Acréscimo da reformulação inteira em repouso: cerca de 5,4 MB (limite: 15 MB).

| | U2 | U5 |
|---|---|---|
| Converter o 80D (mediana de 5; 3 execuções) | 7,13–7,22 s | 7,10–7,12 s |
| CPU em 4 s parada | 0 ms | 0 ms |
| Redimensionar, por quadro | 37,2–39,1 ms | 41,7–42,9 ms |
| Memória privada depois de 5 conversões | 66 MB | 74–75 MB |

O computador estava mais lento que na medição da U3 (4,05 s para a mesma foto); a comparação vale entre as colunas.
- Lista com 5000 fotos, U3 e U5: adicionar 703 e 732 ms; rolar 36 e 39 ms por quadro; remover 105 e 95 ms.
- Menu, "Sobre", histórico, comparação, mensagem e troca de tema, 61 vezes: componentes (212) e janelas (10)
  constantes; memória estável depois do décimo ciclo.

### Pelo executável instalado (259 MB, como o anterior)
- Acionado por Automação da Interface, com dados separados: abriu, converteu 2 fotos, trocou para o escuro, abriu
  histórico e relatório, comparou ("Imagens idênticas") e fechou. Nenhum processo nem arquivo parcial sobrou.
- Pixels dos 2 PNG (350D e 60D) com SHA-256 **igual ao da referência**.
- Os botões e campos têm nome para leitores de tela (lidos pela mesma interface que eles usam).

### Limitações e não verificado
- Uso com um leitor de tela de verdade, toque, Windows 10, mais de um monitor, GPU, outro computador.
- Arrastar a partir do próprio Explorador (só de um programa auxiliar, na U4).
- O executável não tem assinatura: o aviso do SmartScreen continua (Etapa 10).

---

## Etapa 10 — Distribuição (2026-12-10)

### Testes automatizados
- Suíte completa: **682 aprovados, 0 falhas, em 14 min 49 s** (3 avisos de função obsoleta do Qt nos testes).
- `core/`, `jobs/` e `config/` idênticos aos do fim da U5.

### Pacote
| Item | Resultado |
|---|---|
| Pasta do programa | 237 MB, 785 arquivos |
| Instalador | 59,7 MB |
| ZIP portátil | 86,1 MB; íntegro; os 785 arquivos iguais aos da pasta |
| `SHA256SUMS.txt` | confere com os dois arquivos |
| Propriedades do executável | produto, versão 1.0.0, autor e direitos autorais |
| Procura por CR2, FFmpeg, `opengl32sw`, Pillow, pytest, fontes | nenhum |
| Procura pelo e-mail e por caminhos do computador do autor | nenhum |

### Programa empacotado (Automação da Interface, dados separados)
- Os **11 CR2** do acervo convertidos: SHA-256 dos pixels **igual à referência nos 11**.
- Abriu em 1,1 s; histórico e relatório abriram; comparação "Imagens idênticas"; 71 MB de memória privada;
  nenhum processo nem arquivo parcial sobrou.

### Instalação neste computador
1. Versão antiga (cópia manual) e atalho removidos.
2. Instalação silenciosa: 785 de 785 arquivos idênticos ao pacote; atalhos na Área de Trabalho e no menu
   Iniciar; entrada em "Aplicativos instalados" (1.0.0); nada na inicialização do Windows.
3. Desinstalação: pasta, atalhos e entrada removidos; os 18 arquivos de configurações e histórico **idênticos**
   (SHA-256).
4. Reinstalação, e o programa instalado convertendo 2 fotos: abriu em 1,2 s, pixels iguais à referência.

### O que iria para o repositório (simulado com um git temporário fora do projeto)
696 arquivos; nenhum CR2, nada de `dist/` ou `aero-ui-kit/`, nenhuma fonte; nenhum e-mail ou caminho pessoal fora
de `vendor/`.

### Limitações e não verificado
- Testado só neste computador (Windows 11). Não testado: Windows 10, computador sem Python ou outras
  ferramentas de desenvolvimento, outra conta de usuário.
- O instalador foi executado em modo silencioso; as telas do assistente não foram conferidas visualmente.
- Sem assinatura digital: o aviso do SmartScreen aparece para quem baixar. O texto do manual sobre esse aviso não
  foi conferido com um arquivo baixado da internet.

---

## Etapa 11 — Viabilidade da triagem (protótipos em `spikes/`, 2026-12-12)

Nada em `src/` mudou: a suíte e a regressão da conversão não foram rodadas de novo, porque não havia o que
alterasse o resultado.

**Amostra:** 30 fotos.
- 19 do usuário: 17 CR2 e 2 JPG, em `fotos_treinamento/`, locais, todas da mesma câmera.
- 11 CR2 do acervo CC0, sem rosto.
- Rótulos dados por mim olhando as imagens ampliadas, guardados fora do projeto. Rótulos incertos não entram na
  conta (nitidez: 3 fotos; olhos: 4).

### Protótipo completo (`spikes/s40_triagem_prototipo.py`, regras da D-44, sensibilidade "Média")
| Medida | Resultado |
|---|---|
| Nitidez certa | **26 de 27** (erro: IMG_6849, noite tremida com pontos de luz; laplaciano 64,2 acima do limite 40) |
| Olhos certos | **14 de 15** (erro: IMG_8769, olhos semicerrados; nota de piscar 0,117 e 0,034) |
| Tempo por foto (2ª rodada, modelos já carregados) | mediana **0,181 s**, máximo 0,766 s |
| Memória (RSS) | 40 MB antes dos modelos, pico **141 MB** |

### Margem do recorte da malha (mesmo script, `S40_MARGEM`)
| Margem | Nitidez | Olhos | Observação |
|---|---|---|---|
| 1,3 | 26 de 27 | 13 de 15 | IMG_8773 (borrada, olhos fechados) com piscar 0,227 |
| **1,4** | 26 de 27 | **14 de 15** | escolhida |
| 1,5 | 26 de 27 | 13 de 14 | a malha perde o rosto da IMG_6773 (presença 0,55) |

- Segunda passada da malha, com o recorte refeito pelos pontos: nas margens 1,3, 1,4 e 1,5 deu olhos 13/15, 14/15
  e 12/14. A malha perdeu os rostos da IMG_6823 e da IMG_8793. **Recusada.**
- **Instabilidade medida:** a nota de piscar de um mesmo rosto muda com o enquadramento. Na IMG_8773 deu 0,227,
  0,284 e 0,426 nas margens 1,3, 1,4 e 1,5. Fotos perto do limite podem mudar de resposta.

### Sensibilidade (notas da execução com margem 1,4; contagem sobre os rótulos seguros)
| Medida | Baixa | Média | Alta |
|---|---|---|---|
| Rosto, Crete < limite = borrada | 0,30: 3 de 4 borradas achadas, 0 de 10 nítidas marcadas | **0,345: 4 de 4, 0 de 10** | 0,36: 4 de 4, 1 de 10 (IMG_8171, 0,354) |
| Olhos, piscar ≥ limite = fechados | 0,35: 3 de 7 fechados achados, 0 de 8 abertos marcados | **0,25: 6 de 7, 0 de 8** | 0,22: 6 de 7, 0 de 8 |
| Sem rosto, laplaciano p90 < limite | 25: 1 de 2 borradas, 0 de 11 nítidas | **40: 1 de 2, 0 de 11** | 70: 2 de 2, 0 de 11 |

- Folgas: com rosto, nítidas de 0,354 a 0,536 e borradas de 0,245 a 0,318. Olhos abertos até 0,184; fechados a
  partir de 0,284, menos a IMG_8769.
- Sem rosto, o limite 70 pegaria a IMG_6849, mas nas fotos do usuário analisadas sem o rosto houve nítidas com
  47,4 (IMG_8793, rótulo incerto) e 84,8 (IMG_6773). Por isso a noite tremida (64,2) fica no meio delas: o
  laplaciano sozinho não separa esse caso.

### Medidas parciais (s38 e s39)
- **YuNet:**
  - Achou também uma lâmpada, um tambor, uma tatuagem e borrões. A presença da malha ≥ 0,9 eliminou todos; a
    lâmpada teve 0,89.
  - Não achou um baterista de cabeça muito inclinada (IMG_8793).
  - Tempo: cerca de 0,03 s por foto a 1280 px. A malha leva cerca de 0,01 s por rosto.
- **Olhos:** a nota de piscar separa melhor que o EAR. Com o EAR, abertos começam em 0,217, fechados vão até 0,14 e
  a IMG_8769 mediu 0,216. O olho distante de um rosto de perfil deu 0,86, sem sentido.
- **Nitidez, desfoque artificial** (gaussiano σ 1, 2 e 4; movimento de 5, 11 e 21 px): todas as medidas caem de
  forma regular nas 19 fotos.
- **Nitidez no rosto:** o laplaciano simples confunde pele lisa em foco (14,3) com borrão; Crete não confunde.
- **Nitidez da imagem inteira:**
  - Laplaciano p90: borradas de 5,3 a 64,2; nítidas do acervo de 130 a 796.
  - Crete por blocos foi instável.
- **Prévia:** `previa_camera(…, 2592)` leva cerca de 0,09 s. Com 1280, cerca de 0,22 s, por causa da redução em
  NumPy.

### Limitações e não verificado
- A amostra é pequena e de uma câmera só. Os limites foram calibrados nos mesmos dados avaliados (risco de
  sobreajuste). Não há fotos de olhos fechados nítidas e de frente em número suficiente, nem noite tremida sem rosto
  além de uma.
- A paridade das conversões ONNX de terceiros contra o MediaPipe oficial não foi conferida por mim. O autor delas
  informa erro máximo de 0,0148 nas expressões.
- Não medido:
  - PNG já convertido como fonte.
  - O executável empacotado com os modelos.
  - Computador mais fraco.
  - Tempo de carga dos modelos, isoladamente.
- O caso mais lento (0,766 s) não foi identificado.

---

## Etapa 12 — Motor de triagem (2026-12-12)

### Testes automatizados
- Suíte completa: **724 aprovados, 0 falhas, em 14 min 27 s**. Antes eram 682; entraram 42 da triagem. A regressão
  (SHA-256 dos pixels dos 11 CR2) está entre os aprovados. Em `core/`, a única mudança é o acréscimo de duas
  classes de erro.
- `tests/unit/test_triagem.py` (35 testes):
  - classificação, sensibilidades monotônicas, nota, rosto do fundo ignorado;
  - Crete e laplaciano com desfoque e tremido sintéticos, geometria do recorte;
  - cabeçalho JPEG com 3000 versões danificadas;
  - modelos: SHA-256, arquivo ausente ou alterado, pasta com acentos;
  - o módulo de resultado não carrega o OpenCV.
- `tests/integration/test_triagem_corpus.py` (7 testes):
  - acervo inteiro nítido, sem rostos e com o CR2 intacto;
  - processo de trabalho igual ao local, com erro só da foto ruim;
  - resultado igual com 1 e 4 linhas de execução;
  - sem rede nem processos (gancho de auditoria);
  - cancelamento antes e no meio do lote;
  - fotos do usuário, incluindo o rosto grande tremido.
- **Contraprovas** (defeito introduzido, código restaurado e testes de novo verdes):
  1. Classificar só pelo miolo do rosto: 2 testes falharam.
  2. Abrir um socket na triagem: o teste de auditoria falhou.

### Paridade dos modelos (ambiente temporário com `mediapipe` 1.4.0, fora do projeto; 46 rostos ONNX × TFLite, 17 achados pelo MediaPipe)
| Comparação | Maior diferença |
|---|---|
| Malha: ONNX (Etapa 11) × TFLite oficial no `cv2.dnn`, mesmo recorte | 0,0007 px (no recorte de 256) |
| Expressões: ONNX × TFLite oficial, mesma entrada | < 0,00001 |
| Expressões a partir dos pontos do MediaPipe × as do próprio MediaPipe oficial | 0,00001 |
| Ponta a ponta (detector diferente), pontos | erro mediano de 0,7% a 3,2% da distância entre os olhos (exceção: IMG_6823, 12%; causa não investigada) |

- A premissa da carga por bytes foi conferida: o OpenCV não abre nenhum dos dois modelos por um caminho com
  `Usuário João`.
- Tempo por modelo, no OpenCV:
  - Malha: 9,9 ms em TFLite contra 4,3 ms em ONNX.
  - Expressões: 1,8 ms contra 2,0 ms.
  - Carga: 9 a 11 ms para a malha em TFLite e 4 a 5 ms para as expressões. A do YuNet não foi medida
    isoladamente.

### Acerto (`tools/avaliar_triagem.py`; 35 fotos: as 19 de `fotos_treinamento`, as 11 do acervo e as 5 de `tests/corpus_usuario`)
| Sensibilidade | Nitidez (certas / erradas / incertas) | Olhos (certos / errados / incertos) |
|---|---|---|
| Baixa | 25 / 2 / 1 | 10 / 2 / 4 |
| **Média** | **25 / 0 / 3** | **14 / 1 / 1** |
| Alta | 22 / 0 / 6 | 13 / 1 / 2 |

- **Média:**
  - Nitidez incerta em 3 fotos: a noite tremida (IMG_6849), o rosto grande tremido (img_teste (2)) e a ESSA_7, que
    é nítida mas tem a faixa dos olhos em 0,368.
  - Olhos errados em 1 foto: a IMG_8769, com olhos semicerrados.
- **Baixa** só marca os casos claros. Os 2 erros de nitidez são as duas tremidas, que saem como nítidas.
- **O defeito achado e corrigido:**
  - img_teste (2): rosto com 229 px entre os olhos, tremido, mas Crete 0,409 no miolo (seria "nítida").
  - Testei o miolo em outras escalas (original, 60 e 80 px): nenhuma separa nítidas de borradas, porque elas se
    cruzam.
  - Com a faixa dos olhos (0,360), a foto passou a "incerta" na Média e na Alta.
- Tempo por foto: mediana de 0,199 s, máximo de 0,278 s (IMG_8793, 10 rostos). Memória: 39 MB antes dos modelos,
  pico de 145 MB.
  - **Correção (Etapa 13):** esses 145 MB saíram de amostras tiradas entre uma foto e outra. O pico real, dentro da
    análise, é de 218 MB (234 MB no processo de trabalho). A ferramenta agora lê o pico registrado pelo Windows.

### CR2 danificados (`tools/fuzz_cr2.py --quantidade 120 --semente 9`, agora também pela triagem)
- 370 casos em 690 s.
- **0 violações, 0 casos para analisar, 0 ExifTool órfão.**
- Triagem: 243 analisados, 104 `arquivo_corrompido`, 15 `formato_invalido`, 7 `triagem_indisponivel` e 1
  `formato_nao_suportado`.
- A triagem mais lenta levou 0,25 s. Nenhuma queda ou travamento no processo de trabalho.

### Executável empacotado (diagnóstico com a MESMA receita, fora de `dist/`)
- Feito com `packaging/aeroraw.spec`, trocando só o ponto de entrada por um script que roda a triagem. Ele mostra
  que os modelos e as licenças estão em `_internal/aeroraw/resources/modelos` e que a triagem roda empacotada,
  inclusive no processo de trabalho.
- Teste com 4 CR2: 2 do acervo (um de 50 MP) e 2 com rostos.
  - O resultado **igual byte a byte** ao do Python.
  - Dentro do processo de trabalho e fora dele, o resultado foi o mesmo.
- O instalador não foi refeito. A versão 1.0.0 em `dist/` continua sendo a publicada.
- `montar_distribuicao._licencas` acha os textos de todos os componentes, inclusive `YuNet/` e `MediaPipe/`.

### Limitações e não verificado
- Os limites continuam calibrados em poucas fotos e numa câmera só, com 5 rostos borrados. A folga da faixa dos
  olhos é de 0,008.
- A ESSA_7 nítida virou "incerta" por causa da segunda medida. Se aparecerem mais casos assim, será preciso
  recalibrar.
- O olho semicerrado (IMG_8769) continua errado.
- Os rostos muito inclinados ou de perfil a mais de 80° ficam fora da ficha do modelo.
- Ainda não há interface (Etapa 13). Por isso não foi medido o efeito na memória do canal da interface, nem com
  5000 fotos.
- Não testado num computador mais fraco.

## Etapa 13 — Interface da triagem (2026-12-12)

### Testes automatizados
- Suíte completa: **751 aprovados, 0 falhas, em 16 min 45 s** (antes eram 724; entraram 27). A regressão (SHA-256
  dos pixels dos 11 CR2) está entre os aprovados. `core/` e o pipeline não mudaram nesta etapa.
- Depois da suíte mudaram dois textos da janela "Sobre" e a medição de memória de `tools/avaliar_triagem.py`. Os
  584 unitários rodaram de novo e passaram.
- `tests/unit/test_triagem_tela.py` (26 testes, análise trocada por um dublê):
  - sugestão, marca do usuário, filtros e textos;
  - grupos, andamento, cancelamento com descarte do que chega depois, falha refeita foto a foto, modelos ausentes;
  - filtros que desfazem a seleção do que somem; Ctrl+A e remover sem alcançar o escondido;
  - Espaço, clique na caixa, menu, sensibilidade sem nova análise e lembrada;
  - "Converter aprovadas" e o que ficou de fora; janela mínima, três temas, 5000 fotos.
- Ponta a ponta (`test_triagem_corpus`, sem dublês): a janela analisa 2 CR2 no processo de trabalho, o usuário tira
  um das aprovadas, só o outro vira PNG, e os dois CR2 ficam com o mesmo SHA-256.
- **Contraprovas** (defeito introduzido, um teste falhou em cada, código restaurado):
  1. Aceitar o resultado de uma análise cancelada.
  2. "Converter aprovadas" levando também as não aprovadas.

### Medidas
- 5000 fotos fictícias, plataforma sem tela: um grupo de resultados 0,010 s; filtrar 0,064 s; voltar a "Todas"
  0,035 s; trocar a sensibilidade 0,113 s; aprovar todas 0,184 s; remover todas 0,140 s.
- Janela de verdade (sem aparecer na tela), 33 CR2 reais: análise em 7,7 s; maior pausa da interface 18 ms; memória
  da janela de 109 para 111 MB, sem carregar o OpenCV; processo de análise com pico de 234 MB, encerrado 5,1 s
  depois de ficar ocioso.
- Acerto igual ao da Etapa 12 (a medida não mudou).
- Capturas nos três temas, na janela mínima (680 × 560) e em 150%, na pasta temporária (têm rostos).

### Limitações e não verificado
- Análises e marcas não são gravadas: fechar o programa as perde.
- 5000 fotos reais não foram analisadas. Pela mediana de 0,2 s, seriam uns 17 minutos (estimativa).
- Clique, teclado e menu foram testados com eventos gerados pelo Qt; ninguém usou a tela com o mouse.
- O executável e o instalador não foram refeitos nem testados com a tela nova (fica para a Etapa 16).
- A campanha completa de CR2 danificados não foi repetida: em `jobs/triagem.py` só mudou o lugar das importações,
  e a amostra de fuzzing da suíte passou.
- Os limites da triagem continuam calibrados em poucas fotos de uma câmera (Etapa 12).

## Etapa 14 — Motor da IA local (2026-12-12)

Primeiro contra um servidor simulado (`tests/servidor_ia_falso.py`); depois, com autorização do usuário, contra um
**Ollama 0.40.22** real instalado neste computador, com o modelo `qwen3.5:4b` (3,3 GB), só em CPU.

### Testes automatizados
- Suíte completa: **840 aprovados, 0 falhas, em 17 min 2 s** (antes eram 751; entraram 89). A regressão (SHA-256
  dos pixels dos 11 CR2) está entre os aprovados. Em `core/`, só `errors.py` mudou.
- `tests/unit/test_ia.py` (87): endereços aceitos e recusados; leitura de respostas boas e malformadas; nota
  ponderada; arquivo salvo adulterado; os dois formatos de servidor; recusa de nuvem; redirecionamento; respostas
  grandes, cortadas ou interrompidas; texto de sistema igual ao do pedido.
- `tests/integration/test_ia_corpus.py` (2, com CR2 real no processo de trabalho):
  - desligada, o gancho de auditoria não registra conexão alguma;
  - ligada, a única conexão é para `127.0.0.1` na porta escolhida, sem abrir outro programa;
  - a imagem enviada tem 1024 px no lado maior, menos de 500 KB, sem EXIF, e o nome do arquivo não vai junto;
  - o CR2 fica com o mesmo SHA-256;
  - cancelar no meio da geração encerra o processo em menos de 5 s, e o servidor vê a conexão fechar.
- **Contraprovas** (defeito introduzido, testes falharam, código restaurado):
  1. Sem a conferência de modelo remoto: 4 testes falharam.
  2. Sem o trecho encerrável em volta da conversa: o teste de cancelamento falhou.
- A janela continua sem carregar o OpenCV, o `http.client` e o cliente da IA.
- `tools/avaliar_ia.py` contra o servidor simulado: listou, avaliou 2 CR2, recusou o modelo `:cloud` e, sem
  servidor, deu mensagem clara. A linha do ranking saía com vírgulas no lugar dos pontos do nome; corrigida.

### Com o Ollama real (2 CR2 do acervo CC0; 16 GB de RAM, sem placa de vídeo dedicada)
- Instalador oficial com SHA-256 igual ao publicado e assinatura válida da Ollama Inc. O servidor escuta só em
  `127.0.0.1:11434`.
- `tools/avaliar_ia.py` listou e avaliou. O esquema JSON foi aceito, inclusive a nota "número ou nulo".
- Tempo por foto: **104 a 185 s**. Comparação das duas (só texto): 40 s. Pico de memória do Ollama: **4,0 GB**
  (RAM livre mínima de 3,9 GB na primeira avaliação).
- As duas descrições batem com as imagens enviadas (árvore diante de um prédio de tijolos; secador num banheiro).
- Salvar e reler: iguais (em pasta de dados temporária).
- Cancelar no meio da geração: 1,3 s, e o Ollama parou de gerar (0,1 s de CPU nos 10 s medidos depois).
- **Defeito achado e corrigido:** no caminho compatível com a OpenAI (testado no `/v1` do próprio Ollama), o modelo
  gastava todo o limite raciocinando e a avaliação falhava depois de 400 s. O pedido agora leva
  `reasoning_effort: "none"`, repetido sem o campo se o servidor responder 400. Depois: nota 6,3 em 185 s.
- Corrigida também uma corrida no servidor simulado, que fazia um teste de cancelamento falhar às vezes.
- Depois dessas correções: testes da IA 91 aprovados, três vezes seguidas; unitários 673 aprovados. A suíte completa
  (840) rodou antes delas; `core/` e a conversão não mudaram depois.

### Limitações e não verificado
- Um modelo e duas fotos: não é uma avaliação da qualidade das notas. As notas mudam com a finalidade informada
  (a mesma foto teve 6,0 sem finalidade e 5,4 para portfólio).
- LM Studio e llama.cpp não foram testados.
- Modelos `:cloud` não foram experimentados no Ollama real; a recusa só foi testada no simulado.
- A auditoria de rede cobre o processo de trabalho nos testes da suíte; a repetição geral é da Etapa 16.
- O executável e o instalador não foram refeitos.
- A campanha de CR2 danificados não foi repetida: leitura, conversão e verificação não mudaram.

## Etapa 15 — Interface da IA local (2026-12-12)

### Testes automatizados
- Suíte completa: **861 aprovados, 0 falhas, em 19 min** (na Etapa 14 eram 840; entraram 21). A regressão (SHA-256
  dos pixels dos 11 CR2) está entre os aprovados. `core/`, o pipeline e `jobs/` não mudaram nesta etapa.
- Uma primeira execução teve 2 falhas: o botão "Avaliar", ao lado de "Analisar", alargava o painel das fotos e
  espremia a janela mínima. Os dois botões ganharam uma linha própria.
- `tests/unit/test_ia_tela.py` (17, canal dublê): desligada não procura servidor; instruções sem servidor ou sem
  modelo; uma foto por vez; texto puro; confirmação acima de 3 fotos; erros; cancelar; fechar; avaliar de novo;
  ordem e filtro; endereço de fora; comparação; botão da janela; a janela não carrega a rede nem o OpenCV.
- `tests/integration/test_ia_corpus.py` (+2): a janela avalia 2 CR2 pelo processo de trabalho contra o servidor
  simulado, guarda e relê; cancelar fecha a conexão sem registrar falha.
- **Contraprovas** (testes falharam em cada, código restaurado): aceitar resposta de avaliação cancelada; não pedir
  confirmação; mostrar texto do modelo como HTML.

### Pela janela, com o Ollama real (`qwen3.5:4b`, 3 CR2 do acervo CC0)
- A janela achou o modelo, previu "de 6 a 9 min" e avaliou 2 fotos em 331 s (notas 5,7 e 4,6, finalidade
  portfólio). Cancelar a terceira voltou de imediato. A comparação levou 80 s.
- Maior pausa da interface durante o trabalho: 78 ms (plataforma sem tela).
- Depois desse teste mudou o cancelamento (o processo passa a sair como cancelado, e não como falha no registro) e
  a posição do botão; ambos cobertos pela suíte, não repetidos com o modelo real.
- Capturas na plataforma nativa (desligada, sem servidor, com resultados, avaliando, tema claro, janela 680 × 560),
  com respostas de mentira. Acharam observações cortadas e instruções sobrepostas; corrigidas.

### Limitações e não verificado
- Ninguém usou a janela com o mouse; cliques e teclas foram gerados pelo Qt.
- Não testado em outra escala de tela (150%) nem com LM Studio ou llama.cpp.
- As instruções de instalação não foram seguidas num computador limpo.
- O executável e o instalador não foram refeitos (Etapa 16).

## Etapa 16 — Auditoria e versão 1.1.0 (2026-12-13)

### Testes automatizados
- Suíte completa: **863 aprovados, 0 falhas, em 17 min 22 s** (na Etapa 15 eram 861; entraram 2). A regressão
  (SHA-256 dos pixels dos 11 CR2) está entre os aprovados. O pipeline e `_PARAMETROS_FIXOS` não mudaram.
- Uma execução anterior teve 1 falha intermitente em `test_fila.py` (ver "Defeitos achados"). Corrigida, o arquivo
  rodou 10 vezes seguidas sem falha (340 execuções). A suíte que valeu rodou depois de todas as mudanças de código.
- **Fuzzing completo** (`tools/fuzz_cr2.py`, semente 9, 370 casos, com triagem): 0 violações, 0 casos para
  analisar, 0 ExifTool órfão, 784 s. Maiores tempos: lista 0,95 s, triagem 0,33 s, conversão 3,44 s.

### Auditoria de rede e de processos
- Procura no código: só `ia/cliente.py` importa `http.client`; `ia/endereco.py` usa `urllib.parse` (só texto). Nenhuma
  chamada a `platform.platform`/`uname` nem `socket` fora do cliente.
- O teste com ganchos de auditoria da interface (`test_interface_sem_rede_e_so_com_o_processo_de_trabalho`) passou a
  cobrir lista, conversão, **triagem e a janela da IA desligada**: nenhum evento de rede, de registro ou de outro
  programa. **Contraprova:** uma conexão posta em `_carregar_salvas` reprovou o teste (`socket.__new__`); arquivo
  restaurado (SHA-256).

### Defeitos achados e corrigidos
| Defeito | Correção | Contraprova |
|---|---|---|
| Disco cheio ou sem permissão ao guardar o JSON perdia a avaliação de minutos | `avaliar_e_guardar` devolve a avaliação e o motivo; a janela avisa e registra | 2: engolir o motivo no trabalho; ignorá-lo na janela. Os dois reprovaram |
| A primeira versão dessa correção registrava o aviso no processo de trabalho, que não escreve no registro | o motivo volta pela conexão (`FotoAvaliada`) | idem |
| "Comparar em texto" citava "foto 1, 2…" sem dizer quais | lista numerada com nome e nota, da mesma função que monta o pedido | teste da legenda |
| Teste da fila falhava de vez em quando | trava de arquivo no dublê `_anotar` | medido: 4 processos, 8000 linhas: ~2700 perdidas antes, 0 depois (2 rodadas) |

### Pacote 1.1.0
| Item | Resultado |
|---|---|
| Pasta do programa | 241 MB, 794 arquivos |
| Instalador | 62,8 MB |
| ZIP portátil | 89,4 MB; íntegro; os 794 arquivos iguais aos da pasta |
| `SHA256SUMS.txt` | confere com os dois arquivos |
| Propriedades do executável | produto e versão 1.1.0, autor e direitos autorais |
| Procura por CR2, FFmpeg, `opengl32sw`, Pillow, pytest, fontes | nenhum |
| Procura pelo e-mail e por caminhos do computador do autor | nenhum |
| Módulos da triagem e da IA no arquivo do PyInstaller | presentes (`aeroraw.ia.*`, `jobs.avaliacao`, `triagem.*`, `ui.dialogo_ia`) |
| `MANUAL.txt` do pacote | igual a `docs/MANUAL.md` |

### Programa empacotado (Automação da Interface, dados e destino separados, Ollama real)
- Abriu com os 11 CR2 em 1,2 s. "Converter todas": 11 convertidas e verificadas em 66 s; **SHA-256 dos pixels
  igual à referência nos 11** (decodificação pela libpng, fora do código do projeto). Memória privada da janela: 76 MB.
- "Analisar": 11 fotos em 3 s, sem erro.
- "Avaliar" uma foto com o `qwen3.5:4b`: nota 5,3 em 238 s (o modelo estava fora da memória), avaliação guardada.
- Janelas fechadas pelo Windows: o programa saiu com código 0; nenhum processo, parcial ou erro no registro.
- O pacote foi montado e testado duas vezes: a segunda, depois da última mudança de código, é a publicada.

### Instalação neste computador
- 1.1.0 instalada por cima da versão de teste (mesmo `AppId`): os 794 arquivos iguais ao pacote; sobra só o
  desinstalador; atalho na área de trabalho; "Aplicativos instalados" mostra 1.1.0; nada na inicialização do
  Windows. Os 18 arquivos de dados do usuário (fora os registros) **idênticos** (SHA-256). Abriu em 1,4 s.
- Os arquivos da 1.0.0 publicada foram movidos para `dist/1.0.0/` (SHA-256 conferidos depois da mudança).

### Medidas
- Achar as avaliações guardadas calcula o SHA-256 de cada CR2: ~0,9 GB/s com os 11 CR2 (321 MB) já em cache.
  Mil fotos de 25 MB: uns 30 s, mais em disco lento (estimativa a partir da medida, não medida com mil fotos).

### Limitações e não verificado
- A primeira foto avaliada levou ~4 min (238 e 239 s em duas rodadas, com o modelo carregado do disco); a janela e o
  manual dizem "2 a 3 min". Na Etapa 14, cada foto levou de 104 a 185 s.
- Ninguém usou a janela da IA com o mouse; não testado em 150%, com LM Studio ou llama.cpp, nem no Windows 10.
- Modelos `:cloud` recusados só contra o servidor simulado (não se baixou um modelo de nuvem no Ollama real).
- Sem assinatura digital: o SmartScreen avisa na primeira execução.
- O instalador rodou em modo silencioso; as telas do assistente não foram conferidas nesta etapa.

## Etapa 17 — Recalibração da triagem (2026-12-13)

### Amostra
36 fotos do usuário (34 CR2 e 2 JPG, todas de uma Canon EOS Rebel T6) e os 11 CR2 do acervo. Os rótulos vieram dos
nomes que o usuário deu aos arquivos; "foco" = erro de foco (confirmado por ele). "Olho fechado" e "escura demais"
não entram na conta de nitidez. Rótulos e medidas ficam em `%LOCALAPPDATA%\AeroRAW_calibracao`, fora do projeto.

### Acertos (certas / erradas / incertas)
| Sensibilidade | Nitidez antes | Nitidez depois | Olhos (não mudaram) |
|---|---|---|---|
| Baixa | 30 / 7 / 2 | 30 / 7 / 2 | 17 / 1 / 1 |
| Média | 28 / 5 / 6 | 28 / 3 / 8 | 18 / 0 / 1 |
| Alta | 28 / 2 / 9 | 28 / 2 / 9 | 15 / 1 / 3 |

- Mudou só o limite de cima do laplaciano (D-44). Na "Média", dois erros viraram "incerta"; nenhum erro novo.
- Limites de rosto testados e **não adotados**: ganhavam no máximo uma foto.
- Tempo por foto: mediana 0,197 s; pico de memória 220 MB.

### Testes automatizados
- Suíte completa: **865 aprovados, 0 falhas, em 17 min 26 s** (2 novos). A regressão dos 11 CR2 está entre eles; a
  conversão não mudou.

### Limitações
- Ajuste e medição nas mesmas fotos: os números são otimistas, sem conjunto separado de validação.
- Três borradas ainda passam como nítidas na "Média": as medidas delas se sobrepõem às das fotos boas.
- Uma só câmera. A nitidez sem rosto continua apoiada em poucas fotos.
- O programa instalado e a 1.1.0 publicada usam os limites antigos.

