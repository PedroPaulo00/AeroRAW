"""Protótipo de codificador PNG RGB 16 bits (NumPy + zlib da biblioteca padrão).

Por que um codificador próprio?
- Pillow não grava RGB 16 bits (reduziria para 8 bits).
- OpenCV grava 16 bits, mas não grava iCCP/eXIf e exige uma cópia BGR inteira
  da imagem + o arquivo comprimido inteiro em memória.
- Aqui codificamos em faixas ("strips") e enviamos ao zlib em fluxo contínuo:
  a memória extra fica limitada a poucos MB, independentemente da resolução.

Formato: PNG armazena amostras de 16 bits em big-endian; cada linha recebe um
byte de filtro (0=None,1=Sub,2=Up,3=Average,4=Paeth) calculado sobre BYTES,
com bpp=6 (3 canais x 2 bytes).
"""
import struct
import zlib

import numpy as np

PNG_SIG = b"\x89PNG\r\n\x1a\n"
BPP = 6  # bytes por pixel: RGB 16 bits


def chunk(tipo: bytes, dados: bytes) -> bytes:
    """Monta um chunk PNG: comprimento, tipo, dados e CRC-32 de tipo+dados."""
    return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)


def _filtrar_faixa(cur: np.ndarray, prev: np.ndarray, modo: str) -> np.ndarray:
    """Aplica o filtro PNG a uma faixa de linhas (uint8, shape n x rowbytes).

    'prev' é a faixa deslocada uma linha para cima (a linha anterior de cada linha).
    Retorna array n x (1+rowbytes) com o byte de filtro na coluna 0.
    """
    n, rb = cur.shape
    out = np.empty((n, rb + 1), dtype=np.uint8)
    if modo == "none":
        out[:, 0] = 0
        out[:, 1:] = cur
        return out
    a = np.zeros_like(cur); a[:, BPP:] = cur[:, :-BPP]          # vizinho à esquerda
    b = prev                                                     # vizinho acima
    if modo == "up":
        out[:, 0] = 2
        np.subtract(cur, b, out=out[:, 1:])  # aritmética módulo 256 (uint8)
        return out
    c = np.zeros_like(cur); c[:, BPP:] = prev[:, :-BPP]          # acima-à-esquerda
    ai, bi, ci = a.astype(np.int16), b.astype(np.int16), c.astype(np.int16)
    # Preditor de Paeth vetorizado (RFC 2083 / especificação PNG, seção 9.4)
    pa = np.abs(bi - ci); pb = np.abs(ai - ci); pc = np.abs(ai + bi - 2 * ci)
    pred = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c)).astype(np.uint8)
    paeth = cur - pred
    if modo == "paeth":
        out[:, 0] = 4; out[:, 1:] = paeth
        return out
    # Adaptativo: para cada linha escolhe o filtro de menor soma de |valor com sinal|
    cand = [cur, cur - a, cur - b, cur - ((ai + bi) >> 1).astype(np.uint8), paeth]
    custos = np.stack([np.abs(x.view(np.int8).astype(np.int16)).sum(axis=1, dtype=np.int64) for x in cand])
    escolha = custos.argmin(axis=0)
    out[:, 0] = escolha
    for f in range(5):
        m = escolha == f
        if m.any():
            out[m, 1:] = cand[f][m]
    return out


def escrever_png16(caminho, rgb: np.ndarray, nivel: int = 6, filtro: str = "adaptive",
                   chunks_extras: list[bytes] = (), linhas_por_faixa: int = 32) -> None:
    """Grava 'rgb' (uint16, H x W x 3) como PNG RGB 16 bits sem perdas."""
    assert rgb.dtype == np.uint16 and rgb.ndim == 3 and rgb.shape[2] == 3
    h, w, _ = rgb.shape
    rb = w * BPP
    comp = zlib.compressobj(nivel, zlib.DEFLATED, 15, 9)
    with open(caminho, "wb") as f:
        f.write(PNG_SIG)
        # IHDR: largura, altura, profundidade=16, tipo de cor=2 (RGB), compressão, filtro, entrelaçamento
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0)))
        for c in chunks_extras:
            f.write(c)
        anterior = np.zeros((1, rb), dtype=np.uint8)
        pendente = []

        def despejar(dados: bytes):
            if dados:
                pendente.append(dados)
            if sum(map(len, pendente)) >= (1 << 20) or dados is None:
                blob = b"".join(pendente); pendente.clear()
                if blob:
                    f.write(chunk(b"IDAT", blob))

        for y0 in range(0, h, linhas_por_faixa):
            faixa = rgb[y0:y0 + linhas_por_faixa]
            # Conversão para big-endian somente desta faixa (cópia pequena)
            cur = faixa.astype(">u2", copy=True).view(np.uint8).reshape(faixa.shape[0], rb)
            prev = np.concatenate([anterior, cur[:-1]], axis=0)
            despejar(comp.compress(_filtrar_faixa(cur, prev, filtro).tobytes()))
            anterior = cur[-1:].copy()
        pendente.append(comp.flush())
        blob = b"".join(pendente)
        f.write(chunk(b"IDAT", blob))
        f.write(chunk(b"IEND", b""))


def ler_chunks(caminho) -> list[tuple[bytes, bytes]]:
    """Lista (tipo, dados) dos chunks de um PNG, verificando o CRC de cada um."""
    with open(caminho, "rb") as f:
        assert f.read(8) == PNG_SIG, "assinatura PNG inválida"
        res = []
        while True:
            cab = f.read(8)
            if len(cab) < 8:
                break
            n, tipo = struct.unpack(">I4s", cab)
            dados = f.read(n)
            crc = struct.unpack(">I", f.read(4))[0]
            assert crc == zlib.crc32(tipo + dados) & 0xFFFFFFFF, f"CRC inválido em {tipo}"
            res.append((tipo, dados if tipo != b"IDAT" else b""))
            if tipo == b"IEND":
                break
        return res
