# AeroRAW Converter — Manual

O AeroRAW transforma fotos Canon RAW (`.CR2`) em imagens **PNG de 16 bits por canal**. É gratuito,
funciona sem internet e **nunca altera nem apaga as suas fotos originais**.

## O que o computador precisa ter
- Windows 10 (versão 1809 ou mais nova) ou Windows 11, de 64 bits.
- Cerca de 300 MB livres para o programa.
- Memória: fotos grandes usam bastante. Uma foto de 50 megapixels chega a cerca de 1,2 GB durante a
  conversão.
- Espaço para os PNG: eles são bem maiores que o CR2 (de dezenas a centenas de MB cada um).

## Como instalar
Há duas formas. As duas dão no mesmo programa.

**Com o instalador (recomendado)**
1. Abra `AeroRAW-Converter-1.0.0-instalador.exe`.
2. Aceite a licença e clique em "Avançar" até o fim. Não é preciso ser administrador.
3. Abra o AeroRAW pelo atalho da Área de Trabalho ou pelo menu Iniciar.

**Sem instalar (versão portátil)**
1. Clique com o botão direito em `AeroRAW-Converter-1.0.0-portatil.zip` e escolha "Extrair tudo".
2. Entre na pasta "AeroRAW Converter" e abra `AeroRAW Converter.exe`.

Mantenha o arquivo `.exe` junto das outras pastas: ele não funciona sozinho.

## O aviso "O Windows protegeu o computador"
Na primeira vez, o Windows pode mostrar uma tela azul dizendo que o programa é desconhecido. Isso
acontece com todo programa que não tem uma assinatura digital paga, e o AeroRAW não tem.

Se você baixou o arquivo do lugar oficial: clique em **"Mais informações"** e depois em
**"Executar assim mesmo"**.

Para ter certeza de que o arquivo é o original, abra o PowerShell na pasta do arquivo e digite:

```
Get-FileHash .\AeroRAW-Converter-1.0.0-instalador.exe
```

O código que aparecer em "Hash" deve ser igual ao que está no arquivo `SHA256SUMS.txt`, publicado
junto com o programa (letras maiúsculas ou minúsculas não fazem diferença). Se for diferente, não
abra o arquivo.

## Como converter
1. **Adicione as fotos.** Arraste arquivos `.CR2` ou pastas inteiras para a janela, ou use os botões
   "Fotos" e "Pasta".
2. **Escolha o modo**, em "Opções":
   - **Fidelidade Máxima** (padrão): usa o balanço de branco da câmera, sem nenhum ajuste, no espaço
     de cor ProPhoto RGB. É o melhor para guardar e editar.
   - **Compatibilidade**: igual, mas em sRGB. É o melhor para ver em qualquer programa, enviar ou
     publicar.
   - **Personalizado**: você escolhe cada ajuste.
3. **Escolha o destino**: a mesma pasta da foto original ou outra pasta. Se já existir um arquivo com
   o mesmo nome, o padrão é criar um novo (`foto (1).png`). Nada é substituído sem você confirmar.
4. Clique em **"Converter todas"**. Para converter só algumas, selecione-as na lista (com Ctrl ou
   Shift) e use "Converter selecionadas".

"Cancelar" para a fila: o que já foi convertido fica, e nenhum PNG pela metade é deixado.

A imagem grande que aparece na janela é a miniatura que a câmera guardou dentro do CR2. Ela serve só
para você reconhecer a foto; a conversão usa os dados do sensor.

## Depois de converter
- **Destino**: abre a pasta onde o PNG foi salvo.
- **Relatório**: mostra os detalhes técnicos da conversão e cada conferência que foi feita.
- **Comparar**: revela a foto de novo e confere, ponto a ponto, se o PNG gravado é igual.
- **Histórico**: lista as conversões anteriores.

## Opções do modo Personalizado
| Opção | O que faz |
|---|---|
| Demosaicing | O método que monta a imagem colorida a partir do sensor. Na dúvida, não mude. |
| Balanço | Balanço de branco: o da câmera, luz do dia ou automático. |
| Cor | Espaço de cor: sRGB, Adobe RGB ou ProPhoto RGB. |
| Altas luzes | "Recortar" deixa as áreas estouradas brancas. "Preservar sinal" escurece a foto para você recuperar essas áreas num editor. |
| Área | O mesmo enquadramento do JPEG da câmera, ou toda a área visível do sensor. |
| Compressão | Muda só o tamanho do arquivo e o tempo de gravação. A imagem é idêntica. |
| Preservar metadados EXIF | Copia para o PNG os dados da foto (data, câmera, lente, exposição). |
| Remover dados pessoais | Tira do PNG autor, direitos autorais, dono da câmera, números de série e localização (GPS). |

"Fotos ao mesmo tempo" (em "Lote e memória") acelera lotes grandes, mas usa mais memória. O
recomendado é 1.

## Aparência
- O botão "Escuro" (ou Ctrl+T) troca entre o tema claro e o escuro.
- O logo no canto da janela (ou a tecla F10) abre o menu, com os três temas (claro, escuro e
  simplificado), o tipo de moldura, o histórico, a pasta de destino e "Sobre".
- Em computadores mais fracos, use o tema simplificado.

## Atalhos do teclado
| Atalho | Ação |
|---|---|
| Ctrl+O | Escolher fotos |
| Ctrl+Shift+O | Escolher uma pasta |
| Del | Tirar da lista (não apaga o arquivo) |
| Ctrl+Enter | Converter as selecionadas |
| Ctrl+Shift+Enter | Converter todas |
| Ctrl+T | Tema claro ou escuro |
| F10 | Menu do programa |

## Perguntas comuns
**O PNG ficou mais escuro e com menos contraste que o JPEG da câmera. Está errado?**
Não. A câmera aplica realce de cor, contraste e nitidez no JPEG. O AeroRAW mostra o que o sensor
registrou, sem esses efeitos. Você pode aplicar os ajustes que quiser num editor de imagens.

**Serve para outros formatos, como CR3, NEF ou ARW?**
Não. Só para `.CR2` da Canon.

**O programa diz que o caminho é longo demais.**
O Windows, na configuração padrão, não abre arquivos cujo caminho completo passa de 259 caracteres.
Mova a foto para uma pasta mais perto do início do disco, ou escolha um destino com nome mais curto.

**Falta memória para converter.**
Feche outros programas e mantenha "Fotos ao mesmo tempo" em 1. Como último recurso, marque "Aceitar
pouca memória (lento)".

**O programa envia alguma coisa pela internet?**
Não. Ele não usa a internet, não coleta dados e não inicia junto com o Windows.

## Onde ficam as configurações e o histórico
Em `%LOCALAPPDATA%\AeroRAW` (cole esse endereço na barra do Explorador de Arquivos). Ali estão as
configurações, o histórico, os relatórios e os registros de erro, tudo só no seu computador.

## Como desinstalar
- Instalado: Configurações do Windows → Aplicativos → Aplicativos instalados → AeroRAW Converter →
  Desinstalar.
- Portátil: apague a pasta do programa.

As configurações e o histórico não são apagados. Se quiser apagar também, delete a pasta
`%LOCALAPPDATA%\AeroRAW`. Suas fotos e os PNG gerados não são tocados.

## Licença
O AeroRAW é um programa livre, sob a licença MIT (arquivo `LICENSE.txt`), © 2026 Pedro Paulo de Lima.
Ele usa componentes de outros autores, cada um com a sua licença: veja `AVISOS_DE_TERCEIROS.txt` e a
pasta `licencas`.
