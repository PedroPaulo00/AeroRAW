"""Relatório técnico por conversão (D-28).

Dois formatos a partir do MESMO dicionário:
- JSON (``montar_relatorio``/``salvar_relatorio``): para o histórico local e para auditoria;
  chaves em português, com ``versao_formato`` para permitir evolução sem quebrar leitores antigos;
- texto legível em pt-BR (``texto_relatorio``): o que a interface mostra ao usuário.

O relatório só contém o que foi MEDIDO ou APLICADO nesta conversão: cada item de verificação traz
a sua evidência; itens que não se aplicam aparecem como "não se aplica", com o motivo.
Nada aqui é enviado pela rede: os relatórios ficam em ``pasta_dados()/relatorios``.
"""
from __future__ import annotations

import json
import os
import platform
import sys
import zlib
from datetime import datetime
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO

from .. import __version__
from ..config.modes import Modo, OpcoesGravacao, OpcoesRevelacao, opcoes_do_modo
from ..config.paths import pasta_dados
from .errors import ConversaoCancelada, DestinoExistente, ErroAeroRAW, FalhaGravacao, FalhaMetadados
from .gravacao import PoliticaDuplicados, gravar_atomicamente, preparar_pasta
from .hashing import sha256_arquivo

if TYPE_CHECKING:
    from ..jobs.tasks import ResultadoConversao

VERSAO_FORMATO = 1


# ---------------------------------------------------------------------------------------------
# Ambiente
# ---------------------------------------------------------------------------------------------
def _sistema() -> str:
    """Versão do Windows (ex.: ``Windows-11-10.0.26200``) SEM consultar o nome do computador.

    ``platform.platform()`` (usado até a Etapa 8) não grava o nome, mas o LÊ: monta a resposta com
    ``platform.uname()``, que chama ``socket.gethostname()`` — visto pelo gancho de auditoria da
    Etapa 9. O nome do computador costuma conter o nome da pessoa, e o programa não precisa dele.
    """
    versao = getattr(sys, "getwindowsversion", None)
    if versao is None:
        return sys.platform
    v = versao()
    edicao = ("11" if v.build >= 22000 else "10") if v.major == 10 else f"{v.major}.{v.minor}"
    return f"Windows-{edicao}-{v.major}.{v.minor}.{v.build}"


@lru_cache(maxsize=1)
def versoes_ambiente() -> dict[str, str]:
    """Versões dos componentes que influenciam o resultado (para reproduzir uma conversão)."""
    import numpy
    import rawpy

    from .metadata import versao_exiftool
    from .validator import versao_libpng

    try:
        exiftool = versao_exiftool()
    except FalhaMetadados as e:
        exiftool = f"indisponível ({e.detalhe})"
    return {
        "AeroRAW Converter": __version__,
        "Python": platform.python_version(),
        "rawpy": rawpy.__version__,
        "LibRaw": rawpy.libraw_version if isinstance(rawpy.libraw_version, str)
        else ".".join(map(str, rawpy.libraw_version)),
        "NumPy": numpy.__version__,
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "Decodificador de verificação": versao_libpng(),
        "ExifTool": exiftool,
        "Sistema": _sistema(),
    }


# ---------------------------------------------------------------------------------------------
# Montagem
# ---------------------------------------------------------------------------------------------
def _valor(v: Any) -> Any:
    """Converte para tipos JSON: enums de texto pelo valor, os demais pelo nome (rawpy: "Off"), tuplas em listas."""
    if isinstance(v, Enum):
        return v.value if isinstance(v.value, str) else v.name
    if isinstance(v, (tuple, list)):
        return [_valor(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _valor(x) for k, x in v.items()}
    return v


def _modo(opcoes: OpcoesRevelacao) -> str:
    for modo in (Modo.FIDELIDADE, Modo.COMPATIBILIDADE):
        if opcoes == opcoes_do_modo(modo):
            return modo.value
    return Modo.PERSONALIZADO.value


def _opcoes_revelacao(o: OpcoesRevelacao) -> dict[str, Any]:
    return {
        "modo": _modo(o),
        "algoritmo": o.algoritmo,
        "balanco": o.balanco.value,
        "espaco_cor": o.espaco.name,
        "altas_luzes": o.altas_luzes.value,
        "area": o.area.value,
        "ignorar_limite_memoria": o.ignorar_limite_memoria,
    }


def _opcoes_gravacao(o: OpcoesGravacao) -> dict[str, Any]:
    return {
        "pasta_destino": o.pasta_destino,
        "compressao": o.compressao,
        "filtro": o.filtro.value,
        "metadados": o.metadados,
        "remover_dados_pessoais": o.remover_dados_pessoais,
        "duplicados": o.duplicados.value,
    }


def montar_relatorio(r: "ResultadoConversao") -> dict[str, Any]:
    """Relatório de uma conversão APROVADA (o PNG só é publicado se tudo foi conferido)."""
    from .pipeline import _PARAMETROS_FIXOS

    i, v, m = r.info, r.verificacao, r.metadados_cr2
    camera = None
    if m is not None:
        camera = {
            "fabricante": m.fabricante, "modelo": m.modelo, "lente": m.lente,
            "data_hora_original": m.data_hora_original, "fuso": m.fuso,
            "iso": m.iso, "tempo_exposicao_s": m.tempo_exposicao, "abertura_f": m.abertura,
            "distancia_focal_mm": m.distancia_focal, "orientacao_exif": m.orientacao_exif,
            "tem_gps": m.tem_gps,
        }
    return {
        "versao_formato": VERSAO_FORMATO,
        "resultado": "aprovado",
        "data_hora": r.inicio,
        "original": {
            "caminho": r.caminho_cr2,
            "tamanho_bytes": r.tamanho_cr2,
            "sha256": r.sha256_cr2,
            "inalterado": True,
        },
        "camera": camera,
        "png": {
            "caminho": r.caminho_png,
            "nome_alterado": r.nome_alterado,
            "tamanho_bytes": r.tamanho_png,
            "largura": i.largura,
            "altura": i.altura,
            "bits_por_canal": 16,
            "canais": 3,
            "perfil_icc": i.espaco.value.arquivo_icc,
            "sha256_pixels": r.sha256_pixels,
            "chunks": list(v.chunks),
            "quantidade_idat": v.quantidade_idat,
            "tamanho_exif_bytes": r.tamanho_exif,
        },
        "opcoes": {
            "revelacao": _opcoes_revelacao(r.opcoes_revelacao) if r.opcoes_revelacao else None,
            "gravacao": _opcoes_gravacao(r.opcoes_gravacao),
        },
        "revelacao": {
            "tipo_raw": i.tipo.value,
            "algoritmo": i.algoritmo,
            "balanco": i.balanco.value,
            "multiplicadores_balanco": _valor(i.multiplicadores_balanco),
            "espaco_cor": i.espaco.nome,
            "altas_luzes": i.altas_luzes.value,
            "niveis_preto": list(i.niveis_preto),
            "nivel_branco": {
                "valor": i.nivel_branco.valor,
                "origem": i.nivel_branco.origem.value,
                "tabela_libraw": i.nivel_branco.tabela,
                "cortes_por_canal": list(i.nivel_branco.cortes_por_canal),
            },
            "recorte": {"x": i.recorte.x, "y": i.recorte.y, "largura": i.recorte.largura,
                        "altura": i.recorte.altura, "origem": i.recorte.origem.value},
            "rotacao_libraw": i.rotacao_libraw,
            "estatisticas": {
                "pixels": i.estatisticas.pixels,
                "fracao_com_canal_no_maximo": i.estatisticas.fracao_canal_no_maximo,
                "fracao_com_canal_em_zero": i.estatisticas.fracao_canal_em_zero,
                "niveis_distintos_por_canal": list(i.estatisticas.niveis_distintos_por_canal),
            },
            # Evidência de que não há ajuste automático: os parâmetros que nunca mudam
            "parametros_fixos_libraw": {k: _valor(x) for k, x in _PARAMETROS_FIXOS.items()},
        },
        "verificacao": [
            {"item": it.nome, "aprovado": it.aprovado, "evidencia": it.evidencia} for it in r.itens
        ],
        "metadados_lidos_do_png": dict(r.metadados_png),
        "desempenho": {
            "tempos_s": {k: round(t, 3) for k, t in r.tempos.items()},
            "memoria_pico_bytes": r.memoria_pico,
            "memoria_estimada_bytes": i.memoria_estimada,
        },
        "ambiente": dict(r.ambiente),
        "avisos": list(i.avisos),
    }


def relatorio_de_falha(
    caminho_cr2: str,
    erro: ErroAeroRAW,
    opcoes_revelacao: OpcoesRevelacao | None = None,
    opcoes_gravacao: OpcoesGravacao | None = None,
    data_hora: str | None = None,
) -> dict[str, Any]:
    """Relatório de uma conversão que NÃO publicou PNG (falha, arquivo pulado ou cancelamento)."""
    if isinstance(erro, DestinoExistente):
        resultado = "pulado"
    elif isinstance(erro, ConversaoCancelada):
        resultado = "cancelado"
    else:
        resultado = "falha"
    original: dict[str, Any] = {"caminho": os.path.abspath(caminho_cr2)}
    try:
        original["tamanho_bytes"] = os.path.getsize(caminho_cr2)
        original["sha256"] = sha256_arquivo(caminho_cr2)
    except (OSError, ErroAeroRAW):
        pass  # arquivo ausente ou ilegível: o próprio erro já diz isso
    return {
        "versao_formato": VERSAO_FORMATO,
        "resultado": resultado,
        "data_hora": data_hora or datetime.now().astimezone().isoformat(timespec="seconds"),
        "original": original,
        "erro": erro.para_dict(),
        "opcoes": {
            "revelacao": _opcoes_revelacao(opcoes_revelacao or OpcoesRevelacao()),
            "gravacao": _opcoes_gravacao(opcoes_gravacao or OpcoesGravacao()),
        },
        "ambiente": dict(versoes_ambiente()),
    }


# ---------------------------------------------------------------------------------------------
# Resumo para a interface (lista de conferência)
# ---------------------------------------------------------------------------------------------
def resumo_verificacao(rel: dict[str, Any]) -> list[tuple[str, str, bool | None]]:
    """(rótulo, situação, ok) DERIVADOS dos itens medidos; item ausente ou reprovado nunca vira "ok"."""
    itens = {i["item"]: i["aprovado"] for i in rel.get("verificacao", [])}
    png = rel.get("png", {})
    gravacao = rel.get("opcoes", {}).get("gravacao", {})

    def linha(rotulo: str, nomes: tuple[str, ...], texto: str) -> tuple[str, str, bool]:
        ok = all(itens.get(n) is True for n in nomes)
        return rotulo, texto if ok else "NÃO verificado", ok

    pixels = ("Pixels idênticos à revelação", "Decodificação independente")
    linhas: list[tuple[str, str, bool | None]] = [
        linha("Profundidade de cor", ("16 bits por canal, 3 canais",), "16 bits por canal, RGB"),
        linha("Resolução", ("Resolução",), f"preservada ({png.get('largura')} × {png.get('altura')})"),
        linha("Compressão", pixels, f"sem perdas (nível {gravacao.get('compressao')})"),
        linha("Integridade dos pixels exportados", pixels, "verificada"),
        linha("Arquivo RAW original", ("Original CR2 inalterado",), "intacto"),
        linha("Perfil de cor", ("Perfil ICC",), f"incorporado ({png.get('perfil_icc')})"),
    ]
    if "Bloco EXIF" in itens and itens["Bloco EXIF"] is None:
        linhas.append(("Metadados", "não gravados (opção do usuário)", None))
    elif gravacao.get("remover_dados_pessoais"):
        linhas.append(linha("Metadados", ("Bloco EXIF", "Metadados lidos de volta", "Dados pessoais removidos"),
                            "preservados, sem dados pessoais"))
    else:
        linhas.append(linha("Metadados", ("Bloco EXIF", "Metadados lidos de volta"),
                            "preservados quando compatíveis"))
    return linhas


# ---------------------------------------------------------------------------------------------
# Texto legível
# ---------------------------------------------------------------------------------------------
_RESULTADOS = {"aprovado": "APROVADA", "falha": "FALHOU", "pulado": "PULADA (o PNG já existia)",
               "cancelado": "CANCELADA"}


def _mb(n: int | None) -> str:
    return "—" if n is None else f"{n / 2**20:.1f} MB"


def _tempo_exposicao(s: float | None) -> str:
    if s is None:
        return "—"
    return f"1/{round(1 / s)} s" if 0 < s < 0.5 else f"{s:g} s"


def texto_relatorio(rel: dict[str, Any]) -> str:
    linhas: list[str] = []
    add = linhas.append
    add("RELATÓRIO TÉCNICO — AeroRAW Converter")
    add(f"Conversão {_RESULTADOS.get(rel['resultado'], rel['resultado'])} em {rel['data_hora']}")
    add("")
    o = rel["original"]
    add("ORIGINAL")
    add(f"  Arquivo: {o['caminho']}")
    if "tamanho_bytes" in o:
        add(f"  Tamanho: {_mb(o['tamanho_bytes'])} | SHA-256: {o.get('sha256', '—')}")
    if rel["resultado"] == "aprovado":
        add("  Não foi modificado: SHA-256 idêntico antes e depois da conversão.")

    if rel["resultado"] != "aprovado":
        e = rel["erro"]
        add("")
        add("MOTIVO")
        add(f"  {e['mensagem']}")
        add(f"  Código: {e['codigo']} | Detalhe técnico: {e['detalhe'] or '—'}")
        add("  Nenhum PNG foi publicado; o arquivo temporário, se havia, foi apagado.")
    else:
        c = rel.get("camera")
        if c:
            add("")
            add("CÂMERA")
            fabricante, modelo = c["fabricante"] or "", c["modelo"] or ""
            nome = modelo if modelo.startswith(fabricante) else f"{fabricante} {modelo}".strip()  # "Canon Canon EOS…"
            add(f"  {nome or '—'}" + (f" | {c['lente']}" if c["lente"] else ""))
            captura = [f"Data e hora: {c['data_hora_original'] or '—'}"]
            if c["iso"] is not None:
                captura.append(f"ISO {c['iso']:g}")
            if c["tempo_exposicao_s"] is not None:
                captura.append(_tempo_exposicao(c["tempo_exposicao_s"]))
            if c["abertura_f"] is not None:
                captura.append(f"f/{c['abertura_f']:g}")
            if c["distancia_focal_mm"] is not None:
                captura.append(f"{c['distancia_focal_mm']:g} mm")
            add("  " + " | ".join(captura))
        p = rel["png"]
        add("")
        add("PNG GERADO")
        add(f"  Arquivo: {p['caminho']}" + ("  (nome alterado: já existia um arquivo com o nome original)"
                                             if p["nome_alterado"] else ""))
        add(f"  {p['largura']} x {p['altura']} pixels | RGB {p['bits_por_canal']} bits por canal | "
            f"{_mb(p['tamanho_bytes'])} | perfil {p['perfil_icc']}")
        add(f"  SHA-256 dos pixels: {p['sha256_pixels']}")
        exif = p["tamanho_exif_bytes"]
        sem_pessoais = (rel.get("opcoes", {}).get("gravacao") or {}).get("remover_dados_pessoais")
        if not exif:
            add("  Metadados EXIF: não gravados (opção do usuário)")
        elif sem_pessoais:
            add(f"  Metadados EXIF: {exif} bytes, sem dados pessoais (autor, dono, números de série, GPS "
                "e notas do fabricante removidos)")
        else:
            add(f"  Metadados EXIF: {exif} bytes")

        rv = rel["revelacao"]
        add("")
        add("REVELAÇÃO APLICADA")
        orv = rel["opcoes"]["revelacao"] or {}
        add(f"  Modo: {orv.get('modo', '—')} | Espaço de cor: {rv['espaco_cor']} | "
            f"Demosaicing: {rv['algoritmo'] or 'não se aplica (sRAW/mRAW já demosaicado pela câmera)'}")
        mult = rv["multiplicadores_balanco"]
        add(f"  Balanço de branco: {rv['balanco']}" + (f" (multiplicadores {', '.join(f'{x:g}' for x in mult)})"
                                                       if mult else ""))
        nb = rv["nivel_branco"]
        add(f"  Níveis de preto: {', '.join(map(str, rv['niveis_preto']))} | Nível de branco: {nb['valor']} "
            f"({nb['origem']}; tabela da LibRaw {nb['tabela_libraw']})")
        add(f"  Altas luzes: {rv['altas_luzes']} | Recorte: {rv['recorte']['largura']} x {rv['recorte']['altura']} "
            f"em ({rv['recorte']['x']}, {rv['recorte']['y']}), {rv['recorte']['origem']}")
        add("  Sem ajustes automáticos: brilho, nitidez, redução de ruído, saturação e redimensionamento "
            "desligados (parâmetros fixos no relatório JSON).")
        e = rv["estatisticas"]
        add(f"  Pixels com algum canal no máximo: {e['fracao_com_canal_no_maximo']:.4%} | "
            f"em zero: {e['fracao_com_canal_em_zero']:.4%}")

        add("")
        add("VERIFICAÇÕES (feitas antes de o PNG receber o nome final)")
        for it in rel["verificacao"]:
            marca = {True: "[OK]", False: "[FALHOU]", None: "[N/A]"}[it["aprovado"]]
            add(f"  {marca} {it['item']}: {it['evidencia']}")

        d = rel["desempenho"]
        t = d["tempos_s"]
        add("")
        add("DESEMPENHO")
        add("  " + " | ".join(f"{k} {x:.2f} s" for k, x in t.items())
            + f" | memória de pico {_mb(d['memoria_pico_bytes'])}")
        if rel["avisos"]:
            add("")
            add("AVISOS")
            for a in rel["avisos"]:
                add(f"  - {a}")

    add("")
    add("AMBIENTE")
    for k, x in rel["ambiente"].items():
        add(f"  {k}: {x}")
    return "\n".join(linhas) + "\n"


# ---------------------------------------------------------------------------------------------
# Gravação (histórico local)
# ---------------------------------------------------------------------------------------------
def pasta_relatorios() -> Path:
    return pasta_dados() / "relatorios"


def salvar_relatorio(rel: dict[str, Any], pasta: str | os.PathLike[str] | None = None) -> Path:
    """Grava o JSON de forma atômica, sem sobrescrever (nome repetido recebe " (1)")."""
    destino = Path(pasta) if pasta else pasta_relatorios()
    preparar_pasta(destino)
    try:
        momento = datetime.fromisoformat(rel["data_hora"])
    except (KeyError, ValueError):
        momento = datetime.now()
    nome = f"{momento:%Y%m%d-%H%M%S}_{Path(rel['original']['caminho']).stem}.json"
    dados = json.dumps(rel, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")

    def escrever(arquivo: BinaryIO) -> None:
        arquivo.write(dados)

    def verificar(parcial: Path) -> None:
        if json.loads(parcial.read_bytes().decode("utf-8")) != json.loads(dados.decode("utf-8")):
            raise FalhaGravacao(detalhe=f"relatório gravado difere do gerado: {parcial}")

    return gravar_atomicamente(destino / nome, escrever, verificar, PoliticaDuplicados.RENOMEAR)
