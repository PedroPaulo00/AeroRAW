"""Fuzzing de CR2 danificados (Etapa 9): o AeroRAW nunca pode travar, cair ou deixar restos.

Gera, de forma REPRODUZÍVEL (semente fixa), cópias danificadas de CR2 reais e passa cada uma pelos
três caminhos do programa, cada um no processo de trabalho, como a interface faz:
- lista (``jobs.previa.itens_da_lista``: cabeçalho, metadados e miniatura);
- triagem (``jobs.triagem.analisar_fotos``: prévia JPEG da câmera e modelos de rosto, Etapa 12);
- conversão completa (``jobs.tasks.converter_arquivo``).

Garantias conferidas em CADA caso (qualquer violação é registrada):
- o processo principal nunca recebe uma exceção que não seja um erro tipado do AeroRAW;
- nenhum ``.partial`` fica no destino;
- o arquivo de entrada não é alterado (SHA-256 antes = depois);
- no fim, nenhum ExifTool (nem o perl.exe dele) continua rodando.
Quedas e travamentos da LibRaw são aceitos SÓ porque ficam isolados no processo de trabalho e viram
erros tipados (``falha_processo_trabalho``, ``tempo_esgotado``) — são contados à parte, para avaliação.
Também vão para análise as ``falha_verificacao``: um CR2 que a LibRaw revelou, mas cujo PNG foi
recusado, pode ser um defeito da conferência (foi assim que a campanha da Etapa 9 achou a recusa de
toda foto com a data de captura inválida — câmera com o relógio nunca ajustado).

Os arquivos danificados ficam numa pasta temporária e são apagados depois de cada caso (ou mantidos
com ``--manter-falhas`` quando algo merece análise). Os originais são só lidos.

Uso:
    python -X utf8 tools/fuzz_cr2.py --saida PASTA_TEMP [--quantidade 100] [--semente 9]
                                     [--base tests/corpus/EOS_350D__IMG_1707.CR2 ...]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import struct
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

from aeroraw.config.modes import OpcoesGravacao  # noqa: E402
from aeroraw.core.errors import ErroAeroRAW  # noqa: E402
from aeroraw.jobs.previa import itens_da_lista  # noqa: E402
from aeroraw.jobs.tasks import converter_arquivo  # noqa: E402
from aeroraw.jobs.triagem import analisar_fotos  # noqa: E402
from aeroraw.jobs.worker import ProcessoTrabalho  # noqa: E402

BASES_PADRAO = ("EOS_350D__IMG_1707.CR2", "EOS_80D__IMG_0096.CR2", "EOS_5D_Mark_III__5G4A9396.CR2")
LIMITE_LISTA_S = 60.0
LIMITE_TRIAGEM_S = 60.0
LIMITE_CONVERSAO_S = 180.0

# Valores "interessantes" para campos de 32 bits de um diretório TIFF
_VALORES_32 = (0, 1, 2, 0x7F, 0xFF, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF)


# --------------------------------------------------------------------------- estrutura TIFF
def entradas_tiff(dados: bytes) -> list[int]:
    """Posições (no arquivo) das entradas de 12 bytes dos diretórios TIFF: IFDs da cadeia, o IFD do
    RAW (CR2), o EXIF e as notas do fabricante (a LibRaw interpreta todos)."""
    if len(dados) < 16 or dados[:4] != b"II*\x00":
        return []
    posicoes: list[int] = []
    pendentes = [struct.unpack_from("<I", dados, 4)[0], struct.unpack_from("<I", dados, 12)[0]]
    vistos: set[int] = set()
    while pendentes and len(vistos) < 32:
        pos = pendentes.pop()
        if pos in vistos or not 8 <= pos <= len(dados) - 2:
            continue
        vistos.add(pos)
        n = struct.unpack_from("<H", dados, pos)[0]
        if n == 0 or pos + 2 + 12 * n + 4 > len(dados):
            continue
        for i in range(n):
            e = pos + 2 + 12 * i
            posicoes.append(e)
            tag, tipo, _contagem, valor = struct.unpack_from("<HHII", dados, e)
            if tag in (0x8769, 0x927C, 0x8825):  # EXIF, MakerNote (Canon: um IFD), GPS
                pendentes.append(valor)
        pendentes.append(struct.unpack_from("<I", dados, pos + 2 + 12 * n)[0])
    return posicoes


def regiao_raw(dados: bytes) -> tuple[int, int] | None:
    """(início, fim) do bloco RAW, pelo IFD do RAW do cabeçalho CR2."""
    try:
        pos = struct.unpack_from("<I", dados, 12)[0]
        n = struct.unpack_from("<H", dados, pos)[0]
        valores = {}
        for i in range(n):
            tag, _tipo, _cont, valor = struct.unpack_from("<HHII", dados, pos + 2 + 12 * i)
            valores[tag] = valor
        inicio, tamanho = valores[0x0111], valores[0x0117]
        if 0 < inicio < inicio + tamanho <= len(dados):
            return inicio, inicio + tamanho
    except (struct.error, KeyError):
        pass
    return None


# --------------------------------------------------------------------------- danos
def _truncar(dados: bytes, rng: random.Random) -> tuple[str, bytes]:
    fracoes = (0.0, 0.001, 0.01, 0.1, 0.5, 0.9, 0.99, 0.999)
    corte = rng.choice([1, 8, 15, 16, 17, 100, 1000, 4096] + [int(len(dados) * f) for f in fracoes]
                       + [rng.randrange(len(dados))])
    corte = max(0, min(corte, len(dados) - 1))
    return f"truncado_em_{corte}", dados[:corte]


def _trocar_bytes(dados: bytes, rng: random.Random, regiao: str) -> tuple[str, bytes]:
    b = bytearray(dados)
    if regiao == "cabecalho":
        ini, fim = 0, min(len(b), 65536)
    elif regiao == "raw" and (r := regiao_raw(dados)):
        ini, fim = r
    else:
        ini, fim = 0, len(b)
    quantos = rng.choice((1, 2, 8, 64, 512))
    for _ in range(quantos):
        b[rng.randrange(ini, fim)] = rng.randrange(256)
    return f"{quantos}_bytes_trocados_{regiao}", bytes(b)


def _zerar_ou_preencher(dados: bytes, rng: random.Random) -> tuple[str, bytes]:
    b = bytearray(dados)
    tamanho = rng.choice((16, 256, 4096, 65536))
    ini = rng.randrange(max(1, len(b) - tamanho))
    valor = rng.choice((0x00, 0xFF))
    b[ini:ini + tamanho] = bytes([valor]) * len(b[ini:ini + tamanho])
    return f"bloco_{tamanho}_{valor:02x}_em_{ini}", bytes(b)


def _diretorio(dados: bytes, rng: random.Random) -> tuple[str, bytes]:
    posicoes = entradas_tiff(dados)
    if not posicoes:
        return _trocar_bytes(dados, rng, "cabecalho")
    b = bytearray(dados)
    e = rng.choice(posicoes)
    tag = struct.unpack_from("<H", b, e)[0]
    campo = rng.choice(("tipo", "contagem", "valor"))
    if campo == "tipo":
        struct.pack_into("<H", b, e + 2, rng.choice((0, 1, 2, 3, 4, 5, 7, 12, 13, 99, 0xFFFF)))
    elif campo == "contagem":
        struct.pack_into("<I", b, e + 4, rng.choice(_VALORES_32 + (len(dados), rng.randrange(1 << 32))))
    else:
        struct.pack_into("<I", b, e + 8, rng.choice(_VALORES_32 + (len(dados) - 1, len(dados), e,
                                                                    rng.randrange(1 << 32))))
    return f"ifd_tag_{tag:04x}_{campo}", bytes(b)


def _ciclo_de_ifd(dados: bytes, rng: random.Random) -> tuple[str, bytes]:
    """O ponteiro para o próximo IFD aponta para o próprio IFD (ou para o anterior)."""
    b = bytearray(dados)
    pos = struct.unpack_from("<I", b, 4)[0]
    n = struct.unpack_from("<H", b, pos)[0]
    struct.pack_into("<I", b, pos + 2 + 12 * n, rng.choice((pos, 8, 4)))
    return "ifd_em_ciclo", bytes(b)


def _inserir_ou_remover(dados: bytes, rng: random.Random) -> tuple[str, bytes]:
    """Desloca tudo o que vem depois (os endereços internos passam a apontar para o lugar errado)."""
    pos = rng.randrange(16, len(dados))
    if rng.random() < 0.5:
        return f"inseridos_bytes_em_{pos}", dados[:pos] + bytes(rng.randrange(256) for _ in range(37)) + dados[pos:]
    return f"removidos_bytes_em_{pos}", dados[:pos] + dados[pos + 37:]


def danificar(dados: bytes, rng: random.Random) -> tuple[str, bytes]:
    tipo = rng.choices(
        ("truncar", "cabecalho", "raw", "qualquer", "bloco", "diretorio", "ciclo", "deslocar"),
        weights=(3, 3, 3, 1, 2, 5, 1, 2))[0]
    if tipo == "truncar":
        return _truncar(dados, rng)
    if tipo in ("cabecalho", "raw", "qualquer"):
        return _trocar_bytes(dados, rng, tipo)
    if tipo == "bloco":
        return _zerar_ou_preencher(dados, rng)
    if tipo == "diretorio":
        return _diretorio(dados, rng)
    if tipo == "ciclo":
        return _ciclo_de_ifd(dados, rng)
    return _inserir_ou_remover(dados, rng)


def casos_especiais(dados_cr2: bytes) -> list[tuple[str, bytes]]:
    """Arquivos que nem são CR2 (ou quase): devem ser recusados com mensagem clara."""
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + bytes(17))
    return [
        ("vazio", b""),
        ("um_byte", b"I"),
        ("so_cabecalho_16_bytes", dados_cr2[:16]),
        ("png_renomeado", png),
        ("jpeg_renomeado", b"\xff\xd8\xff\xe0" + bytes(200) + b"\xff\xd9"),
        ("texto", "não é um CR2 ção 日本\n".encode("utf-8") * 50),
        ("tiff_big_endian", b"MM\x00*" + dados_cr2[4:]),
        ("cr2_versao_3", dados_cr2[:10] + b"\x03" + dados_cr2[11:]),
        ("cabecalho_e_lixo", dados_cr2[:16] + bytes(random.Random(1).randrange(256) for _ in range(100000))),
        ("cr2_duas_vezes", dados_cr2 + dados_cr2),
    ]


# --------------------------------------------------------------------------- execução
@dataclass
class Caso:
    numero: int
    base: str
    dano: str
    tamanho: int
    lista: str = ""
    triagem: str = ""
    conversao: str = ""
    tempo_lista_s: float = 0.0
    tempo_triagem_s: float = 0.0
    tempo_conversao_s: float = 0.0
    violacoes: list[str] = field(default_factory=list)


def _resultado(trabalho: ProcessoTrabalho, funcao, *args, tempo_limite: float) -> tuple[str, float]:
    inicio = time.monotonic()
    try:
        r = trabalho.executar(funcao, *args, tempo_limite=tempo_limite)
    except ErroAeroRAW as e:
        return e.codigo, time.monotonic() - inicio
    if funcao is itens_da_lista:
        _item, erro = r[0]
        return ("lido" if erro is None else erro["codigo"]), time.monotonic() - inicio
    if funcao is analisar_fotos:
        _medidas, erro = r[0]
        return ("analisado" if erro is None else erro["codigo"]), time.monotonic() - inicio
    return "convertido", time.monotonic() - inicio


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# Resultados que pedem análise humana (não são violações por si: ver o topo do módulo)
_ANALISAR = ("falha_inesperada", "tempo_esgotado", "falha_processo_trabalho", "falha_verificacao")


def _orfaos(desde: float) -> list[str]:
    """ExifTool (ou o perl.exe dele) nascido depois de ``desde`` (``time.time()``) e ainda vivo."""
    import psutil

    pasta = str(RAIZ / "vendor" / "exiftool").lower()
    achados = []
    for p in psutil.process_iter(["name", "exe", "create_time"]):
        try:
            if (p.info["exe"] or "").lower().startswith(pasta) and (p.info["create_time"] or 0) >= desde:
                achados.append(f"{p.info['name']} (pid {p.pid})")
        except psutil.Error:
            pass
    return achados


def rodar_caso(trabalho: ProcessoTrabalho, caso: Caso, arquivo: Path, destino: Path) -> None:
    antes = _sha(arquivo)
    try:
        caso.lista, caso.tempo_lista_s = _resultado(trabalho, itens_da_lista, [str(arquivo)], 30.0,
                                                    tempo_limite=LIMITE_LISTA_S)
        caso.triagem, caso.tempo_triagem_s = _resultado(trabalho, analisar_fotos, [str(arquivo)],
                                                        tempo_limite=LIMITE_TRIAGEM_S)
        caso.conversao, caso.tempo_conversao_s = _resultado(
            trabalho, converter_arquivo, str(arquivo), None, OpcoesGravacao(pasta_destino=str(destino), compressao=1),
            tempo_limite=LIMITE_CONVERSAO_S)
    except Exception as e:  # nunca deveria acontecer: só erros tipados chegam ao principal
        caso.violacoes.append(f"exceção não tipada no processo principal: {type(e).__name__}: {e}")
    restos = [p.name for p in destino.glob("*.partial")]
    if restos:
        caso.violacoes.append(f"parciais deixados: {restos}")
    if _sha(arquivo) != antes:
        caso.violacoes.append("arquivo de entrada alterado")
    for png in destino.glob("*.png"):
        png.unlink()


def executar(bases: list[Path], quantidade: int, semente: int, saida: Path, manter_falhas: bool = False,
             especiais: bool = True, ao_terminar_caso=None) -> dict:
    rng = random.Random(semente)
    casos_dir, destino = saida / "casos", saida / "destino"
    casos_dir.mkdir(parents=True, exist_ok=True)
    destino.mkdir(parents=True, exist_ok=True)
    resultados: list[Caso] = []
    inicio, relogio_inicio = time.monotonic(), time.time()
    numero = 0
    with ProcessoTrabalho() as trabalho:
        for base in bases:
            dados = base.read_bytes()
            lote = casos_especiais(dados) if especiais and base == bases[0] else []
            lote += [danificar(dados, rng) for _ in range(quantidade)]
            for dano, conteudo in lote:
                numero += 1
                arquivo = casos_dir / f"{numero:04}.CR2"
                arquivo.write_bytes(conteudo)
                caso = Caso(numero, base.name, dano, len(conteudo))
                rodar_caso(trabalho, caso, arquivo, destino)
                resultados.append(caso)
                if ao_terminar_caso:
                    ao_terminar_caso(caso)
                ruim = (caso.violacoes or caso.conversao in _ANALISAR or caso.lista in _ANALISAR
                        or caso.triagem in _ANALISAR)
                if not (manter_falhas and ruim):
                    arquivo.unlink()
    time.sleep(1.0)  # dá tempo de o Windows terminar o que foi encerrado
    orfaos = _orfaos(desde=relogio_inicio - 1.0)

    def contar(campo: str) -> dict[str, int]:
        contagem: dict[str, int] = {}
        for c in resultados:
            contagem[getattr(c, campo)] = contagem.get(getattr(c, campo), 0) + 1
        return dict(sorted(contagem.items(), key=lambda kv: -kv[1]))

    return {
        "semente": semente,
        "bases": [b.name for b in bases],
        "casos": len(resultados),
        "tempo_total_s": round(time.monotonic() - inicio, 1),
        "lista": contar("lista"),
        "triagem": contar("triagem"),
        "conversao": contar("conversao"),
        "maior_tempo_lista_s": round(max((c.tempo_lista_s for c in resultados), default=0), 2),
        "maior_tempo_triagem_s": round(max((c.tempo_triagem_s for c in resultados), default=0), 2),
        "maior_tempo_conversao_s": round(max((c.tempo_conversao_s for c in resultados), default=0), 2),
        "violacoes": [asdict(c) for c in resultados if c.violacoes],
        "para_analisar": [asdict(c) for c in resultados
                          if c.conversao in _ANALISAR or c.lista in _ANALISAR or c.triagem in _ANALISAR],
        "exiftool_orfaos": orfaos,
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--saida", required=True, help="pasta temporária (os casos são apagados)")
    ap.add_argument("--quantidade", type=int, default=100, help="casos danificados por arquivo base")
    ap.add_argument("--semente", type=int, default=9)
    ap.add_argument("--base", action="append", help="CR2 de origem (padrão: 3 do acervo)")
    ap.add_argument("--manter-falhas", action="store_true", help="guarda os casos que merecem análise")
    args = ap.parse_args(argv)
    bases = [Path(b) for b in args.base] if args.base else [RAIZ / "tests" / "corpus" / n for n in BASES_PADRAO]
    faltando = [str(b) for b in bases if not b.is_file()]
    if faltando:
        print(f"Arquivos base ausentes: {faltando} (rode tools/baixar_corpus.py)")
        return 1
    saida = Path(args.saida)

    def mostrar(c: Caso) -> None:
        marca = " VIOLAÇÃO: " + "; ".join(c.violacoes) if c.violacoes else ""
        print(f"{c.numero:4} {c.base[:22]:22} {c.dano[:34]:34} lista={c.lista:24} triagem={c.triagem:22} "
              f"conversão={c.conversao:24} "
              f"{c.tempo_conversao_s:5.1f} s{marca}", flush=True)

    resumo = executar(bases, args.quantidade, args.semente, saida, args.manter_falhas, ao_terminar_caso=mostrar)
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    if not args.manter_falhas:
        shutil.rmtree(saida / "destino", ignore_errors=True)
    return 1 if resumo["violacoes"] or resumo["exiftool_orfaos"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
