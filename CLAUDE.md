# CLAUDE.md — Instruções para sessões de desenvolvimento do AeroRAW Converter

## Leia primeiro
1. `PROGRESS.md` — etapa atual, pendências e próxima ação.
2. `DECISIONS.md` — decisões técnicas com evidências (não reabra sem motivo novo).
3. `ROADMAP.md` — etapas e modelo/esforço recomendados.

## Protocolo obrigatório (definido pelo usuário)
- Idioma: **português brasileiro** nas respostas, documentos e comentários de código.
- O projeto avança em 10 etapas, mais U1 a U5 (interface) antes da 10. **Nunca iniciar uma etapa sem autorização explícita.**
- Antes de cada etapa, informar: número e nome, objetivo, modelo Claude e esforço recomendados,
  justificativa, arquivos a criar/modificar, critérios de conclusão e riscos técnicos.
- Ao final de cada etapa: o que foi implementado, resultados reais dos testes, limitações,
  atualização de PROGRESS.md, CHANGELOG.md, QUALITY_REPORT.md (e DECISIONS/ROADMAP/README quando
  couber), e o modelo/esforço para a próxima etapa. Depois, **parar e aguardar**.
- **Nunca inventar resultados de validação.** Registrar apenas o que foi executado.
- Modelos válidos: Claude Opus 5.5 (decisões complexas, cor, imagem, auditorias) e
  Claude Sonnet 5.5 (tarefas rotineiras). Esforço: baixo, médio, alto, extra alto.

## Regras técnicas invioláveis
- `output_bps=16` sempre (o padrão do rawpy é 8!). `no_auto_bright=True`. Sem nitidez, redução de
  ruído (`fbdd`, `median_filter_passes`, `noise_thr`), `dcb_enhance`, saturação ou redimensionamento.
  Parâmetros fixos em `core/pipeline._PARAMETROS_FIXOS` (há teste que os confere).
- Nível de branco: `core/white_level.py` (D-16). `adjust_maximum_thr=0` (o padrão 0,75 é exposição
  automática). **`user_sat` da LibRaw é SEM o preto**: usar `NivelBranco.para_libraw(min(pretos))`.
- Recorte = bordas do sensor da Canon (D-19), nunca `sizes.crop_*` direto (erra 1 px em vários modelos).
- Revelar com `user_flip=0` e girar depois com `core/geometry.orientar` (visão, D-25).
- **Nunca usar Pillow no pipeline** (reduz RGB16 para 8 bits silenciosamente). Pillow só em testes.
- Nunca usar a miniatura JPEG embutida como fonte da conversão (só para a pré-visualização da fila).
- A curva de transferência dos pixels é **derivada do perfil ICC incorporado** (`resources/icc`).
- PNG gravado em `.partial`, validado, depois renomeado **sem sobrescrever**: sempre por
  `core/gravacao.gravar_atomicamente` + `core/validator.verificar_png` (via `jobs/tasks.converter_arquivo`).
- CR2 aberto somente para leitura; SHA-256 antes e depois de cada conversão.
- Decodificação de validação pela libpng (OpenCV `imdecode` + `np.fromfile`, por causa de caminhos
  com acentos), nunca pelo nosso próprio decodificador.
- EXIF via ExifTool (`vendor/exiftool/exiftool.exe`), injetado em `eXIf` antes do IDAT;
  `Orientation=1`; dimensões EXIF atualizadas.
- Conversão em processo de trabalho isolado; a interface nunca chama a LibRaw diretamente.
- Abrir CR2 somente via `core/raw_decoder.abrir_raw` (verifica a estrutura e traduz os erros).
  Quase todo atributo do rawpy descompacta o sensor implicitamente (D-21): chamar `unpack()` antes.
- Erros: usar as classes de `core/errors.py`; mensagem em pt-BR para o usuário, detalhe para o log.
  Em testes, `pytest.raises(..., match=)` compara com a MENSAGEM; para o detalhe, use `erro.value.detalhe`.
- Toda conferência nova da conversão vira um `ItemVerificacao` com evidência medida (D-28).
- PSNR/SSIM só entre duas conversões; regressão exige SHA-256 idêntico (D-29). Nunca editar
  `tests/regressao/referencias.json` à mão.
- ExifTool somente via `core/metadata.executar_exiftool` (argumentos em UTF-8 pela entrada padrão;
  ela tira do ambiente as variáveis `PERL*`, que quebravam ou injetavam código no Perl, D-37).
- Parcial: nome só por `gravacao.nome_parcial` (leva o PID de quem grava); limpeza só por
  `limpar_parciais(final, pids)` com os PIDs que gravaram AQUELA foto — nunca apagar parcial alheio
  (outra instância do programa pode estar gravando o mesmo nome).
- Caminho longo (> 259 sem suporte do Windows): mensagem por `errors.caminho_longo_demais`; destino
  conferido por `gravacao.conferir_comprimento` antes do trabalho pesado.
- Nada de `platform.platform()`/`platform.uname()`/`socket`: leem o nome do computador (achado pelo
  gancho de auditoria). Versão do Windows por `sys.getwindowsversion()` (D-37).
- Arquivos que o usuário pode alterar (relatórios JSON do histórico, configurações) são dados de
  fora: qualquer falha ao ler vira aviso, nada grande é lido na linha da interface e o texto vindo
  deles é mostrado como texto puro (nunca HTML).
- Conferência de metadados: compara só valores válidos na origem (data inválida no CR2 não recusa a
  foto; fica na evidência). Um `falha_verificacao` no fuzzing é investigado, não aceito.
- Mudou leitura, conversão ou verificação? Rode `tools/fuzz_cr2.py` (campanha completa, ~11 min).
- Sem telemetria, sem rede em tempo de execução, sem inicialização automática com o Windows. Única exceção: a
  avaliação por IA, opcional e desligada, só para este computador (D-46).
- IA local (D-46): só `ia/cliente.py` usa a rede; endereço só por `ia/endereco.interpretar`; nenhum envio sem
  `exigir_local` imediatamente antes (o Ollama repassa modelos `:cloud` à internet). Vai só a prévia reduzida, sem
  EXIF nem nome do arquivo. Resposta do modelo e JSON salvo são dados de fora: ler por `ia/resultado` e mostrar como
  texto puro. A nota geral é calculada pelo programa. `ia.cliente` e o OpenCV só se importam dentro das funções de
  `jobs/avaliacao.py`. O texto de sistema é cópia do `PROMPT_NOVAS_FUNCIONALIDADES.md`: não reescrever.
- IA na tela (D-47): decisões e textos em `ui/ia_na_tela.py`, janela em `ui/dialogo_ia.py`. Nada de rede sem a caixa
  marcada. Canal próprio; cancelar descarta o canal. O programa não traz nem baixa a IA.
- Só o processo da janela escreve no registro: `log` dentro do processo de trabalho se perde. O que precisa ir ao
  registro ou ao usuário volta no resultado (ex.: `jobs/avaliacao.FotoAvaliada.nao_guardada`, D-48).
- Distribuição (D-43): licença MIT; versão em `aeroraw/__init__.py` e `pyproject.toml`. Dependência nova entra em
  `AVISOS_DE_TERCEIROS.md` e em `montar_distribuicao._licencas`. Nunca mudar o `AppId` do instalador. O logo vem
  da arte do usuário, por `tools/preparar_logo.py`.
- Interface (D-30): nada de trabalho pesado na linha da interface; usar `ui/executor.Canal`. Funções
  enviadas ao processo de trabalho são de módulo e não importam Qt. Diálogos com `WA_DeleteOnClose`.
  Testes do Qt usam `app`/`esperar` do conftest (offscreen); conferir o visual com capturas
  (`widget.grab()` com `WA_DontShowOnScreen` na plataforma nativa).
- Aparência (D-38): cores do interior só em `ui/aero/tokens.py` (as fixas, em `orbes.py` e
  `moldura.py`); orbes só por `ui/aero/orbes.py` e o material de cada
  ação em `icones.MATERIAL`; destaque com peso 600, **nunca 700** (vira Segoe UI Black); `aplicar_tema`
  ANTES de criar componentes; fundo de foto sempre cinza neutro; nenhuma animação em repouso.
  `aero-ui-kit/` é só referência: nunca copiar fontes ou imagens dele para o programa.
- Moldura (D-39): herdar `Moldura` antes da classe do Qt e chamar `iniciar_moldura` no construtor. Nunca usar
  `FramelessWindowHint`. Desligar o desfoque só por `vidro.desfocar_fundo` (ele refaz a transparência; sem
  isso o fundo fica preto). Nada de registro do Windows. `config.vidro` é a escolha; `vidro_atual`, o que vale.
  Teste com mouse real: só em outra linha de execução (o laço de mover bloqueia o processo), com o usuário
  ausente e soltando os botões no fim.
- Tela principal (D-40): aparência em `ui/partes.py`, decisões em `janela.py`. Mensagem da doca só por
  `_avisar(texto, tipo)`. Texto que pode crescer usa `RotuloElidido`; caixa de escolha usa `ListaSuspensa`. Cor
  em pintura por código: `tokens.atuais()`. Conferir também com a janela ATIVA na tela: o foco muda o resultado.
- Janelas auxiliares (D-41): diálogo novo herda `JanelaAuxiliar` e abre por `_abrir_dialogo`. Pergunta só por
  `self.perguntar(titulo, texto, acao, itens)`, aviso só por `avisar`; nunca `QMessageBox`. O botão diz a ação e o
  foco fica no caminho seguro. Tema e Moldura só no menu do logo (`ui/aero/menu.py`).
- Textos (D-42): quantidade por `janela._n(n, um, varios)`, nunca "(s)"; decimais com vírgula. Captura em outra
  escala: `QT_FONT_DPI=96` junto de `QT_SCALE_FACTOR`, senão a letra sai maior que a real.
- Espera do processo filho sempre com o *sentinel* junto do canal (D-32).
- Progresso e cancelamento só por `core/progresso` (D-33). Passo demorado novo na conversão precisa de
  `verificar_cancelamento` antes; nenhum ponto de cancelamento depois da publicação do PNG.
  `progresso.encerravel()` só em trecho que NÃO gravou nada no destino (o processo pode morrer ali).
- Paralelismo (D-36): só por `core/paralelo` (`em_ordem`, `EmSegundoPlano`), dentro do processo de
  trabalho. O RESULTADO nunca pode depender do número de núcleos (teste obrigatório). O arquivo PNG
  depende do tamanho dos segmentos (`png_writer._BYTES_POR_SEGMENTO`): mudá-lo muda os bytes.
- `OPENBLAS_NUM_THREADS=1` é definido em `aeroraw/__init__.py`, antes de qualquer `import numpy`.
- Remover dados pessoais (D-09): campos em `metadata._EXCLUIR_DADOS_PESSOAIS` e
  `TAGS_PESSOAIS_PNG`; os testes nunca escrevem valores pessoais, só nomes de tags.
- `tests/corpus_usuario/`: fotos do usuário, locais, NÃO CC0 — nunca distribuir, nunca citar
  autor/números de série em documentos; fora de `referencias.json`.
- `fotos_treinamento/` (calibração da triagem) segue a mesma regra das fotos do usuário; rótulos e capturas com
  rostos ficam na pasta temporária, nunca no projeto.
- Triagem (D-44): analisa só a prévia JPEG da câmera (`jobs/triagem.imagem_da_camera`), nunca muda a conversão.
  Modelos em `resources/modelos` (YuNet ONNX + `.tflite` OFICIAIS do MediaPipe), carregados só por
  `triagem/modelos.carregar`: por BYTES conferidos pelo SHA-256 (o OpenCV não abre caminho com acento). Trocar um
  modelo = novo SHA-256 em `modelos.ARQUIVOS`, `LEIA-ME.md`, D-44 e paridade medida. O TFLite no `cv2.dnn` recebe NCHW.
  Medir (`analise`) é separado de classificar (`resultado`, sem OpenCV/NumPy: a interface importa). Mudou uma
  medida? Suba `resultado.METODO` e rode `tools/avaliar_triagem.py`. Limites só em `resultado.LIMITES`, com faixa
  "incerta". Sem rosto relevante, olhos = "N/A". Recorte da malha da imagem de 1280 px, lado 1,4 × caixa do YuNet.
- Triagem na tela (D-45): decisões em `ui/triagem_na_tela.py`. "Aprovada" (caixa) não é "selecionada" (linha).
  Toda mudança de análise, marca ou sensibilidade passa por `janela._situar` e depois `_mostrar_triagem`. Ação
  sobre a seleção usa `_linhas_marcadas` (nunca o que o filtro esconde). A interface não pode carregar o OpenCV:
  em `jobs/triagem.py`, `triagem.analise` e `triagem.modelos` só são importados dentro das funções.
- Conversão sempre pela `jobs/fila.Lote` (D-34), inclusive de uma foto. "Substituir" só alcança os
  caminhos de `substituiveis`. Nunca rodar juntas duas fotos com o mesmo destino.
- Eventos da fila chegam de outras linhas: na janela, passam pelo sinal `_evento_lote`.
- A lista pode ter 5000 fotos: nada de `QListWidget.row(item)` em laço nem redesenho por evento em massa.
- Exceções em eventos do Qt reprovam o teste (`conftest.sem_excecoes_nos_eventos`).

## Comandos
```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python tools\baixar_corpus.py          # acervo CC0 (internet só no desenvolvimento)
.\.venv\Scripts\python -m pytest                       # suíte completa (~18 min)
.\.venv\Scripts\python tools\abrir.py [fotos.CR2]        # interface gráfica
.\.venv\Scripts\python -X utf8 tools\galeria_ui.py [--captura PASTA --escala 1.5]   # componentes visuais
.\.venv\Scripts\python -X utf8 tools\inspecionar.py ARQUIVO.CR2
.\.venv\Scripts\python -X utf8 tools\revelar.py ARQUIVO.CR2   # revela (sem gravar) e mostra o resumo
.\.venv\Scripts\python -X utf8 tools\converter.py --destino PASTA [--relatorio] ARQUIVO.CR2   # conversão completa
.\.venv\Scripts\python -X utf8 tools\comparar.py A.png B.png        # igualdade bit a bit, PSNR, SSIM
.\.venv\Scripts\python -X utf8 tools\gerar_referencias.py           # referências de regressão (não substitui)
.\.venv\Scripts\python tools\benchmark.py --arquivos "EOS_350D*"
.\.venv\Scripts\python -X utf8 tools\fuzz_cr2.py --saida %TEMP%\fuzz --quantidade 120 --semente 9   # CR2 danificados
.\.venv\Scripts\python -X utf8 tools\avaliar_triagem.py --rotulos ROTULOS.json fotos_treinamento tests\corpus   # triagem
.\.venv\Scripts\python -X utf8 tools\avaliar_ia.py --listar      # IA local: modelos; --modelo NOME foto.CR2 avalia
.\.venv\Scripts\python -X utf8 tools\montar_distribuicao.py      # instalador, ZIP e SHA-256 em dist\
.\.venv\Scripts\python -X utf8 tools\preparar_logo.py            # depois de trocar AeroRAW_logo.png (e gerar_icone.py)
```
Ao rodar scripts que imprimem acentos, use `python -X utf8`.
Lições de ferramenta: (1) não gere código Python com escapes (`\x00`, `\n`) através de heredoc do
shell — já virou byte nulo e quebra de linha reais no arquivo; use as ferramentas de edição.
(2) Testes via PowerShell/WPF: use `$ErrorActionPreference = "Stop"`; uma falha passou em silêncio
e quase gerou uma conclusão falsa sobre ICC v4 (spike s35).
Saídas temporárias grandes (PNG de 100–300 MB) devem ir para a pasta temporária, não para o projeto.

## Estrutura
```
src/aeroraw/      core/ (errors, cr2_structure, raw_decoder, metadata, hashing, white_level, color,
                  demosaic, geometry, pipeline, png_writer, gravacao, validator, metricas, relatorio,
                  progresso, paralelo)
                  jobs/ (worker, tasks, previa, fila, historico, triagem, avaliacao) · config/ (paths, settings, modes)
                  triagem/ (resultado, medidas, modelos, analise) — D-44
                  ia/ (endereco, prompt, resultado, armazenamento, cliente) — D-46
                  ui/ (app, janela, partes, auxiliares, dialogos, painel_opcoes, temas, icones, imagens, executor, sistema, triagem_na_tela,
                  ia_na_tela, dialogo_ia)
                  ui/aero/ (tokens, orbes, simbolos, marca, movimento, botoes, folha, moldura, vidro,
                  pecas, menu)
                  resources/icc/ · resources/logo/ · resources/modelos/ · logging_setup.py · __main__.py
tests/            unit/ · integration/ · corpus/ (CR2 reais, não versionados; MANIFEST.md)
                  corpus_usuario/ (5 CR2 do usuário, só locais; testes pulam se ausente)
                  auditoria_cor.py (leitor de ICC, CIELAB e ΔE2000 independentes do projeto)
tests/regressao/  referencias.json (SHA-256 dos pixels dos 11 CR2; só via tools/gerar_referencias.py)
tools/            baixar_corpus.py · inspecionar.py · revelar.py · converter.py · comparar.py ·
                  gerar_referencias.py · benchmark.py (protótipo) · fuzz_cr2.py (CR2 danificados) ·
                  avaliar_triagem.py (acerto da triagem contra rótulos guardados fora do projeto)
vendor/exiftool/  ExifTool 13.66 (Perl Artistic/GPL)
spikes/           protótipos e medições (referência; não importar no código final)
packaging/        aeroraw.spec · instalador.iss · gerar_icone.py · aeroraw.ico · licencas/ (textos GNU)
docs/             MANUAL.md (usuário final) · TECNICO.md (compilação) · PERFORMANCE_REPORT.md
dist/             saída de montar_distribuicao.py (não versionada)
```
