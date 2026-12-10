"""Spike 17 — A verificação estrutural rejeita CR2 legítimos de outros modelos?

Baixa amostras CC0 do raw.pixls.us (conferindo SHA-256) para uma pasta temporária e
roda a inspeção completa. Uso: python s17_falsos_positivos.py repo.json PASTA_DESTINO
"""
import hashlib, json, os, re, sys, urllib.request

MODELOS = ["EOS 20D", "EOS-1D Mark II", "EOS 5D", "EOS 40D", "EOS 5D Mark II", "EOS 7D", "EOS 60D",
           "EOS 1100D", "EOS 6D", "EOS 70D", "EOS Kiss X7", "EOS 100D", "EOS 1D X", "EOS-1D X",
           "EOS 6D Mark II", "EOS 7D Mark II", "EOS 2000D", "PowerShot G1 X", "PowerShot G7 X",
           "PowerShot S95", "PowerShot G12", "PowerShot G5 X"]

if __name__ == "__main__":
    sys.path.insert(0, "src")
    from aeroraw.core.errors import ErroAeroRAW
    from aeroraw.jobs.tasks import inspecionar_arquivo
    from aeroraw.jobs.worker import ProcessoTrabalho

    linhas = json.load(open(sys.argv[1], encoding="utf-8"))["data"]
    destino = sys.argv[2]; os.makedirs(destino, exist_ok=True)
    escolhidos = {}
    for l in linhas:
        marca, modelo = l[0], l[1]
        if marca != "Canon" or modelo not in MODELOS or "creativecommons.org/publicdomain/zero" not in l[5]:
            continue
        m = re.search(r"href='([^']+\.CR2)'", l[7], re.I); h = re.search(r"([0-9a-f]{64})", l[7])
        # prefere um arquivo RAW normal por modelo; um sRAW/mRAW extra se for o único
        if m and h and (modelo not in escolhidos or "sRAW" in escolhidos[modelo][2]):
            escolhidos[modelo] = (m.group(1), h.group(1), l[2])
    print("modelos encontrados:", len(escolhidos))
    ok = falha = 0
    with ProcessoTrabalho() as t:
        for modelo, (url, sha, modo) in sorted(escolhidos.items()):
            p = os.path.join(destino, modelo.replace(" ", "_") + ".CR2")
            if not os.path.exists(p):
                req = urllib.request.Request(urllib.request.quote(url, safe=":/"), headers={"User-Agent": "dev-test-client"})
                with urllib.request.urlopen(req, timeout=300) as r, open(p, "wb") as f:
                    f.write(r.read())
            if hashlib.sha256(open(p, "rb").read()).hexdigest() != sha:
                print(f"{modelo}: hash divergente, ignorado"); continue
            try:
                r = t.executar(inspecionar_arquivo, p, tempo_limite=120)
                d = r.dimensoes; ok += 1
                print(f"OK    {modelo:18s} {modo[:28]:28s} {r.sensor.tipo.value:9s} {d.largura_saida}x{d.altura_saida} flip={d.rotacao_libraw} avisos={len(r.avisos)} branco={r.sensor.nivel_branco}/{r.sensor.nivel_branco_camera and r.sensor.nivel_branco_camera[0]}")
            except ErroAeroRAW as e:
                falha += 1
                print(f"FALHA {modelo:18s} {modo}: [{e.codigo}] {e.detalhe[:150]}")
    print(f"total: {ok} ok, {falha} falhas")
