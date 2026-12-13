# ROADMAP.md — AeroRAW Converter

Protocolo: cada etapa só começa com **autorização explícita** do usuário. Antes de iniciar,
apresentar objetivo, modelo, esforço, justificativa, arquivos, critérios e riscos. Ao terminar,
relatar implementação, testes reais, limitações, progresso e modelo/esforço da próxima etapa.

## Modelo e esforço recomendados

| # | Etapa | Modelo | Esforço | Status |
|---|---|---|---|---|
| 1 | Pesquisa e arquitetura | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-07) |
| 2 | Motor de leitura RAW | Claude Sonnet 5.5 | Alto | ✅ Concluída (2026-12-07) |
| 3 | Pipeline de processamento | Claude Opus 5.5 | Extra alto | ✅ Concluída (2026-12-07) |
| 4 | Exportação PNG 16 bits | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-07) |
| 5 | Validação de qualidade | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-07) |
| 6 | Interface gráfica | Claude Sonnet 5.5 | Alto | ✅ Concluída (2026-12-07) |
| 7 | Conversão em lote | Claude Sonnet 5.5 | Alto | ✅ Concluída (2026-12-08) |
| 8 | Otimização | Claude Opus 5.5 | Extra alto (escolha do usuário) | ✅ Concluída (2026-12-08) |
| 9 | Testes e auditoria | Claude Opus 5.5 | Extra alto | ✅ Concluída (2026-12-08) |
| U1 | Interface: fundação visual | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-10) |
| U2 | Interface: moldura de vidro | Claude Opus 5.5 | Extra alto | ✅ Concluída (2026-12-10) |
| U3 | Interface: tela principal | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-10) |
| U4 | Interface: janelas auxiliares | Claude Sonnet 5.5 (feita com o Opus 5.5) | Alto | ✅ Concluída (2026-12-10) |
| U5 | Interface: revisão final | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-10) |
| 10 | Distribuição | Claude Sonnet 5.5 | Alto (revisto na Etapa 9) | ✅ Concluída (2026-12-10) |
| 11 | Viabilidade da triagem | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-12) |
| 12 | Motor de triagem | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-12) |
| 13 | Interface da triagem | Claude Sonnet 5.5 | Alto | ✅ Concluída (2026-12-12) |
| 14 | Motor da IA local (Ollama ou compatível, só localhost) | Claude Sonnet 5.5 | Alto | ✅ Concluída (2026-12-12) |
| 15 | Interface da IA local | Claude Sonnet 5.5 | Médio | ✅ Concluída (2026-12-12) |
| 16 | Auditoria e versão 1.1.0 | Claude Opus 5.5 | Alto | ✅ Concluída (2026-12-13) |
| 17 | Recalibração da triagem (extra) | Claude Sonnet 5.5 | Médio | ✅ Concluída (2026-12-13) |

Etapas 11 a 16: novas funcionalidades de `PROMPT_NOVAS_FUNCIONALIDADES.md`. A avaliação por IA na nuvem saiu do
plano por decisão do usuário; fica só a IA local.

## Etapas

### Etapa 1 — Pesquisa e arquitetura ✅
Tecnologias, licenças, algoritmos e arquitetura validados com medições (ver DECISIONS.md).

### Etapa 2 — Motor de leitura RAW ✅
- `core/raw_decoder.py`: abrir CR2 somente leitura; inspeção (dimensões, tipo Bayer vs sRAW/mRAW,
  níveis de preto/branco, WB, orientação); erros tipados (inexistente, não-CR2, corrompido,
  não suportado).
- `core/hashing.py`: SHA-256 em blocos.
- `core/metadata.py` (parte de leitura): marca/modelo/lente via ExifTool.
- `jobs/worker.py`: processo isolado; falha da LibRaw não derruba o processo principal.
- `logging_setup.py`, `config/settings.py` (mínimo).
- Testes: 7 CR2 reais, arquivos truncados/alterados/não-RAW, SHA-256 preservado.
- **Conclusão:** todos os CR2 inspecionados corretamente; corrompidos geram erro claro sem travar.

### Etapa 3 — Pipeline de processamento ✅
- `core/white_level.py` (D-16), `core/color.py` (perfis e LUT), `core/demosaic.py` (catálogo e
  memória), `core/geometry.py` (recorte da câmera e orientação), `core/pipeline.py`, `config/modes.py`.
- D-16 e D-19 resolvidas; matriz de cor da LibRaw mantida (D-23); D-22 a D-26 registradas.
- Comparação objetiva (referência real) e visual dos 7 algoritmos; AHD padrão.
- **Conclusão:** uint16 H×W×3 nos 3 espaços, 11 de 11 arquivos revelados, altas luzes neutras,
  equivalência pixel a pixel com a LibRaw linear + curva do perfil, 174 testes passando.

### Etapa 4 — Exportação PNG 16 bits ✅
- `core/png_writer.py` (iCCP, eXIf, tEXt, níveis 0–9, faixas, visões não contíguas),
  `core/gravacao.py` (atômica; renomear/pular/substituir), `core/validator.py` (verificação antes de
  publicar), `core/metadata.gerar_bloco_exif` (Orientation=1, dimensões, ColorSpace coerente).
- `jobs/tasks.converter_arquivo`: conversão completa no processo de trabalho.
- ICC v4 confirmado no WIC/ICM do Windows e no Firefox (D-07). XMP/iTXt não foi necessário.
- **Conclusão:** 11 de 11 PNGs com pixels idênticos à revelação pela libpng, ICC e EXIF idênticos,
  `exiftool -validate` sem erros; 241 testes passando.
- Pendente do usuário: opção "remover dados pessoais" (D-09).

### Etapa 5 — Validação de qualidade ✅
- `core/validator.py`: itens com evidência; metadados lidos de volta pelo ExifTool antes da
  publicação (D-28). `core/relatorio.py`: relatório técnico JSON + texto pt-BR, inclusive de falhas.
- `core/metricas.py` (PSNR/SSIM por faixas, conferido contra o scikit-image) e `tools/comparar.py`:
  só entre duas conversões (D-29).
- Regressão: SHA-256 dos pixels dos 11 CR2 (`tests/regressao`, `tools/gerar_referencias.py`).
- **Conclusão:** 11 itens por conversão, 5 contraprovas detectadas, 305 testes passando;
  verificação +0,4 s por arquivo.

### Etapa 6 — Interface gráfica ✅
- `ui/` (janela, temas, ícones, opções, diálogos, executor), `jobs/previa.py`, `tools/abrir.py`,
  `python -m aeroraw`.
- Arrastar e soltar, miniaturas, inválidos identificados, 3 modos, conversão do arquivo selecionado,
  comparação revelação × PNG, relatório, 3 temas, configurações lembradas (D-30 a D-32).
- **Conclusão:** pixels pela interface iguais à referência; sem travar durante a conversão; fechar no
  meio não deixa nada; 100 MB em repouso ao abrir; 375 testes passando.

### Etapa 7 — Conversão em lote ✅
- `jobs/fila.py`, `jobs/historico.py`, `core/progresso.py`; progresso e cancelamento no processo de
  trabalho; importação de pastas; seleção múltipla; paralelismo 1–4 limitado pela RAM; histórico;
  abrir pasta de destino (D-33 a D-35).
- **Conclusão:** 11 de 11 PNGs com pixels iguais à referência com 1, 2 e 3 processos; cancelar e
  fechar não deixam parciais; falhas não param a fila.

### Etapa 8 — Otimização ✅
- `core/paralelo.py`; compressão PNG paralela; curva + estatísticas numa passada paralela; EXIF,
  leitura de volta e SHA-256 em segundo plano; verificação por arquivo mapeado; OpenBLAS com 1 linha;
  cancelamento imediato na revelação; Job Object; lista em grupos; estimativa pelo tipo do RAW;
  opção "Remover dados pessoais" (D-09, decisão do usuário) (D-36).
- **Conclusão:** conversão 2,4–2,7× mais rápida com pixels idênticos; pico de memória inalterado;
  cancelar na revelação de 50 MP em < 0,1 s; falta de memória vira erro tipado.
  `docs/PERFORMANCE_REPORT.md`.

### Etapa 9 — Testes e auditoria ✅
- Suíte completa, arquivos corrompidos (fuzzing), lacunas do acervo (GPS, ISO alto; retrato real
  coberto pelas fotos do usuário na Etapa 8), auditoria de cor e integridade, segurança (caminhos,
  subprocessos, argumentos do ExifTool, SQLite).
- **Conclusão (D-37):** `tools/fuzz_cr2.py` (370 CR2 danificados, sem violação); 6 defeitos achados e
  corrigidos (data de captura inválida recusava a foto; limpeza apagava parcial de outra instância;
  variáveis do Perl quebravam ou injetavam código no ExifTool; caminho longo com mensagem enganosa;
  relatório lia o nome do computador; relatório adulterado derrubava o histórico); cor de ponta a
  ponta com ΔE2000 ≤ 0,074; preto correto em ISO 3200; sem rede nem outros programas (ganchos de
  auditoria).

### Etapas U1 a U5 — Reformulação da interface (Aero UI Kit, D-38)
Antes da Etapa 10, por pedido do usuário. Nenhuma delas altera `core/` nem `jobs/`. Limites: até 15 MB a
mais em repouso e nenhuma animação contínua.
- **U1 — Fundação visual ✅:** cores, fonte, orbes, símbolos, logo, botão-orbe, folha de estilo, galeria.
- **U2 — Moldura ✅ (D-39):** vidro em três modos com troca automática, barra de título, botões,
  ativo/inativo (`ui/aero/moldura.py`, `ui/aero/vidro.py`, `janela.py`, `settings.py`; `app.py` não
  precisou mudar). Conferido com mouse e teclado reais.
- **U3 — Tela principal ✅ (D-40):** novo layout, doca de vidro, cartões de modo, estado vazio, arrastar. Validação:
  testes atuais, lista com 5000 fotos, vários tamanhos. Herdado da U2: largura mínima menor (hoje 956; metade
  desta tela são 768), um só logo e nome no topo, espaço entre ícone e texto nos botões.
- **U4 — Janelas auxiliares ✅ (D-41):** relatório, comparação, histórico, confirmações, menu do logo, avisos.
- **U5 — Revisão final ✅ (D-42):** crítica e refinamento, medições, novo executável, suíte completa.

### Etapa 10 — Distribuição ✅ (D-43)
- PyInstaller onedir (portátil), Inno Setup (instalador), manual, documentação técnica,
  instruções de compilação, avisos de licenças de terceiros.

### Etapa 11 — Viabilidade da triagem ✅ (D-44)
- Spikes s38 (rostos e olhos), s39 (nitidez) e s40 (protótipo completo, com acerto, tempo e memória).
- **Conclusão:** viável sem dependência nova de Python. São três modelos ONNX (cerca de 6,0 MiB) rodando no
  `cv2.dnn`. Em 30 fotos: nitidez certa em 26 de 27 e olhos certos em 14 de 15. Mediana de 0,18 s por foto e pico
  de 141 MB. Os limites foram calibrados nos mesmos dados, então há risco de sobreajuste.

### Etapa 12 — Motor de triagem ✅ (D-44)
- `aeroraw/triagem/` e `jobs/triagem.py`, modelos oficiais em `resources/modelos/`, sensibilidade Baixa, Média e
  Alta com faixa "incerta", cancelamento imediato, licenças, fuzzing e `tools/avaliar_triagem.py`.
- **Conclusão:** paridade com o MediaPipe oficial, resultado idêntico no executável empacotado, sem rede.
  "Média" nas 35 fotos rotuladas: nitidez com 0 erros (3 incertas) e olhos com 1 erro (1 incerto). Conversão
  intocada.

### Etapa 13 — Interface da triagem ✅ (D-45)
- "Analisar", filtros, sensibilidade, indicadores, caixa de aprovação e "Converter aprovadas" pela
  `jobs/fila.Lote`. Análise em canal próprio, em grupos de 4.
- **Conclusão:** 5000 fotos fictícias filtradas, reclassificadas e removidas em menos de 0,2 s por ação; 33 CR2
  reais analisados em 7,7 s com a janela sem pausa maior que 18 ms. Conversão intocada.
- O processo de análise usa até ~0,23 GB enquanto vive (considerar na Etapa 14, junto com o modelo local).

### Etapa 14 — Motor da IA local ✅ (D-46)
- `aeroraw/ia/` (endereço, texto de sistema, resposta, armazenamento, cliente), `jobs/avaliacao.py` e
  `tools/avaliar_ia.py`. Só localhost; modelos de nuvem recusados.
- **Conclusão:** desligada, não lê a foto nem conecta; endereço de fora recusado; resposta malformada vira erro
  claro; cancelar encerra o processo e o servidor para de gerar. Conferido com um Ollama real (`qwen3.5:4b`):
  104 a 185 s por foto, pico de 4,0 GB.

### Etapa 15 — Interface da IA local ✅ (D-47)
- Ligar e desligar, endereço, modelo e finalidade; avaliar 1 foto ou várias; nota geral, tabela de critérios, ponto
  forte, limitação, melhoria e confiança; ordenar e filtrar pela nota. Texto do modelo sempre como texto puro.

### Etapa 16 — Auditoria e versão 1.1.0 ✅
- Suíte completa, fuzzing, gancho de rede, pacote, instalador e documentação.
- **Conclusão:** 3 defeitos corrigidos (avaliação perdida com disco cheio, comparação sem legenda, teste da fila
  intermitente). Suíte com 863 aprovados e 0 falhas; fuzzing com 370 casos e 0 violações. O programa empacotado
  converteu os 11 CR2 com pixels iguais à referência, analisou e avaliou com o Ollama real. Versão 1.1.0 instalada
  neste computador.
- **Fim das etapas planejadas.**
