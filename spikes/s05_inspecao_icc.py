"""Spike 05 — Inspeção dos perfis ICC: versão, classe, iluminante, primárias e curvas (TRC).

Precisamos saber EXATAMENTE qual curva cada perfil declara, para que a curva
aplicada aos pixels seja idêntica — caso contrário o visualizador interpretaria
as cores de forma levemente errada.
"""
import glob, os, struct, sys

def s15f16(b): return struct.unpack(">i", b)[0] / 65536

def ler(p):
    d = open(p, "rb").read()
    ver = d[8:12]; classe = d[12:16]; espaco = d[16:20]; pcs = d[20:24]
    n = struct.unpack(">I", d[128:132])[0]
    tags = {}
    for i in range(n):
        sig, off, sz = struct.unpack(">4sII", d[132 + 12*i: 144 + 12*i])
        tags[sig.decode("latin1")] = d[off:off+sz]
    print(f"\n## {os.path.basename(p)} ({len(d)} bytes) versão={ver[0]}.{ver[1]>>4} classe={classe} espaço={espaco} pcs={pcs}")
    print("   tags:", list(tags))
    for t in ("wtpt", "rXYZ", "gXYZ", "bXYZ"):
        if t in tags:
            x = tags[t]; print(f"   {t}: " + " ".join(f"{s15f16(x[8+4*k:12+4*k]):.6f}" for k in range(3)))
    for t in ("rTRC",):
        x = tags[t]; tipo = x[:4]
        if tipo == b"curv":
            cnt = struct.unpack(">I", x[8:12])[0]
            if cnt == 1:
                print(f"   {t}: curv gama={struct.unpack('>H', x[12:14])[0]/256:.8f}")
            else:
                print(f"   {t}: curv tabela com {cnt} pontos")
        elif tipo == b"para":
            fn = struct.unpack(">H", x[8:10])[0]
            npar = {0:1,1:3,2:4,3:5,4:7}[fn]
            print(f"   {t}: para função={fn} params=" + ", ".join(f"{s15f16(x[12+4*k:16+4*k]):.8f}" for k in range(npar)))
    if "desc" in tags:
        print("   desc bruto:", tags["desc"][:80])
    if "cprt" in tags:
        print("   cprt bruto:", tags["cprt"][:120])

for p in sorted(glob.glob(sys.argv[1] + "/*.icc")):
    ler(p)
