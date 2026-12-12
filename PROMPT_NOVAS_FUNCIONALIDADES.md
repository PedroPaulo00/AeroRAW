# Prompt — Novas Funcionalidades para o AeroRAW (Triagem Técnica + Avaliação por IA)

> **Como usar no Claude Code:** coloque este arquivo na raiz do projeto (ao lado do seu `CLAUDE.md` atual, sem substituí-lo) e envie:
> `@PROMPT_NOVAS_FUNCIONALIDADES.md execute a Ação Imediata.`

---

Siga integralmente o protocolo e todas as regras técnicas do `CLAUDE.md` deste repositório (incluindo idioma pt-BR, leitura inicial de `PROGRESS.md`, `DECISIONS.md` e `ROADMAP.md`, modelos válidos **Claude Opus 5.5** e **Claude Sonnet 5.5**, níveis de esforço **baixo / médio / alto / extra alto**, e parada obrigatória para autorização antes de cada etapa).

### REGRAS ADICIONAIS DE ECONOMIA DE TOKENS E ESCOPO
1. **Leitura cirúrgica:** além dos arquivos obrigatórios do `CLAUDE.md`, leia apenas os módulos diretamente ligados à etapa atual. Evite varreduras completas sem necessidade.
2. **Alinhamento arquitetural obrigatório com o `CLAUDE.md`:**
   - Todo trabalho pesado (análise de desfoque, detecção de olhos, chamadas de IA) roda fora da linha da interface, via `ui/executor.Canal` / processo de trabalho isolado (funções de módulo sem importar Qt) e respeitando `core/progresso` para cancelamento.
   - A lista pode ter até 5000 fotos: não usar `QListWidget.row(item)` em laço nem redesenho por evento em massa.
   - UI seguindo `D-38` a `D-42`: cores em `ui/aero/tokens.py`, janelas novas herdando `JanelaAuxiliar` abertas por `_abrir_dialogo`, texto longo em `RotuloElidido`, seletores em `ListaSuspensa`, avisos via `_avisar` / `avisar` / `self.perguntar` (nunca `QMessageBox`), textos com `janela._n` e decimais com vírgula.
   - Dados vindos de fora (JSON de avaliações, respostas de API/VLM, configurações) sempre tratados como texto puro (nunca HTML) e sem travar a linha da interface.
   - **Privacidade e auditoria (`D-37`):** a triagem técnica deve ser **100% offline** e manter zero tráfego de rede. A avaliação por IA deve ser **estritamente opcional (opt-in)**, desativada por padrão, sem tocar em `socket`/rede enquanto desligada (para não violar o gancho de auditoria) e com aviso explícito ao usuário quando ativar provedor remoto (BYOK).
   - **Distribuição (`D-43`):** qualquer dependência nova deve ser leve, compatível com PyInstaller/Windows e registrada em `AVISOS_DE_TERCEIROS.md` e `montar_distribuicao._licencas`.
   - **Pipeline de conversão intocado:** a conversão `.CR2 -> PNG 16-bit` e `core/pipeline._PARAMETROS_FIXOS` não podem sofrer qualquer alteração de comportamento.

---

### FUNCIONALIDADES A IMPLEMENTAR (NOVAS ETAPAS NO ROADMAP)

#### 1. Selecionador / Triagem Técnica (100% Offline)
- **Fonte de análise:** usar a prévia JPEG embutida no `.CR2` (reaproveitando a infraestrutura de `jobs/previa` quando possível, sem revelar o RAW inteiro) para alta velocidade em lotes, com suporte opcional a PNGs já convertidos.
- **Detecção de desfoque (borradas):** métrica objetiva via OpenCV (já presente no projeto, ex.: variância do Laplaciano / Tenengrad), com sensibilidade configurável (*Baixa / Média / Alta*) e pontuação numérica por foto.
- **Detecção de olhos fechados:** detecção facial e de olhos leve e 100% offline (ex.: OpenCV YuNet/Haar + EAR ou alternativa leve compatível com `packaging/aeroraw.spec`). Se não houver rosto na foto, marcar como `"N/A"` (não penalizar).
- **Interface (PySide6):**
  - Filtros rápidos na lista: *Todas*, *Nítidas*, *Borradas*, *Olhos fechados*, *Selecionadas*.
  - Indicadores discretos por item (nitidez, olhos, status de seleção) e ação para selecionar/desmarcar ou enviar apenas as aprovadas para a fila de conversão (`jobs/fila.Lote`).

#### 2. Avaliação Fotográfica por IA (Opcional / Opt-in)
- Módulo isolado para enviar a prévia (redimensionada de forma otimizada para economizar tokens/memória) a um provedor escolhido pelo usuário:
  - **Local (100% offline):** endpoint local compatível com Ollama / OpenAI-compatible (ex.: `http://localhost:11434`).
  - **Nuvem (BYOK — opcional):** chave de API configurada pelo usuário, ativa apenas após preenchimento e confirmação explícita.
- Permitir informar uma **finalidade opcional** (ex.: portfólio, Instagram, impressão, anúncio, lembrança pessoal) e avaliar 1 foto ou um lote (com ranking final).
- Persistir o resultado estruturado (JSON local tratado como dado externo seguro) e exibir na UI (nota geral, tabela de critérios, ponto forte, limitação, melhoria prática, confiança), permitindo ordenar/filtrar pela nota.
- **Prompt de sistema obrigatório para a avaliação por IA** (guardar em constante/arquivo dedicado, preservando integralmente os pesos, princípios e formato):

```text
Quero que você avalie as fotos anexadas como um fotógrafo experiente, com franqueza e respeito. Sua tarefa é analisar a qualidade das fotografias, não a beleza, o corpo, a roupa ou o valor pessoal das pessoas retratadas.

OBJETIVO DA AVALIAÇÃO
Se eu informar uma finalidade — por exemplo, portfólio, Instagram, impressão, anúncio ou lembrança pessoal — avalie as fotos pensando nessa finalidade. Se eu não informar, use como padrão uma avaliação geral de qualidade visual e fotográfica.

PRINCÍPIOS
- Baseie a análise apenas no que está visível nas imagens.
- Não invente câmera, lente, configurações, local, intenção do fotógrafo ou condições de captura.
- Separe problemas técnicos observáveis de preferências estéticas subjetivas.
- Não trate toda regra de composição como obrigatória. Uma quebra de regra pode funcionar se contribuir para a imagem.
- Não confunda um assunto atraente com uma fotografia bem executada.
- Não aumente notas para ser gentil. Também não reduza notas só porque a imagem não segue um estilo convencional.
- Se a resolução, compressão, corte ou visualização limitar sua análise, indique isso.
- Seja específico: cite elementos concretos da imagem, como posição do assunto, áreas claras, fundo, linhas, foco ou gesto.
- Se uma característica puder ser intencional ou acidental, explique essa incerteza em vez de afirmar uma intenção.

ETAPA 1 — IDENTIFIQUE A IMAGEM
Para cada foto, indique:
- gênero provável: retrato, evento, paisagem, arquitetura, produto, fotografia documental ou outro;
- assunto principal;
- intenção ou efeito que a imagem parece buscar;
- finalidade presumida, caso eu não tenha informado uma.

ETAPA 2 — DÊ NOTAS POR CRITÉRIO
Dê uma nota de 0 a 10 para cada critério e justifique cada nota com pelo menos uma observação visível.

1. Composição e enquadramento — 25%
2. Luz e exposição — 20%
3. Foco e qualidade técnica — 15% (não penalizar desfoque de fundo intencional)
4. Momento, gesto e narrativa — 20% (adaptar ao gênero)
5. Cor e edição — 10%
6. Impacto e adequação à intenção — 10%

CALCULE A NOTA GERAL
Calcule a nota geral ponderada (1 casa decimal). Se algum critério não se aplicar, redistribua o peso e explique.

ESCALA DE REFERÊNCIA
0–2: problemas graves | 3–4: limitações importantes | 5–6: funciona, mas comum | 7–8: forte e bem resolvida | 9: excepcional | 10: caso raro.

FORMATO DA RESPOSTA PARA CADA FOTO
### Foto [número] — [gênero e assunto]
**Intenção presumida:** [descrição breve]
Tabela Markdown: Critério | Nota (X/10) | Justificativa
**Nota geral ponderada:** X/10
**O ponto mais forte:** [aspecto específico]
**O que mais limita a foto:** [aspecto específico]
**Uma melhoria prática:** [ação concreta]
**Confiança da avaliação:** alta, média ou baixa — [explicação]

SE HOUVER VÁRIAS FOTOS
Avalie cada uma individualmente, faça um ranking pela nota geral, indique qual funciona melhor para cada finalidade, explique diferenças concretas (avisando se forem de gêneros muito diferentes) e encerre com um resumo curto indicando qual escolher se pudesse ficar com apenas uma.
```

---

### AÇÃO IMEDIATA
Leia `PROGRESS.md`, `DECISIONS.md` e `ROADMAP.md` e responda **apenas** com a proposta de **Plano de Etapas** para essas novas funcionalidades (no mesmo padrão do seu protocolo: número e nome, objetivo, modelo **Claude Opus 5.5** ou **Claude Sonnet 5.5**, esforço **baixo/médio/alto/extra alto**, justificativa, arquivos a criar/modificar, critérios de conclusão e riscos técnicos) e **aguarde minha autorização** para iniciar a primeira etapa.
