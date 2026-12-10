"""Ferramentas da auditoria de cor (Etapa 9), INDEPENDENTES do código do projeto.

Um auditor não pode usar o que audita: aqui há um leitor próprio de perfis ICC do tipo
matriz/curva (o tipo dos três perfis do AeroRAW), a conversão XYZ → CIELAB e o ΔE2000.
O leitor é conferido contra a LittleCMS (via Pillow, permitido só em testes).

Referências: ICC.1:2010 (ICC v4) — tags ``XYZ``, ``curv`` e ``para`` (tipos 0 a 4);
CIE 15:2004 (CIELAB); Sharma, Wu e Dalal (2005), "The CIEDE2000 Color-Difference Formula".
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

D50 = np.array([0.9642, 1.0, 0.8249])  # iluminante do espaço de conexão (PCS) do ICC


def _s15f16(dados: bytes, posicao: int, quantidade: int) -> list[float]:
    return [v / 65536.0 for v in struct.unpack(f">{quantidade}i", dados[posicao:posicao + 4 * quantidade])]


def icc_do_png(caminho: str | Path) -> bytes:
    """Perfil do chunk iCCP, lido direto dos bytes do PNG (sem o leitor de chunks do projeto)."""
    dados = Path(caminho).read_bytes()
    posicao = 8
    while posicao < len(dados):
        tamanho, tipo = struct.unpack(">I4s", dados[posicao:posicao + 8])
        corpo = dados[posicao + 8:posicao + 8 + tamanho]
        if tipo == b"iCCP":
            fim_nome = corpo.index(b"\0")
            assert corpo[fim_nome + 1] == 0, "método de compressão do iCCP deve ser 0 (deflate)"
            return zlib.decompress(corpo[fim_nome + 2:])
        if tipo == b"IDAT":
            break  # o iCCP tem de vir antes do IDAT
        posicao += 12 + tamanho
    raise AssertionError("PNG sem perfil ICC antes do IDAT")


class _Curva:
    """Curva de um canal (``curv`` ou ``para``): valor codificado [0, 1] → linear."""

    def __init__(self, dados: bytes) -> None:
        tipo = dados[:4]
        if tipo == b"curv":
            n = struct.unpack(">I", dados[8:12])[0]
            if n == 0:
                self._f = lambda x: x
            elif n == 1:
                gama = struct.unpack(">H", dados[12:14])[0] / 256.0
                self._f = lambda x: np.power(x, gama)
            else:
                tabela = np.array(struct.unpack(f">{n}H", dados[12:12 + 2 * n]), np.float64) / 65535.0
                eixo = np.linspace(0.0, 1.0, n)
                self._f = lambda x: np.interp(x, eixo, tabela)
        elif tipo == b"para":
            funcao = struct.unpack(">H", dados[8:10])[0]
            n = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}[funcao]
            p = _s15f16(dados, 12, n) + [0.0] * (7 - n)
            g, a, b, c, d, e, f = p
            if funcao == 0:
                self._f = lambda x: np.power(x, g)
            elif funcao == 1:
                self._f = lambda x: np.where(x >= -b / a, np.power(np.maximum(a * x + b, 0), g), 0.0)
            elif funcao == 2:
                self._f = lambda x: np.where(x >= -b / a, np.power(np.maximum(a * x + b, 0), g) + c, c)
            elif funcao == 3:
                self._f = lambda x: np.where(x >= d, np.power(np.maximum(a * x + b, 0), g), c * x)
            else:
                self._f = lambda x: np.where(x >= d, np.power(np.maximum(a * x + b, 0), g) + e, c * x + f)
        else:
            raise AssertionError(f"curva de tipo {tipo!r} não suportada pelo auditor")

    def __call__(self, x: np.ndarray) -> np.ndarray:
        return self._f(x)


class PerfilMatriz:
    """Perfil RGB matriz/curva: RGB codificado [0, 1] → XYZ relativo a D50."""

    def __init__(self, icc: bytes) -> None:
        assert struct.unpack(">I", icc[:4])[0] == len(icc), "tamanho declarado no cabeçalho do ICC"
        assert icc[36:40] == b"acsp", "assinatura do ICC"
        assert icc[16:20] == b"RGB " and icc[20:24] == b"XYZ ", "perfil RGB com PCS XYZ"
        self.iluminante = np.array(_s15f16(icc, 68, 3))
        self.versao = icc[8]
        tags = {}
        for i in range(struct.unpack(">I", icc[128:132])[0]):
            assinatura, inicio, tamanho = struct.unpack(">4sII", icc[132 + 12 * i:144 + 12 * i])
            tags[assinatura] = icc[inicio:inicio + tamanho]
        colunas = []
        for nome in (b"rXYZ", b"gXYZ", b"bXYZ"):
            assert tags[nome][:4] == b"XYZ "
            colunas.append(_s15f16(tags[nome], 8, 3))
        self.matriz = np.array(colunas).T  # XYZ = M · RGB linear
        self.curvas = [_Curva(tags[n]) for n in (b"rTRC", b"gTRC", b"bTRC")]

    def para_xyz(self, rgb: np.ndarray) -> np.ndarray:
        linear = np.stack([curva(rgb[..., i]) for i, curva in enumerate(self.curvas)], axis=-1)
        return linear @ self.matriz.T


def lab_de_xyz(xyz: np.ndarray, branco: np.ndarray = D50) -> np.ndarray:
    eps, kappa = 216 / 24389, 24389 / 27
    t = xyz / branco
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e_2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 com kL = kC = kH = 1 (Sharma et al., 2005)."""
    l1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    l2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    c1, c2 = np.hypot(a1, b1), np.hypot(a2, b2)
    c_med7 = ((c1 + c2) / 2) ** 7
    g = 0.5 * (1 - np.sqrt(c_med7 / (c_med7 + 25.0 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dlp, dcp = l2 - l1, c2p - c1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(c1p * c2p == 0, 0.0, dh)
    dhp = 2 * np.sqrt(c1p * c2p) * np.sin(np.radians(dh / 2))
    lp_med, cp_med = (l1 + l2) / 2, (c1p + c2p) / 2
    soma = h1p + h2p
    hp_med = np.where(np.abs(h1p - h2p) > 180, np.where(soma < 360, soma + 360, soma - 360), soma) / 2
    hp_med = np.where(c1p * c2p == 0, soma, hp_med)
    t = (1 - 0.17 * np.cos(np.radians(hp_med - 30)) + 0.24 * np.cos(np.radians(2 * hp_med))
         + 0.32 * np.cos(np.radians(3 * hp_med + 6)) - 0.20 * np.cos(np.radians(4 * hp_med - 63)))
    d_theta = 30 * np.exp(-(((hp_med - 275) / 25) ** 2))
    rc = 2 * np.sqrt(cp_med ** 7 / (cp_med ** 7 + 25.0 ** 7))
    sl = 1 + 0.015 * (lp_med - 50) ** 2 / np.sqrt(20 + (lp_med - 50) ** 2)
    sc = 1 + 0.045 * cp_med
    sh = 1 + 0.015 * cp_med * t
    rt = -np.sin(np.radians(2 * d_theta)) * rc
    return np.sqrt((dlp / sl) ** 2 + (dcp / sc) ** 2 + (dhp / sh) ** 2 + rt * (dcp / sc) * (dhp / sh))
