# Acervo de CR2 reais para testes

Fonte: https://raw.pixls.us — todos os 11 arquivos abaixo estão marcados como **CC0 (domínio público)**
no repositório (`json/getrepository.php?set=all`, consultado em 2026-12-07), e o SHA-256 local
confere com o publicado. Os arquivos não são versionados; baixe com `python tools/baixar_corpus.py`.

| Arquivo local | Câmera | Modo | MP | Observação | SHA-256 |
|---|---|---|---|---|---|
| EOS_350D__IMG_1707.CR2 | EOS 350D | RAW | 8 | CR2 antigo, 12 bits | 8cbb84e04d93b005fe082da9c954122a612b5281af00aa088d767850f343fd38 |
| EOS_5D_Mark_III__5G4A9394.CR2 | EOS 5D Mark III | RAW | 22 | 14 bits | ec069b178b9383d80c72f8cdc1b79bd54ca451e7c20793b109d8ad73bef6bdf6 |
| EOS_5D_Mark_III__5G4A9395.CR2 | EOS 5D Mark III | mRAW (sRAW1) | 10 | já demosaicado pela câmera (YCbCr) | bca87871cd91523e0ff4450a51a1a677de9241c3110b213b99198b9ed3751f66 |
| EOS_5D_Mark_III__5G4A9396.CR2 | EOS 5D Mark III | sRAW (sRAW2) | 5,5 | já demosaicado pela câmera (YCbCr) | a79065e78a6c5bdbc8726e786ade02d54a7d496cc3cb4504d804c924a3d999da |
| EOS_5DS_R___DSR2002.CR2 | EOS 5DS R | RAW | 50 | maior resolução Canon CR2 — teste de memória | 01b94b0586419d64894ccdf2e7b9f1defeedc7b51dfcd306c622fe784181a9b8 |
| EOS_5D_Mark_IV__B13A0729.CR2 | EOS 5D Mark IV | RAW com Dual Pixel RAW | 30 | branco LibRaw 16383 vs. saturação Canon 14008 | 85bfec149261ffbae90797e45caae5e204e1e61ac62b92783925b5ee0f267d76 |
| EOS_80D__IMG_0096.CR2 | EOS 80D | sRAW | 6 | já demosaicado pela câmera | f9c5404b57248c21e9b269721aa0d721c3b1281c94ebdee3c50bf32db42613a8 |
| EOS_2000D.CR2 | EOS 2000D | RAW, ISO 400 | 24 | corte 15302 bem abaixo do branco de tabela 16383 (altas luzes magenta sem o detector) | 84015493df96c877c0387071a627d6940187d75695b0598694901ac0ff83876a |
| EOS_7D_ISO1250.CR2 | EOS 7D | RAW, ISO 1250 | 18 | corte 12651 abaixo da tabela 13584 (ISO de 1/3 de ponto) | b5e47c5fcf7332ac03e0134926f17a338a42e68c1fd7f83e16f45f4b767544e8 |
| EOS_60D.CR2 | EOS 60D | RAW | 18 | corte 13584 ACIMA da tabela 12279 (a LibRaw cortaria dados reais) | 865236ece3bf1f2f19a15001a8f0f99badf71e34b9eed1fead04d15daf87a154 |
| EOS_6D_Mark_II.CR2 | EOS 6D Mark II | RAW | 26 | sem áreas estouradas (o ajuste automático da LibRaw clarearia +20%) | 712815b910fa473f7aaeb97c0804292d996b16dd6b974a3ab9a7195a2e41d90c |

Lacunas (situação depois da Etapa 9):
- **Retrato** — coberto pelas fotos do usuário (abaixo).
- **GPS** — coberto com cópias temporárias em que o ExifTool grava coordenadas fictícias (meio do
  Atlântico); os originais nunca são alterados (`test_auditoria_corpus.py`).
- **ISO alto** — coberto pelas fotos do usuário: 4 em ISO 3200 e 1 em ISO 800 (só o número do ISO é
  registrado aqui).
- **CR2 corrompido** — coberto por cópias danificadas de forma reproduzível (`tools/fuzz_cr2.py`:
  truncamento, bytes trocados, diretórios TIFF adulterados, ciclos). Um arquivo danificado de
  verdade (erro de cartão) não está no acervo.
- **Cena dominada por altas luzes estouradas** — ainda em aberto (o 2000D, o 7D e o 60D têm áreas
  estouradas, mas não dominantes).

## Fotos do usuário (`tests/corpus_usuario/`, desde a Etapa 8)
Cinco CR2 de uma EOS Rebel T6 (18 MP, RAW Bayer), cedidos pelo usuário **só para os testes locais**:
não são CC0, não são versionados nem distribuídos, e contêm dados pessoais (autor e números de
série) — nunca copiar esses valores para documentos. Quatro estão em **retrato** (Orientation 8),
o que cobre a lacuna de retrato real; quatro estão em ISO 3200 (lacuna de ISO alto, Etapa 9).
Testes que as usam são pulados quando a pasta não existe (`tests/integration/test_etapa8_corpus.py`,
`test_auditoria_corpus.py`). Ficam fora das referências de regressão.
