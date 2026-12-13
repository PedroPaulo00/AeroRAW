# CHANGELOG.md

Formato baseado em "Keep a Changelog". Versões seguem SemVer.

## [Não lançado]

### Etapa 17 — Recalibração da triagem (2026-12-13)
#### Alterado
- Triagem sem rosto: o laplaciano precisa ser maior para a foto passar como nítida (Média 70 → 110; Alta
  100 → 125). Duas fotos borradas que eram aprovadas agora vão para revisão. A nota de 0 a 100 acompanha (50 em 62).
- Só no código: o instalador 1.1.0 não foi refeito.

## [1.1.0] — 2026-12-13

Resumo da versão (detalhes nas etapas abaixo):
- **Triagem**: "Analisar" aponta fotos borradas e de olhos fechados, no próprio computador, sem rede. Filtros,
  sensibilidade, caixa de aprovação e "Converter aprovadas".
- **Avaliação por IA local** (opcional, desligada): "Avaliar" pede notas a um modelo do Ollama (ou compatível) que
  roda neste computador. O AeroRAW não traz nem baixa a IA; modelos "na nuvem" são recusados.
- A conversão CR2 → PNG não mudou: os pixels dos 11 CR2 de referência são os mesmos da 1.0.0.

### Etapa 16 — Auditoria e versão 1.1.0 (2026-12-13)
#### Corrigido
- Uma avaliação de minutos se perdia se o disco recusasse a gravação (cheio, sem permissão). Agora ela é mostrada
  mesmo assim, a janela avisa que ela não ficou guardada e anota o motivo no registro, e o temporário é apagado
  (`jobs/avaliacao.avaliar_e_guardar` e `FotoAvaliada`).
- "Comparar em texto" falava da "foto 1", "foto 2"… sem dizer quais eram: a janela agora mostra a lista numerada,
  com nome e nota, na mesma ordem que o modelo recebe.
- Teste da fila falhava de vez em quando: no Windows, dois processos anotando no mesmo arquivo de eventos perdiam
  linhas. O dublê de teste usa uma trava de arquivo (o programa não muda).
#### Alterado
- Versão 1.1.0. README e manual: triagem, IA local, privacidade da comparação e nomes dos arquivos da 1.1.0.
- O teste de auditoria da interface (sem rede, só o processo de trabalho) passa também pela triagem e pela janela
  da IA desligada.

### Etapa 15 — Interface da IA local (2026-12-12)
#### Adicionado
- Botão "Avaliar" (Ctrl+Shift+I) e a janela "Avaliação por IA": ligar, modelo, finalidade, andamento, cancelar,
  nota geral, critérios, ponto forte, limitação, melhoria, confiança, ordenar e filtrar pela nota, comparar.
- Sem Ollama ou modelo, instruções do que instalar. Seção no manual.
- `ui/ia_na_tela.py`, `ui/dialogo_ia.py`, `Canal.cancelar`.
#### Alterado
- "Analisar" passou para uma linha própria, abaixo do título da lista.
- `ModeloIA` foi para `ia/resultado.py`: a janela não carrega o cliente de rede.

### Etapa 14 — Motor da IA local (2026-12-12)
#### Adicionado
- `aeroraw/ia/`: `endereco` (só localhost), `prompt` (texto de sistema e esquema JSON), `resultado` (leitura da
  resposta e nota ponderada), `armazenamento` (por SHA-256) e `cliente` (Ollama ou compatível com a OpenAI).
- `jobs/avaliacao.py`: avaliar uma foto, ler as salvas e comparar, no processo de trabalho.
- `tools/avaliar_ia.py`: listar modelos, avaliar e ordenar pela linha de comando. Ainda não há tela.
- Configurações `ia_ativada` (desligada), `ia_endereco` e `ia_modelo`.
- Seis erros `IA...`, com mensagem em português.
- Testes: `tests/unit/test_ia.py`, `tests/integration/test_ia_corpus.py` e `tests/servidor_ia_falso.py`.
#### Segurança
- Modelos de nuvem repassados pelo servidor local são recusados antes de qualquer envio (D-46).
#### Corrigido
- Modelo que raciocina, em servidor compatível com a OpenAI, devolvia resposta vazia e cortada.

### Etapa 13 — Interface da triagem (2026-12-12)
#### Adicionado
- Botão "Analisar" (Ctrl+Shift+A), com andamento e "Cancelar" na doca.
- Em cada foto: nitidez e olhos na lista, caixa de aprovação (clique, Espaço ou botão direito) e a nota de nitidez
  na prévia.
- Filtros Todas, Nítidas, Borradas, Olhos fechados e Aprovadas; sensibilidade baixa, média e alta, lembrada entre
  sessões; "Converter aprovadas".
- `ui/triagem_na_tela.py` e o símbolo da lupa. YuNet e MediaPipe na janela "Sobre".
- Testes: `tests/unit/test_triagem_tela.py` (26) e um de ponta a ponta em `tests/integration/test_triagem_corpus.py`.
#### Alterado
- `jobs/triagem.py` importa o OpenCV só dentro das funções: o processo da janela não o carrega.
- A lista começa um pouco mais larga (285 px), e o mínimo dela segue o conteúdo.
#### Corrigido
- `tools/avaliar_triagem.py` media a memória entre uma foto e outra e informava menos que o pico real.
#### Decidido
- D-45: o que é "aprovada", os filtros e a análise em canal próprio. O filtro "Selecionadas" do pedido virou
  "Aprovadas".

### Etapa 12 — Motor de triagem (2026-12-12)
#### Adicionado
- `aeroraw/triagem/`:
  - `resultado`: medidas, sensibilidade Baixa, Média e Alta, faixa "incerta", nota de 0 a 100. Não importa o
    OpenCV.
  - `medidas`: Crete no miolo e na faixa dos olhos, laplaciano p90 e recorte alinhado.
  - `modelos`: carga pelos bytes conferidos pelo SHA-256.
  - `analise`: da imagem às medidas.
- `jobs/triagem.py`: `analisar_fotos` no processo de trabalho, com erro por foto, progresso e cancelamento
  imediato.
- `resources/modelos/`: YuNet (MIT) e os `.tflite` oficiais da Face Mesh V2 e da Blendshape V2 do MediaPipe
  (Apache-2.0). Inclui `LEIA-ME.md` com a origem e os SHA-256, e os textos das licenças.
- Erros `ModeloIndisponivel` e `TriagemIndisponivel`.
- `tools/avaliar_triagem.py`: acerto contra rótulos, tempo e memória.
- Testes: `tests/unit/test_triagem.py` e `tests/integration/test_triagem_corpus.py`.
#### Alterado
- `tools/fuzz_cr2.py` passa cada CR2 danificado também pela triagem. A amostra do teste de auditoria confere isso.
- `packaging/aeroraw.spec`, `tools/montar_distribuicao._licencas`, `AVISOS_DE_TERCEIROS.md` e `docs/TECNICO.md`:
  incluem os modelos e as licenças deles.
#### Corrigido durante a etapa
- Um rosto grande e tremido passava como nítido: a medida do rosto inteiro, reduzida a 40 px entre os olhos,
  apagava o tremido. A faixa dos olhos passou a ser uma segunda medida.
#### Decidido
- D-44 aceita: modelos oficiais do Google em vez das conversões ONNX de terceiros (paridade medida contra o
  `mediapipe` 1.4.0). PNG como fonte da triagem fica para depois (decisão do usuário).
- A conversão e `_PARAMETROS_FIXOS` não mudaram.

### Etapa 11 — Viabilidade da triagem (2026-12-12)
#### Adicionado
- `spikes/s38_rostos_olhos.py`: rostos (YuNet), malha de 478 pontos e notas de expressões, com uma imagem de
  conferência por rosto.
- `spikes/s39_nitidez.py`: medidas de nitidez com desfoque artificial.
- `spikes/s40_triagem_prototipo.py`: triagem completa com acerto, tempo e memória.
#### Alterado
- `.gitignore`: `fotos_treinamento/` e `prints/` ficam fora do repositório.
#### Decidido
- D-44 (proposta): YuNet, depois Face Mesh V2 e o modelo de expressões do MediaPipe, todos em `cv2.dnn`, sem
  dependência nova de Python. Nitidez por Crete no rosto e pelo laplaciano p90 sem rosto. "N/A" sem rosto. IA só
  local (a nuvem saiu do plano).
- Nenhuma mudança na conversão nem no programa.

## [1.0.0] — 2026-12-10

### Etapa 10 — Distribuição
#### Adicionado
- Instalador (Inno Setup, sem administrador), versão portátil em ZIP e `SHA256SUMS.txt`, gerados por
  `tools/montar_distribuicao.py`.
- Licença MIT (`LICENSE`), `AVISOS_DE_TERCEIROS.md` e os textos das licenças junto do programa.
- Manual do usuário (`docs/MANUAL.md`) e documentação técnica com instruções de compilação (`docs/TECNICO.md`).
- Identificação do executável (produto, versão, autor).
#### Alterado
- Logo novo, do usuário, na janela, na tela inicial, no "Sobre" e no ícone.
- "Sobre" mostra o autor e a licença. Versão 1.0.0.
- O pacote não leva mais o desenho 3D por software do Qt (20 MB, sem uso).
#### Corrigido
- O `.gitignore` deixava passar fotos do usuário e fontes comerciais do kit de referência.
#### Decidido
- D-43.

### Etapa U5 — Revisão final da interface (2026-12-10)
#### Alterado
- Mensagens no singular e no plural certos; avisa quantas fotos já estavam na lista.
- "Saída" mostra a pasta entre aspas; pasta comprida mostra o fim do caminho.
- Comparação com decimais brasileiros; diferença minúscula aparece como "menos de 0,0001%".
- Executável refeito com a interface nova e instalado no lugar do anterior.
#### Corrigido
- Com letras maiores, o título dos grupos apagava um pedaço da borda e, na janela mínima, os dados do PNG ficavam
  espremidos e desalinhados.
- O botão dizia "Converter 0 selecionadas" quando só havia arquivos inválidos selecionados.
- O ícone de erro da lista não acompanhava o tema Simplificado.
- Testes: a suíte gravava uma conversão no histórico real do usuário.
#### Decidido
- D-42.

### Etapa U4 — Janelas auxiliares (2026-12-10)
#### Adicionado
- Moldura de vidro e novo layout no relatório, na comparação e no histórico (`ui/auxiliares.py`, `ui/dialogos.py`).
- Menu do logo (`ui/aero/menu.py`), também por F10: tema, moldura, histórico, pasta de destino e "Sobre".
- Botão Claro/Escuro na barra e atalho Ctrl+T.
- Janela "Sobre": versão, atalhos, componentes de terceiros e a pasta dos registros.
- Histórico com cores e ícones por resultado, estado vazio e Enter para abrir o relatório.
- `tests/unit/test_auxiliares.py`: 25 testes.
#### Alterado
- As perguntas dizem no botão o que vai acontecer; Enter e Esc escolhem sempre o caminho seguro.
- A pergunta de substituir lista todos os arquivos afetados.
- Tema e Moldura saíram das opções e ficam no menu do logo.
- Na comparação, as setas do teclado escolhem a região ampliada.
#### Corrigido durante a etapa
- Com letras maiores, a perna do "p" e do "g" era cortada nos botões.
#### Decidido
- D-41.

### Etapa U3 — Tela principal (2026-12-10)
#### Adicionado
- Novo layout (`ui/partes.py`, `ui/aero/pecas.py`): barra de ações com orbes, convite quando não há fotos, aviso
  ao arrastar, cartões de modo, ajustes recolhíveis e doca de vidro com mensagem, progresso e conversão.
- Na lista: selo, situação colorida e barra de andamento de cada foto.
- Linha "Saída", com o formato, o espaço de cor e o destino antes de converter.
- Botão "Opções"; em janelas estreitas as opções trocam de lugar com a prévia.
- O botão na barra de tarefas pisca quando o lote termina com o programa sem foco.
- `tests/unit/test_tela.py`: 23 testes.
#### Alterado
- Tamanho mínimo da janela: 680 × 560 (antes 956 × 644).
- Logo e nome aparecem só na barra de título; Tema e Moldura foram para "Aparência", no fim das opções.
- Textos compridos ganham reticências e a dica com o texto inteiro. Os dados da foto se copiam pelo botão direito
  (antes, selecionando com o mouse).
#### Corrigido durante a etapa
- A primeira foto adicionada ficava sem seleção quando a janela estava ativa.
#### Decidido
- D-40.

### Etapa U2 — Moldura de vidro (2026-12-10)
#### Adicionado
- Moldura Aero na janela principal (`ui/aero/moldura.py`, `ui/aero/vidro.py`): vidro com desfoque (padrão),
  vidro sem desfoque ou opaco, escolhidos em "Moldura" e lembrados entre sessões.
- Troca automática para opaco quando o Windows não permite transparência, com o motivo na dica.
- Botões de minimizar, maximizar e fechar no estilo do kit, com o menu de encaixe do Windows 11.
- `tests/unit/test_moldura.py`; 45 testes novos.
#### Alterado
- Tema e Moldura ficam juntos no cabeçalho, com atalhos Alt+T e Alt+M.
- A janela abre no tamanho que couber na tela (antes podia passar da altura em telas de 768 pixels).
- O foco inicial é a lista de fotos.
#### Corrigido durante a etapa
- Vidro sem desfoque aparecia sobre preto; linha interna da moldura sumia em alguns tamanhos a 125%; borda
  não era redesenhada quando a janela mudava 1 pixel; botão direito no título não abria o menu do sistema.
#### Decidido
- D-39.

### Etapa U1 — Fundação visual da nova interface (2026-12-10)
#### Adicionado
- `ui/aero/`: `tokens` (cores e medidas dos três temas), `orbes` (os quatro materiais do kit),
  `simbolos`, `marca` (logo novo), `movimento`, `botoes` (`BotaoOrbe`) e `folha` (folha de estilo).
- `tools/galeria_ui.py`: mostra todos os componentes nos três temas; `--captura PASTA` grava imagens.
- `tests/unit/test_aero.py`; 32 testes novos no total.
#### Alterado
- Visual de toda a interface atual: botões, campos, listas, tabelas, barras, menus, ícones e logo. O
  layout ainda é o anterior (muda na U3).
- `packaging/aeroraw.ico` refeito com o logo novo. O executável instalado só será refeito na U5.
- O tema "Simplificado (computadores modestos)" aparece como "Simplificado"; a explicação está na dica.
#### Corrigido
- A fonte do programa não chegava à maior parte da janela (era aplicada depois de criá-la), e listas e
  tabelas usavam a fonte personalizada do Windows.
- Borda direita das opções e subtítulo cortados na largura mínima da janela.
#### Decidido
- D-38 (Aero UI Kit como referência visual; nada do kit é redistribuído).

### Executável preliminar (2026-12-08, a pedido do usuário, antes da Etapa 10)
- `packaging/aeroraw.spec` (PyInstaller 6.22.3, pasta única, sem console, sem a DLL do FFmpeg do
  OpenCV e sem Pillow), `packaging/iniciar.py` e `packaging/gerar_icone.py` (ícone `.ico` gerado do
  desenho do próprio programa).
- Instalado para uso local em `%LOCALAPPDATA%\Programs\AeroRAW Converter` (256,6 MB), com atalho na
  Área de Trabalho. Não é a distribuição da Etapa 10 (sem licença, avisos de terceiros nem instalador).
- Conferido: conversão completa pelo executável (clique em "Converter todas" por UI Automation) do
  350D → pixels com SHA-256 idêntico à referência de regressão, CR2 intacto, relatório aprovado,
  nenhum erro no log, nenhum processo restante ao fechar; repetido com a cópia instalada.

### Etapa 9 — Testes e auditoria (2026-12-08)
#### Adicionado
- `tools/fuzz_cr2.py`: CR2 danificados de forma reproduzível passam pela lista e pela conversão
  completa; aponta violações (exceção não tipada, parcial restante, CR2 alterado, ExifTool órfão) e
  casos para análise (queda, travamento, falha inesperada, PNG recusado).
- `tests/auditoria_cor.py` (leitor de ICC, CIELAB e ΔE2000 independentes do projeto) e
  `tests/integration/test_auditoria_corpus.py`: amostra do fuzzing, cor de ponta a ponta nos três
  espaços, GPS, preto em ISO alto, ganchos de auditoria (rede/programas/registro) no processo de
  trabalho e na janela, duas instâncias no mesmo destino, caminhos difíceis, datas danificadas,
  relatório adulterado no histórico.
- `ProcessoTrabalho.pids`, `gravacao.nome_parcial`, `gravacao.conferir_comprimento`,
  `errors.caminhos_longos_ativos` / `caminho_longo_demais`.
- 33 testes novos (545 no total).
#### Corrigido
- Data de captura inválida ou desconhecida no CR2 (relógio da câmera nunca ajustado) fazia a
  conversão ser recusada na verificação.
- A limpeza depois de uma queda podia apagar o `.partial` de outra instância do programa gravando o
  mesmo nome; o parcial agora leva o PID de quem grava.
- Variáveis `PERL5OPT`/`PERL5LIB` do ambiente quebravam o ExifTool ou o faziam executar código de
  outra pasta; o ExifTool roda sem elas e com pasta de trabalho própria.
- Caminho acima de 259 caracteres: "Arquivo não encontrado" virou uma mensagem que diz o que fazer;
  destino longo demais é recusado antes da revelação.
- O relatório não lê mais o nome do computador (versão do Windows por `sys.getwindowsversion()`).
- Relatório JSON alterado não derruba mais a janela de histórico; arquivos acima de 4 MB não são
  lidos na linha da interface; textos do relatório sempre como texto puro.
#### Alterado
- `limpar_parciais(final, pids, insistir_s)` exige os PIDs; `fuzz_cr2` conta órfãos só da própria
  execução e manda `falha_verificacao` para análise.
#### Decidido
- D-37 (auditoria de segurança e robustez); adendos em D-14, D-23 e D-28.

### Etapa 8 — Otimização (2026-12-08)
#### Adicionado
- `core/paralelo.py`: mapa ordenado em linhas de execução com janela limitada e tarefa em segundo
  plano (D-36).
- Compressão PNG em paralelo (técnica do pigz: segmentos deflate independentes, Adler-32 combinado);
  o arquivo não depende do número de núcleos.
- Curva do perfil + estatísticas numa só passada paralela (`pipeline.codificar_e_medir`).
- `pipeline.planejar`: recorte e dimensões finais antes da revelação; o bloco EXIF é gerado ao mesmo
  tempo que a revelação; a leitura de volta dos metadados e o SHA-256 dos pixels, ao mesmo tempo
  que a verificação pela libpng.
- Opção **"Remover dados pessoais"** no Modo Personalizado (D-09), com conferência antes de publicar
  (item "Dados pessoais removidos").
- Lista lida em grupos (`previa.itens_da_lista`, `metadata.ler_metadados_varios`): uma partida do
  ExifTool por grupo, sem SHA-256 do arquivo inteiro.
- Cancelamento imediato durante a revelação (`progresso.encerravel`, vigia no processo de trabalho).
- Processo de trabalho com prioridade abaixo do normal e num Job Object que encerra o ExifTool junto.
- `tests/corpus_usuario/` (5 CR2 locais do usuário, 4 em retrato) e `docs/PERFORMANCE_REPORT.md`.
- 81 testes novos (512 no total).
#### Alterado
- Conversão completa 2,4–2,7× mais rápida com pixels idênticos (22 MP 15,1 → 5,5 s; 50 MP
  28,5 → 11,9 s).
- `OPENBLAS_NUM_THREADS=1` em todos os processos (~363 MB de memória privada a menos em cada um).
- Verificação pela libpng lê o PNG mapeado na memória (sem cópia): 5DS R 1179 → 953 MB privados.
- Fila: núcleos divididos entre conversões simultâneas; estimativa de memória pelo tipo do RAW.
- ExifTool escreve o bloco EXIF na saída padrão (sem arquivo temporário).
- `raw_decoder._dimensoes` virou `dimensoes_do_raw` (público).
#### Corrigido
- Falta de memória dentro da LibRaw aparecia como "falha de decodificação"; agora é
  `MemoriaInsuficiente` (e a fila repete a foto sozinha).
- `ctypes` sem tipos declarados estourava com o pseudo-identificador do processo (Job Object).
#### Decidido
- D-36 (paralelismo e memória); D-05 confirmado; D-09 opção implementada; D-13 fechado; D-26, D-33
  e D-34 atualizados.

### Etapa 7 — Conversão em lote (2026-12-08)
#### Adicionado
- `jobs/fila.py`: lote com paralelismo 1–4 limitado pela memória, cancelamento, importação de pastas.
- `jobs/historico.py` (SQLite) e janela de histórico.
- `core/progresso.py`; o processo de trabalho envia progresso e recebe o pedido de cancelamento.
- Interface: "Converter todas", seleção múltipla, "Pasta…", barras individual e geral, "Cancelar",
  "Abrir pasta de destino", "Histórico", "Fotos ao mesmo tempo" (`ui/sistema.py`).
- 56 testes novos (431 no total).
#### Alterado
- A conversão de uma foto também passa pela fila. "Converter selecionado" virou "Converter
  selecionada(s)"; "Converter todas" é o botão principal.
- Com "substituir", só são substituídos os arquivos que existiam na confirmação.
- `gravacao.limpar_parciais` pode insistir enquanto o arquivo está preso.
#### Corrigido
- `KeyError` ao remover várias fotos; seleção quadrática com listas grandes.
- Progresso que recuava por arredondamento; ordem do histórico com conversões simultâneas.
- Testes: exceções em eventos do Qt passaram a reprovar; teste de memória que dependia do processo.
#### Decidido
- D-33 (progresso e cancelamento), D-34 (fila), D-35 (histórico).

### Etapa 6 — Interface gráfica (2026-12-07)
#### Adicionado
- `ui/`: janela principal, temas (Aero claro, Aero escuro, Simplificado), ícones originais, painel de
  opções (3 modos), diálogos de relatório e comparação, executor em segundo plano.
- `python -m aeroraw` e `tools/abrir.py`.
- `jobs/previa.py` (prévia da câmera, dados da lista, comparação revelação × PNG).
- `jobs/tasks.converter_com_relatorio` e `relatar_falha`; `core/relatorio.resumo_verificacao`.
- `config/settings`: tema, modo, opções, destino (validação campo a campo; "substituir" não é lembrado).
- Spikes `s36` (ICC no Qt) e `s37` (prévia embutida); 70 testes novos (375 no total).
#### Corrigido
- `jobs/worker`: filho morto durante a partida deixava o pedido preso até o tempo limite (D-32).
#### Decidido
- D-30 (interface), D-31 (imagens para a tela), D-32 (espera do processo); D-13 com as medições.

### Etapa 5 — Validação de qualidade (2026-12-07)
#### Adicionado
- `core/validator.py`: `ItemVerificacao` (cada conferência com a evidência medida),
  `conferir_metadados` (leitura de volta pelo ExifTool antes da publicação), `versao_libpng`.
- `core/relatorio.py`: relatório técnico por conversão (JSON com `versao_formato` + texto pt-BR),
  relatório de falha/pulado/cancelado, gravação atômica no histórico local, versões do ambiente.
- `core/metricas.py`: PSNR e SSIM em faixas (memória limitada), conferidos contra o scikit-image.
- `core/metadata`: ISO, exposição, abertura e distância focal; `ler_metadados_png`; `versao_exiftool`.
  `core/color.descricao_perfil`.
- `jobs/tasks.converter_arquivo`: metadados do CR2 lidos uma vez; itens de profundidade efetiva e
  de CR2 inalterado; `ResultadoConversao` com opções, metadados, itens, data/hora e ambiente.
- `tools/comparar.py`, `tools/gerar_referencias.py`; `tools/converter.py --relatorio` (e grava o JSON).
- `tests/regressao`: SHA-256 dos pixels dos 11 CR2 do acervo; 64 testes novos (305 no total).
#### Decidido
- D-28 (relatório e leitura de volta dos metadados); D-29 (métricas: SSIM sem a borda, como no
  scikit-image; regressão exige SHA-256 idêntico). D-10 ampliada.

### Etapa 4 — Exportação PNG 16 bits (2026-12-07)
#### Adicionado
- `core/png_writer.py`: codificador PNG RGB 16 bits definitivo (faixas, IDAT de 1 MiB, filtros,
  níveis 0–9, cancelamento, progresso) e leitor de chunks com CRC.
- `core/gravacao.py`: gravação atômica com `.partial`, `fsync`, verificação e política de nomes
  duplicados (renomear, pular, substituir); verificação de espaço em disco.
- `core/validator.py`: verificação do PNG antes da publicação (estrutura, IHDR, ICC, EXIF e pixels
  decodificados pela libpng).
- `core/metadata.gerar_bloco_exif`; `config/modes.OpcoesGravacao`; `jobs/tasks.converter_arquivo`;
  `tools/converter.py`; erros `FalhaGravacao`, `EspacoInsuficiente`, `DestinoExistente`,
  `FalhaVerificacao`, `ConversaoCancelada`.
- Spikes `s34` e `s35` (ICC v4 no WIC/ICM do Windows e no Firefox); 67 testes novos (241 no total).
#### Decidido
- D-07 resolvida (ICC v4 mantido); D-27 (nomes duplicados: renomear por padrão).

### Etapa 3 — Pipeline de processamento (2026-12-07)
#### Adicionado
- `core/white_level.py`: nível de branco por evidência de corte no histograma (D-16).
- `core/color.py`: espaços de cor, perfis ICC incorporados e LUT derivada da curva do perfil.
- `core/demosaic.py`: catálogo de algoritmos disponíveis e estimativa de memória por tipo de arquivo.
- `core/geometry.py`: recorte oficial pelas bordas do sensor da Canon e orientação por visão.
- `core/pipeline.py`: revelação CR2 → RGB uint16 com `InfoRevelacao` para o relatório.
- `config/modes.py`: Fidelidade Máxima, Compatibilidade e opções de revelação do Personalizado.
- `core/hashing.sha256_pixels`; `jobs/tasks.revelar_resumo`; `tools/revelar.py`.
- Acervo: +4 CR2 CC0 (2000D, 7D ISO 1250, 60D, 6D Mark II); 102 testes novos (174 no total).
#### Alterado
- `adjust_maximum_thr=0` e `user_sat` explícito (D-03); revelação sem rotação (`user_flip=0`).
- `core/raw_decoder.Dimensoes` com as margens da área visível; `core/metadata` lê as bordas do
  sensor e as dimensões EXIF.
#### Decidido
- D-16 e D-19 resolvidas; D-04 e D-08 aceitas; novas D-22 a D-26.

### Etapa 2 — Motor de leitura RAW (2026-12-07)
#### Adicionado
- `core/`: `errors.py`, `hashing.py`, `cr2_structure.py`, `raw_decoder.py`, `metadata.py` (leitura).
- `jobs/`: `worker.py` (processo isolado) e `tasks.py` (inspeção).
- `config/`: `paths.py`, `settings.py`; `logging_setup.py`.
- `tools/inspecionar.py`; suíte pytest com 72 testes; spikes `s11`–`s15` e `s17`.
#### Decidido
- D-19 (área exportada, aberta), D-20 (detecção de corrupção), D-21 (leitura rápida × completa).

### Etapa 1 — Pesquisa e arquitetura (2026-12-07)
#### Adicionado
- Documentos de continuidade: CLAUDE.md, README.md, ROADMAP.md, PROGRESS.md, DECISIONS.md,
  QUALITY_REPORT.md, CHANGELOG.md.
- `pyproject.toml`, `requirements.txt`, `requirements-dev.txt` com versões validadas.
- Perfis ICC v4 CC0 (sRGB, AdobeCompat, ProPhoto) em `src/aeroraw/resources/icc/`.
- ExifTool 13.66 (Windows 64 bits, checksum conferido) em `vendor/exiftool/`.
- Acervo de 7 CR2 CC0 (`tests/corpus/MANIFEST.md`) e `tools/baixar_corpus.py`.
- `tools/benchmark.py` e protótipos de pesquisa em `spikes/`.
#### Decidido
- Motor rawpy/LibRaw; codificador PNG próprio; validação via libpng (OpenCV); PySide6; ICC v4 com
  curva derivada do perfil; ExifTool para EXIF em `eXIf`. Detalhes em DECISIONS.md.
