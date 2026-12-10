"""Spike 11 — Percorre os IFDs de um CR2 e mostra onde ficam os blocos de dados."""
import glob, os, struct

def ifds(dados):
    assert dados[:2] == b"II"
    off = struct.unpack_from("<I", dados, 4)[0]
    vistos = []
    while off and off not in vistos and len(vistos) < 10:
        vistos.append(off)
        n = struct.unpack_from("<H", dados, off)[0]
        tags = {}
        for i in range(n):
            tag, tipo, cont, val = struct.unpack_from("<HHII", dados, off + 2 + 12 * i)
            tags[tag] = (tipo, cont, val)
        yield off, tags
        off = struct.unpack_from("<I", dados, off + 2 + 12 * n)[0]

for p in sorted(glob.glob("tests/corpus/*.CR2")):
    d = open(p, "rb").read()
    print(f"\n## {os.path.basename(p)} tamanho={len(d)} cab={d[:16].hex()} offset_raw_ifd={struct.unpack_from('<I', d, 12)[0]}")
    for i, (off, t) in enumerate(ifds(d)):
        ini = t.get(0x111, t.get(0x201)); tam = t.get(0x117, t.get(0x202))
        if ini and tam:
            fim = ini[2] + tam[2]
            bloco = d[ini[2]:fim]
            print(f"  IFD{i}@{off}: dados {ini[2]}..{fim} (cont={ini[1]}) início={bloco[:4].hex()} fim={bloco[-8:].hex()} sobra_após={len(d)-fim} slices={'sim' if 0xc640 in t else 'não'}")
