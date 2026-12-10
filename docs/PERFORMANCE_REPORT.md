# Relatório de desempenho — AeroRAW Converter (Etapa 8)

_Medições de 2026-12-08. Só aparecem números medidos nesta máquina; o que não foi medido está dito._

## Máquina e ambiente
- Windows 11, processador de 6 núcleos (12 linhas de execução), 15,4 GB de RAM, SSD.
- Python 3.12.10, rawpy 0.28.0 / LibRaw 0.22.2, NumPy 2.5.5, OpenCV 5.1.0 (libpng), ExifTool 13.66.
- Arquivos no cache do Windows (já lidos antes): os tempos medem processamento, não o disco.
- **Não medido:** computador de 4 GB de RAM, processador de 2 núcleos, HD mecânico, pasta de rede.

## Resumo
| O que | Antes (Etapa 7) | Depois (Etapa 8) |
|---|---|---|
| Conversão 22 MP (5D Mark III) | 15,1 s | **5,5 s** |
| Conversão 50 MP (5DS R) | 28,5 s | **11,7–12,0 s** |
| Conversão 18 MP em retrato (Rebel T6, foto do usuário) | 11,1 s | **4,5–4,6 s** |
| Pico do processo de trabalho, 50 MP (conjunto de trabalho) | 845 MB | 849 MB |
| Memória privada reservada pela OpenBLAS, por processo | ~363 MB | 0 |
| Janela ao abrir (memória privada comprometida) | 406–407 MB | **57 MB** |
| Lista de 300 fotos | 158,1 s | **59,7 s** |
| Lote de 6 fotos, 1 por vez | — | 32,0 s (2 ao mesmo tempo: 23,1 s; 3: 20,5 s) |
| Cancelar durante a revelação de 50 MP | 6,2 s | **0,03–0,09 s** |
| Pixels | — | **idênticos** (SHA-256) nos 3 acima e nos 11 da regressão |

## Como foi medido
- **Conversão:** `converter_arquivo` completo (SHA-256 do CR2 antes e depois, revelação AHD,
  ProPhoto, PNG nível 6 filtro Up, EXIF, verificação pela libpng, leitura de volta pelo ExifTool,
  publicação), num processo Python novo, com cronômetros em volta das funções internas. "Antes":
  o mesmo script sobre o código da Etapa 7, rodado no início desta etapa. "Depois": duas rodadas.
- **Pixels:** o SHA-256 dos pixels de cada conversão "depois" foi comparado com o "antes":
  iguais nos três arquivos. A regressão (`tests/regressao`) confere os 11 CR2 do acervo.

## Onde o tempo estava e o que mudou (5D Mark III, 22 MP)
| Fase | Antes | Depois | O que mudou |
|---|---|---|---|
| Gravação do PNG (filtro + deflate) | 7,38 s | 1,35 s | compressão em paralelo (técnica do pigz) |
| Revelação (LibRaw) | ~1,7 s | ~1,7 s | nada: a LibRaw é sequencial |
| Curva do perfil + estatísticas | 1,33 s | 0,69 s | uma passada só, em paralelo |
| Bloco EXIF (ExifTool) | 1,57 s | 0 no caminho crítico | gerado durante a revelação |
| Leitura de volta (ExifTool) + SHA-256 dos pixels | 0,73 s | 0 no caminho crítico | junto com a decodificação |
| Decodificação pela libpng | 1,11 s | 0,84 s | arquivo mapeado, sem cópia |
| Versão do ExifTool | 0,21 s | 0 no caminho crítico | junto com a revelação |

O que resta no caminho crítico: revelação da LibRaw, compressão (já paralela) e a decodificação de
verificação pela libpng (sequencial por natureza e obrigatória).

### Compressão em paralelo (5D Mark III, 22 MP, nível 6, filtro Up)
| Linhas de execução | 1 | 4 | 6 |
|---|---|---|---|
| Tempo de compressão | 7,2 s | 2,0 s | 1,5 s |

Tamanho igual ao do fluxo único (+0,01%). O arquivo é idêntico byte a byte com 1, 2, 3 ou 8 linhas
(teste). Nível padrão mantido: níveis 4 a 9 dão o mesmo tamanho (± 0,01%) em fotos reais e o 6
custa ~6% a mais que o 4; o nível 1 é 41% mais rápido, mas ~1% maior (D-05).

### Os três arquivos, fase a fase (depois)
| Arquivo | Revelação | Gravação | Verificação | Total |
|---|---|---|---|---|
| 5D Mark III (22 MP) | 2,51–2,52 s | 1,35–1,37 s | 1,20–1,23 s | 5,51–5,55 s |
| 5DS R (50 MP) | 5,33–5,72 s | 3,05–3,08 s | 2,69–2,73 s | 11,72–12,02 s |
| Rebel T6 retrato (18 MP) | 2,14–2,22 s | 1,06–1,09 s | 0,89 s | 4,51–4,63 s |

## Memória
| Arquivo | Pico antes | Pico depois |
|---|---|---|
| 5D Mark III | 395 MB | 398 MB |
| 5DS R | 845 MB | 849 MB |
| Rebel T6 retrato | 338 MB | 342 MB |

(conjunto de trabalho do processo, amostrado pela própria conversão.)

- O paralelismo não aumentou o pico: as faixas de trabalho têm 1–2 MB e há no máximo núcleos + 1
  em andamento (~12 MB temporários por linha na curva e nas estatísticas).
- **Memória privada:** a OpenBLAS do NumPy reservava ~30 MB por núcleo em cada processo (363 MB com
  12 linhas), mesmo sem uso; o AeroRAW não faz álgebra linear e agora usa uma linha
  (`OPENBLAS_NUM_THREADS=1`). A verificação lê o PNG mapeado na memória em vez de copiá-lo:
  5DS R 1179 → 953 MB de memória privada no pico da verificação (as páginas mapeadas são as
  primeiras que o Windows descarta se faltar memória).
- O pico que resta é o da LibRaw durante a revelação (~822 MB no 5DS R), fora do controle do AeroRAW.

### Memória limitada à força (5DS R, limite por Job Object no processo de trabalho)
| Limite | Resultado | Tempo | Pico privado | Parciais deixados |
|---|---|---|---|---|
| 400 MB | `MemoriaInsuficiente` ("Memória insuficiente para processar este arquivo.") | 2,2 s | 255 MB | 0 |
| 600 MB | `MemoriaInsuficiente` | 2,7 s | 594 MB | 0 |
| 1000 MB | convertido, pixels iguais à referência | 11,4 s | 816 MB | 0 |
| 1600 MB | convertido, pixels iguais à referência | 12,2 s | 815 MB | 0 |

Sem travar e sem derrubar o programa. Na primeira medição, 400 e 600 MB davam "falha de
decodificação": a LibRaw 0.22 relata a falta de memória como `LibRawMemPoolOverflowError`. Corrigido
(traduzido como memória insuficiente) e medido de novo (tabela acima). Isso simula um computador
com pouca memória livre; **não é** um teste num computador de 4 GB.

## Lote (fila real, `jobs/fila.Lote`, processo novo por foto)
Seis fotos: as 5 do usuário (Rebel T6, 18 MP, 4 em retrato) e uma do 5D Mark III (22 MP).

| Fotos ao mesmo tempo | Núcleos por conversão | Tempo do lote | Convertidas |
|---|---|---|---|
| 1 (padrão) | 8 | 32,0 s | 6/6 |
| 2 | 4 | 23,1 s | 6/6 |
| 3 | 2 | 20,5 s | 6/6 |

Com a conversão já paralela por dentro, a vantagem de várias fotos ao mesmo tempo caiu: o que
sobra são as partes sequenciais (LibRaw, libpng, partida dos processos). O padrão continua 1, o
que usa menos memória. Na Etapa 7, as 11 fotos do acervo levavam 154,8 s com 1 por vez; esse lote
não foi repetido nesta etapa.

## Lista de fotos
| Medida | Antes | Depois |
|---|---|---|
| 300 fotos (16 CR2 ligados 300 vezes, processo de trabalho já iniciado) | 158,1 s (0,53 s/foto) | **59,7 s** (0,20 s/foto) |
| Primeira miniatura disponível | 0,63 s (1 foto) | 0,96 s (grupo de 4) |
| 16 fotos pela janela (sem exibir) | — | 4,5 s |

Antes: uma partida do ExifTool e o SHA-256 do arquivo inteiro por foto. Depois: uma partida por
grupo (4, depois 12) e nenhum SHA-256 (a lista não grava nada; a conversão confere o SHA-256
antes e depois). O que sobra por foto é abrir o CR2 e reduzir a miniatura JPEG.

## Janela (plataforma nativa, sem exibir; duas execuções iguais)
| Momento | Conjunto de trabalho | Memória privada (comprometida) |
|---|---|---|
| Ao abrir | 101 MB | 57 MB |
| Com 16 fotos na lista | 110 MB | 66 MB |
| Mesma medição SEM a correção da OpenBLAS (contraprova) | 97–106 MB | **406–415 MB** |

A memória comprometida conta contra o limite do Windows (RAM + arquivo de paginação) mesmo sem
ser usada: num computador de 4 GB, ~350 MB a menos por processo fazem diferença. Meta da janela
(≤ 120 MB) cumprida; tirar o NumPy da janela foi descartado (D-36).

## Cancelamento
Pedido durante a revelação do 5DS R (50 MP), 0,5 s, 1,5 s e 3,0 s depois do início dela:
**62, 31 e 94 ms** até a conversão parar (antes: 6,2 s, encerramento forçado após 5 s). Nada
gravado no destino. Fora da revelação o cancelamento continua cooperativo (D-33).

## ExifTool
- Partida do ExifTool: ~0,2–0,3 s cada. Antes eram 4 partidas no caminho crítico por conversão; agora
  1 (leitura dos metadados do CR2, necessária para decidir o recorte), e as outras correm em paralelo.
- `-stay_open` (processo do ExifTool sempre aberto) foi **descartado**: as partidas que restaram
  já não estão no caminho crítico, e um processo extra ficaria ocupando memória.
- Job Object: um ExifTool ocupado morre junto com o processo de trabalho encerrado à força
  (contraprova sem o Job: 2 de 2 processos do ExifTool continuaram vivos).

## O que não foi otimizado (e por quê)
- **Revelação da LibRaw** (~1,7 s em 22 MP; ~3,8 s em 50 MP): sequencial dentro da biblioteca;
  paralelizá-la exigiria compilar a LibRaw com OpenMP (fora do escopo e com risco para a
  reprodutibilidade dos pixels).
- **Decodificação de verificação pela libpng** (0,6–1,9 s): sequencial por natureza; é a prova de
  integridade e não pode ser trocada por algo mais rápido e menos independente (D-10).
- **Pico de memória da revelação**: dentro da LibRaw.
- **Nível de compressão**: mantido em 6 (D-05).

## Reproduzir
Os scripts de medição desta etapa foram usados fora do projeto (pasta temporária da sessão). As
partes permanentes viraram testes: `tests/unit/test_paralelo.py`, `tests/unit/test_png_writer.py`
(arquivo idêntico com 1–8 núcleos), `tests/integration/test_etapa8_corpus.py` (cancelamento < 1,5 s,
dados pessoais, retratos reais, resultado igual com 1 e 8 núcleos), `tests/unit/test_worker.py`
(Job Object, prioridade, OpenBLAS) e a regressão de pixels.
