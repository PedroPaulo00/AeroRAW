"""Cores e medidas da interface, num lugar só.

Origem: seções 5A (campos), 7C (escalas), 7F (interior claro) e 7G (interior escuro) do manual do
Aero UI Kit. As cores com transparência do kit foram compostas sobre a superfície do tema, porque os
campos daqui ficam sempre sobre ela. O que o kit não define é extensão do projeto: está marcado com
"ext.". O tema muda SÓ o interior: orbes e moldura têm cores fixas (``orbes.py``).
"""
from __future__ import annotations

# ------------------------------------------------------------------ medidas (unidades lógicas)
FONTE = "Segoe UI"           # decisão do usuário: presente no Windows, sem fonte comercial embutida (D-11)
FONTE_CORPO_PT = 9.75        # 13 px a 100%: menor corpo da faixa 13–16 do kit para desktop
ESPACO = (4, 8, 12, 16, 24, 32, 48)
RAIO_CAMPO = 4
RAIO_PAINEL = 4
RAIO_SELECAO = 2
ALVO_MINIMO = 28             # altura mínima de controles de mouse/teclado no desktop (ext.)

# ------------------------------------------------------------------ interior
CLARO = dict(
    superficie="#FFFFFF", lateral="#F7FAFD", fundo1="#F7FAFF", fundo2="#E5EDF8",
    barra1="#F7FAFF", barra2="#E5EDF8", divisor="#C8D6E5", borda="#A4B9CE",
    texto="#1B2734", texto_fraco="#526173", titulo="#246B42", destaque="#0074AD", destaque_texto="#FFFFFF",
    realce="#F0F7FF", realce_borda="#C5DDF2", selecao1="#EEF7FF", selecao2="#D8EBFF", selecao_borda="#9EC5EE",
    selecao_texto="#1B2734",
    campo1="#D3E9FF", campo2="#E6F5FF", campo3="#F6FCFF", campo_borda="#73B5E1", campo_realce="#0086CC",
    campo_texto="#0A1A2E", campo_lido="#EDF3F7", campo_off="#E2EAF0", campo_off_texto="#536675",
    marcador="#4E667B",  # ext.: um tom abaixo do #526B80 do kit, que dava 4,47 no topo do campo
    botao1="#FFFFFF", botao2="#F2F8FC", botao3="#E3EFF7", botao4="#EDF5FA", botao_borda="#9BBDCD",
    botao_texto="#244E64", botao_sob1="#F2FBFF", botao_sob2="#DDF3FC", botao_sob3="#C6E9F8", botao_sob4="#DAF1FB",
    botao_apertado1="#C4DFEC", botao_apertado2="#D6EBF4",
    primario1="#E9F9B4", primario2="#C3E847", primario3="#A2D218", primario4="#C6EE4C", primario_borda="#6E9A12",
    primario_texto="#17330A", primario_sob1="#F3FFCB", primario_sob2="#D2F45C", primario_sob3="#B2E224",
    primario_sob4="#DBFF6B",
    barra_fundo1="#DCE3EA", barra_fundo2="#F4F7FA",
    rolagem_trilho="#EEF2F6", rolagem1="#FDFEFF", rolagem2="#E6EDF4", rolagem3="#D3DEE9", rolagem4="#C3D1DF",
    rolagem_borda="#9DB1C4",
    desativado="#6D7B89", ok="#1F6B1F", erro="#A32323", aviso="#7A4B00",
    # fundo das fotos: cinza NEUTRO (R=G=B) para não enviesar a leitura das cores (ext.)
    visor="#D6D6D6", visor_texto="#303030",
)
ESCURO = dict(
    superficie="#171E27", lateral="#1C2530", fundo1="#2B394A", fundo2="#1C2530",
    barra1="#2B394A", barra2="#22303F", divisor="#3C4D60", borda="#52677D",
    texto="#E3ECF5", texto_fraco="#AFC0D1", titulo="#9DD6AE", destaque="#84CAFF", destaque_texto="#0E1A26",
    realce="#233346", realce_borda="#4B6987", selecao1="#2B435A", selecao2="#23374B", selecao_borda="#668EB2",
    selecao_texto="#F1F7FC",
    campo1="#141D28", campo2="#1A2633", campo3="#202E3D", campo_borda="#607F9B", campo_realce="#91BADC",
    campo_texto="#E7F0F8", campo_lido="#212C39", campo_off="#252D37", campo_off_texto="#9BA8B5",
    marcador="#AEBFD0",
    botao1="#3F566C", botao2="#35495D", botao3="#2A3C4E", botao4="#2E4256", botao_borda="#6987A1",
    botao_texto="#E3EEF8", botao_sob1="#4C6882", botao_sob2="#3F5B76", botao_sob3="#314B64", botao_sob4="#3A5570",
    botao_apertado1="#1B2937", botao_apertado2="#253548",
    primario1="#E9F9B4", primario2="#C3E847", primario3="#A2D218", primario4="#C6EE4C", primario_borda="#D0FFAC",
    primario_texto="#17330A", primario_sob1="#F3FFCB", primario_sob2="#D2F45C", primario_sob3="#B2E224",
    primario_sob4="#DBFF6B",
    barra_fundo1="#0F161E", barra_fundo2="#202E3D",
    rolagem_trilho="#1A232D", rolagem1="#4A6178", rolagem2="#3D5267", rolagem3="#314558", rolagem4="#2B3D4F",
    rolagem_borda="#607F9B",
    desativado="#8B9AA9", ok="#9BE08F", erro="#FF9B9B", aviso="#FFD27A",
    visor="#262626", visor_texto="#DCDCDC",
)
# Simplificado: as mesmas peças sem degradê (todas as paradas com a mesma cor), para máquinas modestas.
SIMPLES = dict(
    superficie="#FFFFFF", lateral="#F4F6F8", fundo1="#EEF2F6", fundo2="#EEF2F6",
    barra1="#EEF2F6", barra2="#EEF2F6", divisor="#C3CFDB", borda="#93A5B7",
    texto="#16212C", texto_fraco="#46566A", titulo="#1F5F3A", destaque="#00659A", destaque_texto="#FFFFFF",
    realce="#E8F1FA", realce_borda="#B6CDE2", selecao1="#D4E7FA", selecao2="#D4E7FA", selecao_borda="#6FA3D3",
    selecao_texto="#16212C",
    campo1="#FFFFFF", campo2="#FFFFFF", campo3="#FFFFFF", campo_borda="#7A93AB", campo_realce="#00659A",
    campo_texto="#16212C", campo_lido="#EDF1F5", campo_off="#E4E9EE", campo_off_texto="#4F5F6F",
    marcador="#52677C",
    botao1="#E6ECF2", botao2="#E6ECF2", botao3="#E6ECF2", botao4="#E6ECF2", botao_borda="#8CA0B3",
    botao_texto="#1C3B50", botao_sob1="#D3E5F3", botao_sob2="#D3E5F3", botao_sob3="#D3E5F3", botao_sob4="#D3E5F3",
    botao_apertado1="#BCD3E4", botao_apertado2="#BCD3E4",
    primario1="#B5DD33", primario2="#B5DD33", primario3="#B5DD33", primario4="#B5DD33", primario_borda="#6E9A12",
    primario_texto="#17330A", primario_sob1="#C6EC4A", primario_sob2="#C6EC4A", primario_sob3="#C6EC4A",
    primario_sob4="#C6EC4A",
    barra_fundo1="#E4E9EE", barra_fundo2="#E4E9EE",
    rolagem_trilho="#EEF2F6", rolagem1="#C9D4DF", rolagem2="#C9D4DF", rolagem3="#C9D4DF", rolagem4="#C9D4DF",
    rolagem_borda="#93A5B7",
    desativado="#66747F", ok="#1F6B1F", erro="#A32323", aviso="#7A4B00",
    visor="#D6D6D6", visor_texto="#303030",
)

_atuais: dict[str, str] = CLARO


def usar(cores: dict[str, str]) -> None:
    """Cores do tema em uso, para o que é pintado por código (chamado por ``temas.aplicar_tema``)."""
    global _atuais
    _atuais = cores


def atuais() -> dict[str, str]:
    return _atuais


# Pares (texto, fundo) com contraste WCAG >= 4,5 exigido por teste. Nos degradês, vale a pior parada.
PARES_DE_CONTRASTE = (
    *((t, f) for t in ("texto", "texto_fraco", "titulo", "ok", "erro", "aviso")
      for f in ("superficie", "lateral", "fundo1", "fundo2", "barra1", "barra2")),
    ("destaque", "superficie"), ("destaque_texto", "destaque"),
    # cartões de modo e linhas da lista, marcados ou sob o ponteiro
    *((t, f) for t in ("texto", "texto_fraco", "titulo", "ok", "erro", "aviso")
      for f in ("selecao1", "selecao2", "realce")),
    *(("selecao_texto", f) for f in ("selecao1", "selecao2", "realce")),
    *((t, f) for t in ("campo_texto", "marcador") for f in ("campo1", "campo2", "campo3")),
    ("campo_texto", "campo_lido"), ("campo_off_texto", "campo_off"),
    *(("botao_texto", f) for f in ("botao1", "botao2", "botao3", "botao4", "botao_sob1", "botao_sob2", "botao_sob3",
                                   "botao_sob4", "botao_apertado1", "botao_apertado2")),
    *(("primario_texto", f) for f in ("primario1", "primario2", "primario3", "primario4", "primario_sob3")),
    ("visor_texto", "visor"),
)
# Limites de controles e indicação de foco: WCAG 1.4.11 pede >= 3 contra o fundo vizinho.
PARES_DE_FOCO = (("destaque", "superficie"), ("destaque", "fundo2"), ("destaque", "lateral"), ("destaque", "campo1"))
