# PROGRESS.md — Estado atual do projeto

_Última atualização: 2026-12-13_

## Etapa atual
**Etapa 17 (Recalibração da triagem, extra) CONCLUÍDA** (2026-12-13): só os limites de nitidez sem rosto
mudaram, no código. O instalador 1.1.0 não foi refeito; levar o ajuste a quem usa pede uma 1.1.1.

**Etapa 16 (Auditoria e versão 1.1.0) CONCLUÍDA. Todas as etapas planejadas estão concluídas.** A versão 1.1.0
(triagem e IA local) está montada em `dist/` e instalada neste computador. Falta só o que é do usuário: commit e
publicação.

## Etapas concluídas
- [x] Etapa 1 — Pesquisa e arquitetura (Opus 5.5, esforço alto)
- [x] Etapa 2 — Motor de leitura RAW (Sonnet 5.5, esforço alto)
- [x] Etapa 3 — Pipeline de processamento (Opus 5.5, esforço extra alto)
- [x] Etapa 4 — Exportação PNG 16 bits (Opus 5.5, esforço alto)
- [x] Etapa 5 — Validação de qualidade (Opus 5.5, esforço alto)
- [x] Etapa 6 — Interface gráfica (Sonnet 5.5, esforço alto)
- [x] Etapa 7 — Conversão em lote (Sonnet 5.5, esforço alto)
- [x] Etapa 8 — Otimização (Opus 5.5, esforço extra alto)
- [x] Etapa 9 — Testes e auditoria (Opus 5.5, esforço extra alto)
- [x] Etapa U1 — Fundação visual (Opus 5.5)
- [x] Etapa U2 — Moldura de vidro (Opus 5.5)
- [x] Etapa U3 — Tela principal (Opus 5.5)
- [x] Etapa U4 — Janelas auxiliares (Opus 5.5)
- [x] Etapa U5 — Revisão final da interface (Opus 5.5)
- [x] Etapa 10 — Distribuição (Sonnet 5.5, esforço alto)
- [x] Etapa 11 — Viabilidade da triagem (Opus 5.5, esforço alto)
- [x] Etapa 12 — Motor de triagem (Opus 5.5, esforço alto)
- [x] Etapa 13 — Interface da triagem (Sonnet 5.5, alto)
- [x] Etapa 14 — Motor da IA local (Sonnet 5.5, alto)
- [x] Etapa 15 — Interface da IA local (Sonnet 5.5, médio)
- [x] Etapa 16 — Auditoria e versão 1.1.0 (Opus 5.5, alto)
- [x] Etapa 17 — Recalibração da triagem (Sonnet 5.5, médio)

## Decisões do usuário para as novas funcionalidades
1. Sem nuvem: a avaliação por IA fica **só local** (localhost). Nada pago.
2. Fotos para calibrar a triagem em `fotos_treinamento/` (locais, no `.gitignore`, nunca publicar nem citar autor
   ou número de série). O usuário vai mandar mais depois: noite tremida sem rosto, olhos fechados nítidos de
   frente e outra câmera. Recalibrar com `tools/avaliar_triagem.py`.
3. `prints/` (capturas e texto do portfólio) fica só neste computador (`.gitignore`).
4. PNG já convertido como fonte da triagem: fica para depois, com calibração própria (Etapa 12).
5. IA (2026-12-12): o AeroRAW **não** traz nem baixa o Ollama ou o modelo. O usuário instala por conta própria; a
   tela da Etapa 15 detecta se há servidor e, se não houver, explica o que instalar, o tamanho e o tempo esperado.

## Decisões do usuário sobre a interface
1. Vidro: os três modos (desfoque = padrão, translúcido, opaco), com troca automática.
2. Fonte: Segoe UI em tudo.
3. Doca de vidro embaixo (converter, progresso, resultado): aprovada.
4. Logo: o redesenhado foi substituído na Etapa 10 pela arte do usuário.

## Decisões do usuário para a Etapa 10 (2026-12-10)
1. Licença **MIT**, © 2026 **Pedro Paulo de Lima**.
2. Microsoft Store: "em breve, ainda não". A Etapa 10 não publica lá.
3. Logo novo: `AeroRAW_logo.png` na raiz.
4. O **usuário faz os commits** no GitHub.
5. Desinstalar a versão antiga do computador e instalar a nova (feito).

## Decisões do usuário registradas (Etapa 8)
1. Opção "Remover dados pessoais" no Modo Personalizado: **sim** (implementada, D-09).
2. Cinco CR2 do usuário em `tests/corpus_usuario/` para os testes (locais, não distribuir).
3. Licença do projeto: escolher **depois das Etapas 8 e 9** — ou seja, **agora**, antes da Etapa 10.

## Programa instalado neste computador
**AeroRAW Converter 1.1.0** (13/12/2026), instalado por cima da versão de teste, com atalho na área de trabalho. As
configurações e o histórico do usuário ficaram idênticos.
- `dist/`: `AeroRAW-Converter-1.1.0-instalador.exe`, `-portatil.zip`, `SHA256SUMS.txt` e a pasta do programa.
- `dist/1.0.0/`: os três arquivos da 1.0.0 publicada, movidos para lá (SHA-256 conferidos). `dist/teste/` foi apagada.
- O Ollama e o `qwen3.5:4b` continuam instalados; o servidor que a Etapa 16 iniciou foi encerrado.

## Tarefas pendentes (todas do usuário ou opcionais)
- Commit no GitHub e uma "Release" **v1.1.0** com `AeroRAW-Converter-1.1.0-instalador.exe`,
  `AeroRAW-Converter-1.1.0-portatil.zip` e `SHA256SUMS.txt` (em `dist/`, que não entra no commit). O texto da
  Release pode partir da seção [1.1.0] do CHANGELOG.
- Opcional: ajustar a estimativa "2 a 3 min" da IA (a primeira foto, com o modelo fora da memória, levou ~4 min).
- Microsoft Store (acaba com o aviso do SmartScreen): quando o usuário quiser.
- Conferências manuais (não automatizáveis aqui): o instalador com as telas visíveis, outro computador,
  Windows 10, arrastar fotos do Explorador, abrir um PNG gerado no app Fotos.

## O que a Etapa 16 entregou (D-48)
- Auditoria: rede e processos com a interface inteira (triagem e janela da IA incluídas), fuzzing completo (370 casos,
  0 violações), suíte (**863 aprovados, 0 falhas**).
- 3 defeitos corrigidos: avaliação perdida com disco cheio, comparação sem legenda, teste da fila intermitente.
- Versão 1.1.0: pacote conferido (pixels dos 11 CR2 iguais à referência, triagem e IA pelo programa empacotado),
  instalado neste computador. README, manual, CHANGELOG, DECISIONS, ROADMAP e CLAUDE.md atualizados.

## O que a Etapa 15 entregou (D-47)
- Janela "Avaliação por IA" (`ui/dialogo_ia.py`, `ui/ia_na_tela.py`), botão "Avaliar", seção no manual.
- Suíte: **861 aprovados, 0 falhas**. Conferida com o Ollama real pela janela.
- Não conferido com mouse de verdade nem em 150%: vale o usuário experimentar antes da Etapa 16.

## O que a Etapa 14 entregou (D-46)
- `aeroraw/ia/`, `jobs/avaliacao.py`, `tools/avaliar_ia.py`, três configurações e seis erros. Sem dependência nova.
- A documentação do Ollama mostrou que o servidor local repassa modelos `:cloud` à internet: o programa os recusa.
- Conferido com um Ollama real: 104 a 185 s por foto, pico de 4,0 GB, cancelamento em 1,3 s. O teste achou e
  corrigiu um defeito no caminho compatível com a OpenAI (modelo que raciocina).
- **Ollama 0.40.22 e `qwen3.5:4b` ficaram instalados** neste computador (autorizado pelo usuário). O Ollama inicia
  com o Windows.

## O que a Etapa 13 entregou (D-45)
- Botão "Analisar", filtros (Todas, Nítidas, Borradas, Olhos fechados, Aprovadas), sensibilidade, indicadores e
  caixa de aprovação em cada foto, "Converter aprovadas". Código em `ui/triagem_na_tela.py`, `ui/janela.py` e
  `ui/partes.py`.
- Suíte: **751 aprovados, 0 falhas**. Depois dela mudaram só dois textos do "Sobre" e a medição de memória de
  `tools/avaliar_triagem.py`; os 584 unitários rodaram de novo e passaram.
- Correção de um número da Etapa 12: o pico de memória da análise é de ~220 MB, não 145 MB.

## O que a Etapa 12 entregou (D-44)
- `aeroraw/triagem/` (resultado, medidas, modelos, analise), `jobs/triagem.py` e `resources/modelos/`. Os modelos
  são o YuNet e os `.tflite` oficiais do MediaPipe, com SHA-256 e licenças.
- Também: os erros `ModeloIndisponivel` e `TriagemIndisponivel`, `tools/avaliar_triagem.py`, a triagem no
  `fuzz_cr2.py`, a receita do PyInstaller, `_licencas`, os avisos de terceiros e o TECNICO.
- Resultados:
  - Paridade com o MediaPipe oficial.
  - Empacotado igual byte a byte ao Python.
  - Fuzzing com 370 casos e 0 violações.
  - Suíte: **724 aprovados, 0 falhas**.
  - "Média": nitidez com 0 erros e 3 incertas; olhos com 1 erro e 1 incerto, em 35 fotos.
- Defeito achado e corrigido: um rosto grande e tremido passava como nítido. A faixa dos olhos virou a segunda
  medida.

## O que a Etapa 11 entregou (D-44)
- `spikes/s38_rostos_olhos.py`, `spikes/s39_nitidez.py` e `spikes/s40_triagem_prototipo.py`. Nenhum código de `src/`
  mudou. Os modelos e os rótulos ficaram na pasta temporária, fora do projeto.
- Métodos escolhidos:
  - Rosto: YuNet, depois Face Mesh V2.
  - Olhos: eyeBlink do modelo de expressões do MediaPipe.
  - Nitidez: medida de Crete no rosto; sem rosto, laplaciano p90 a 640 px.
  - Sem rosto, olhos = "N/A".
- Protótipo em 30 fotos:
  - Nitidez certa em **26 de 27**. O erro foi uma foto noturna tremida com pontos de luz.
  - Olhos certos em **14 de 15**. O erro foi um rosto de olhos semicerrados com nota baixa.
  - Mediana de **0,18 s** por foto (máximo 0,77 s). Memória: 40 MB antes dos modelos, pico de **141 MB**.
- `.gitignore`: `fotos_treinamento/` e `prints/`.

## O que a Etapa 10 entregou
- Instalador, ZIP portátil e SHA-256 (`tools/montar_distribuicao.py`, `packaging/instalador.iss`).
- `LICENSE` (MIT), `AVISOS_DE_TERCEIROS.md`, textos das licenças, `docs/MANUAL.md`, `docs/TECNICO.md`.
- Logo do usuário no programa e no ícone; identificação do executável; versão 1.0.0.
- `.gitignore` corrigido (não leva fotos nem o `aero-ui-kit/`).
- Suíte: **682 aprovados, 0 falhas, em 14 min 49 s**. O programa empacotado converteu os 11 CR2 com pixels
  idênticos à referência; instalar, desinstalar e reinstalar conferidos. Detalhes no QUALITY_REPORT.

## O que a Etapa U5 entregou
- Textos, alinhamentos e folgas revisados (D-42); medições finais; executável refeito e instalado.
- Suíte: **681 aprovados, 0 falhas, em 22 min 43 s** (11 novos). Reformulação inteira: +5,4 MB em repouso, mesma velocidade, pixels iguais.
- O histórico real do usuário tem 10 linhas gravadas pela suíte entre 07 e 10/12 (fotos do acervo, destino na pasta
  temporária do pytest). A causa foi corrigida; as linhas só saem se o usuário pedir.

## O que a Etapa U4 entregou
- `ui/auxiliares.py` (base das janelas e mensagens) e `ui/aero/menu.py` (menu do logo); `dialogos.py` refeito e a
  janela "Sobre"; botão Claro/Escuro e Ctrl+T.
- Suíte: **670 aprovados, 0 falhas, em 19 min 8 s** (25 novos). 24 de 24 conferências com mouse e teclado reais.

## O que a Etapa U3 entregou
- `ui/partes.py` (barra, convite, lista, prévia, doca, aviso de arrastar) e `ui/aero/pecas.py` (texto com
  reticências, lista suspensa, cartão, seção recolhível); `Moldura.definir_doca`; `janela.py` e `painel_opcoes.py`
  reorganizados sem perder função.
- `core/`, `jobs/` e `config/` intactos. Suíte: **645 aprovados, 0 falhas, em 15 min 3 s** (23 novos); 24 de 24 contraprovas detectadas.
- Pendente de conferência pelo usuário: arrastar fotos e pastas do Explorador para a nova tela.

## O que a Etapa U2 entregou
- `ui/aero/moldura.py` (desenho, botões e comportamento nativo) e `ui/aero/vidro.py` (modos e chamadas ao
  Windows). A janela principal herda de `Moldura`; seletor "Moldura" no cabeçalho; campo `vidro` nas configurações.
- `core/` e `jobs/` intactos. Suíte: **622 passaram em 12 min 49 s** (45 novos); 20 de 20 contraprovas detectadas.
- Pendente de conferência pelo usuário: desligar "Efeitos de transparência" no Windows com o programa aberto
  (a moldura deve ficar opaca e voltar ao religar) e abrir num computador sem DWMBlurGlass.

## O que a Etapa U1 entregou
- `ui/aero/` (cores, orbes, símbolos, logo, movimento, botão-orbe, folha de estilo) e a galeria
  `tools/galeria_ui.py`; `temas.py` e `icones.py` reescritos; `janela.py` só com ajustes de fonte e largura.
- `core/` e `jobs/` intactos. Suíte: **577 passaram em 10 min 58 s** (32 novos); 11 de 11 contraprovas detectadas.
- Cópia da interface anterior só na pasta temporária da sessão (o projeto não usa git).

## O que a Etapa 9 entregou
- Fuzzing reproduzível (`tools/fuzz_cr2.py`): 370 CR2 danificados sem nenhuma violação.
- 6 defeitos achados e corrigidos (D-37): data de captura inválida recusava a foto; limpeza apagava o
  parcial de outra instância; variáveis do Perl quebravam/injetavam código no ExifTool; caminho longo
  com mensagem enganosa e falha tardia; relatório lia o nome do computador; relatório adulterado
  derrubava o histórico.
- Auditoria de cor de ponta a ponta (ΔE2000 ≤ 0,074 entre os três espaços), GPS, preto em ISO 3200,
  ganchos de auditoria (sem rede, sem outros programas, sem registro), duas instâncias no mesmo
  destino, caminhos difíceis. Detalhes no QUALITY_REPORT (Etapa 9).

## Últimos arquivos criados/modificados (Etapa 9)
- Novos: `tools/fuzz_cr2.py`, `tests/auditoria_cor.py`, `tests/integration/test_auditoria_corpus.py`
- Alterados: `core/errors.py`, `core/gravacao.py`, `core/metadata.py`, `core/validator.py`,
  `core/relatorio.py`, `jobs/worker.py`, `jobs/fila.py`, `jobs/tasks.py`, `ui/dialogos.py`; testes
  `test_fila`, `test_gravacao_validator`, `test_config_logs_metadata`, `test_worker`, `dubles_fila`,
  `ajudantes_worker`
- Documentos: DECISIONS (D-37; D-14, D-23, D-28), CHANGELOG, QUALITY_REPORT, ROADMAP, README,
  CLAUDE.md, `tests/corpus/MANIFEST.md`

## Testes executados na Etapa 9
- `python -m pytest`: **545 passaram** em 9 min 46 s (33 novos), código de saída 0 — inclusive a
  regressão (SHA-256 dos pixels dos 11 CR2 idêntico à referência).
- Fuzzing completo (`tools/fuzz_cr2.py`, semente 9, 370 casos) depois das correções: 0 violações,
  0 casos para analisar, 0 ExifTool órfão, 638 s.
- 13 contraprovas da etapa: 13 detectadas numa única rodada, arquivos restaurados (SHA-256).

## Problemas conhecidos
- O pico de memória da conversão é o da LibRaw na revelação (~822 MB em 50 MP).
- Não testado em computador de 4 GB nem com 2 núcleos (só limite de memória imposto ao processo).
- Cores na tela supõem monitor sRGB.
- sRAW/mRAW ~13% mais escuro que o RAW da mesma cena (D-15).
- Corrupção de poucos bytes no fluxo RAW pode ser indetectável (D-20).
- Caminhos acima de 259 caracteres não são suportados (só avisados) (D-37).
- Data de captura danificada no CR2 pode ser "consertada" de outro jeito pelo ExifTool (D-37).
- Referências de regressão valem para este ambiente (LibRaw 0.22.2, NumPy 2.5.5).
- A pasta é um repositório git, mas os commits são do usuário (nunca do Claude).
- Executável e instalador sem assinatura digital: o SmartScreen avisa na primeira execução.
- Triagem: limites calibrados em 35 fotos, de uma câmera só, com 5 rostos borrados. A folga da faixa dos olhos é
  estreita; olho semicerrado pode sair como aberto (D-44).

## Próxima ação
Nenhuma etapa planejada. O usuário faz o commit e publica a 1.1.0. Pedidos novos (ex.: recalibrar a triagem com mais
fotos, a Microsoft Store) começam com um plano de etapa e autorização, como sempre.

## Como retomar
1. `python -m venv .venv` e `.venv\Scripts\python -m pip install -r requirements-dev.txt`
2. `.venv\Scripts\python tools\baixar_corpus.py` (se `tests/corpus` estiver vazio ou incompleto)
3. `.venv\Scripts\python -m pytest`
4. Ler `CLAUDE.md`, este arquivo e `DECISIONS.md`.
