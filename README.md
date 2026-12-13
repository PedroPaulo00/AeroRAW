# AeroRAW Converter

Conversor **gratuito e offline** para Windows 10/11 que transforma fotografias Canon RAW
(`.CR2`) em **PNG RGB de 16 bits por canal**, preservando o máximo de informação possível da
revelação, com perfil de cor ICC incorporado, metadados EXIF e verificação automática de
integridade.

> **Versão 1.1.0**, com triagem de fotos borradas e de olhos fechados e avaliação opcional por uma
> IA do próprio computador. Otimizado (22 MP em ~5,5 s num computador de 6 núcleos; ver
> `docs/PERFORMANCE_REPORT.md`) e auditado (fuzzing com CR2 danificados, cor de ponta a ponta,
> segurança; ver `QUALITY_REPORT.md`).

## Baixar e instalar
Baixe o instalador (ou o ZIP portátil) na página **Releases** do projeto. Como instalar, o que fazer
quando o Windows avisar que o programa é desconhecido e como usar estão no
**[manual](docs/MANUAL.md)**.

## O que o AeroRAW promete (e o que não promete)
- ✅ PNG RGB 16 bits/canal, sem perdas na codificação, resolução original da área útil.
- ✅ Nenhuma etapa em 8 bits, nenhum JPEG intermediário, miniatura embutida nunca usada na conversão.
- ✅ A conversão não aplica nitidez, redução de ruído, saturação, contraste, IA, redimensionamento ou
  ajustes automáticos.
- ✅ CR2 original jamais modificado (verificado por SHA-256).
- ✅ Mesmo enquadramento do JPEG da câmera (bordas do sensor registradas pela Canon).
- ✅ Altas luzes estouradas brancas e neutras, sem clarear a foto por conta própria.
- ✅ Cada PNG é verificado (pixels decodificados pela libpng iguais à revelação) ANTES de receber o
  nome final; um arquivo existente nunca é sobrescrito sem autorização.
- ✅ Relatório técnico de cada conversão (e de cada falha), com a evidência de cada verificação,
  guardado só no seu computador.
- ⚠️ RAW e PNG são representações diferentes: a revelação (demosaicing, balanço de branco,
  conversão de cor) é uma transformação. "Sem perdas" refere-se à gravação do PNG, que é
  verificada pixel a pixel.
- ⚠️ As cores não reproduzem os Picture Styles proprietários da Canon (JPEG da câmera / DPP).
  Sem brilho automático, a imagem tende a parecer menos contrastada que o JPEG da câmera —
  isso é o comportamento fiel aos dados.

## Como usar
1. Abra o AeroRAW Converter (direto do código: `.venv\Scripts\python tools\abrir.py`).
2. Arraste fotos `.CR2` ou pastas inteiras para a janela (ou use "Fotos" e "Pasta").
3. Em "Opções", escolha o modo (Fidelidade Máxima é o padrão) e o destino. A linha "Saída", embaixo, resume o
   que será gerado.
4. "Converter todas", ou selecione algumas (Ctrl, Shift, Ctrl+A) e converta só elas. "Cancelar"
   para a fila: o que já foi convertido fica e nenhum PNG incompleto é deixado.
5. Depois: "Relatório" (técnico), "Comparar" (revelação × PNG), "Destino" (abre a pasta) e "Histórico".

Triagem (opcional, a partir da 1.1.0): "Analisar" aponta as fotos borradas e as de olhos fechados, com modelos
que rodam no próprio computador, e "Converter aprovadas" deixa essas de fora. A análise erra às vezes: confira
antes de descartar (ver o [manual](docs/MANUAL.md)).

Avaliação por IA (opcional, desligada, a partir da 1.1.0): "Avaliar" pede a um modelo de IA **deste computador**
notas por critério, ponto forte, limitação e uma sugestão, e ordena as fotos pela nota. O AeroRAW não traz a IA:
é preciso instalar o Ollama e um modelo que enxergue imagens (cerca de 5 GB no total; ver o manual). Sem placa de
vídeo dedicada, cada foto leva de 2 a 3 minutos.

Em janelas estreitas as opções ficam fechadas; o botão "Opções" as mostra no lugar da prévia.

Tema escuro: botão "Escuro" na barra, ou Ctrl+T. O logo, no canto da barra de título, abre o menu (também F10)
com os três temas, a moldura, o histórico, a pasta de destino e "Sobre", que lista os atalhos do teclado.

"Moldura" escolhe a borda da janela: vidro com desfoque, vidro sem desfoque ou opaca. Se o Windows não permitir
transparência no momento, ela fica opaca sozinha e o menu explica o motivo.

"Fotos ao mesmo tempo" (1 por padrão) acelera lotes usando mais memória. Mesmo com 1, cada
conversão já usa todos os núcleos do processador na compressão e na curva de cor.

Metadados: por padrão tudo o que a câmera gravou é preservado. No modo Personalizado,
"Remover dados pessoais" tira do PNG autor, direitos autorais, dono, números de série, GPS e as
notas do fabricante (a dica da opção lista o que fica).

A imagem grande na janela é a prévia JPEG que a câmera guardou no CR2, só para você reconhecer a
foto: não é a revelação e não é usada na conversão.

Caminhos longos: sem o suporte a caminhos longos ligado no Windows (o padrão), nenhum programa
abre arquivos com caminho acima de 259 caracteres. O AeroRAW avisa nesse caso; mova a foto ou
escolha um destino com caminho mais curto.

Privacidade: o programa não usa a internet, não inicia com o Windows e não lê o nome do computador.
Os únicos programas que ele inicia são o próprio processo de conversão e o ExifTool (conferido com
ganchos de auditoria do Python; ver `QUALITY_REPORT.md`, Etapas 9 e 16). A triagem também roda sem rede.
A única conexão possível é a da avaliação por IA, se você a ligar: só com um programa deste computador
(`127.0.0.1`), levando uma cópia reduzida da prévia, sem os dados da câmera. Modelos "na nuvem" são recusados.

## Tecnologias
Python 3.12 · rawpy/LibRaw · NumPy · codificador PNG próprio (zlib) · OpenCV (validação e triagem) ·
PySide6 · ExifTool · perfis ICC Compact ICC Profiles (CC0) · YuNet e MediaPipe (triagem) · Ollama ou
compatível (IA local, opcional, não incluído). Justificativas em `DECISIONS.md`.

## Ambiente de desenvolvimento
Compilação, instalador e organização do código: [docs/TECNICO.md](docs/TECNICO.md).

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python tools\baixar_corpus.py     # baixa 11 CR2 CC0 de teste (só no desenvolvimento)
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -X utf8 tools\inspecionar.py caminho\foto.CR2
.\.venv\Scripts\python -X utf8 tools\revelar.py caminho\foto.CR2   # revela e mostra o resumo técnico
.\.venv\Scripts\python -X utf8 tools\converter.py --destino PASTA --relatorio caminho\foto.CR2   # gera o PNG
.\.venv\Scripts\python -X utf8 tools\comparar.py ANTIGO.png NOVO.png   # igualdade, PSNR e SSIM
.\.venv\Scripts\python tools\benchmark.py --arquivos "EOS_350D*"
.\.venv\Scripts\python -X utf8 tools\avaliar_ia.py --listar   # IA local: modelos; --modelo NOME foto.CR2 avalia
.\.venv\Scripts\python -X utf8 tools\fuzz_cr2.py --saida %TEMP%\fuzz --quantidade 120   # CR2 danificados
.\.venv\Scripts\python -X utf8 tools\montar_distribuicao.py   # instalador, ZIP e SHA-256 em dist\
```

## Licença
[MIT](LICENSE) © 2026 Pedro Paulo de Lima.

Os componentes de terceiros (Qt, LibRaw, ExifTool e outros) têm licenças próprias, listadas em
[AVISOS_DE_TERCEIROS.md](AVISOS_DE_TERCEIROS.md).
