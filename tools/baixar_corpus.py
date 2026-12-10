"""Baixa o acervo de CR2 de teste (CC0, raw.pixls.us) e confere o SHA-256 de cada arquivo.

Uso (internet necessária SOMENTE para desenvolvimento; o aplicativo é 100% offline):
    python tools/baixar_corpus.py

Arquivos já presentes e com hash correto são mantidos. Arquivo com hash divergente
é rejeitado (renomeado para .rejeitado) — nunca é usado nos testes.
"""
from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://raw.pixls.us/data/Canon/"
DESTINO = Path(__file__).resolve().parent.parent / "tests" / "corpus"

# (nome local, caminho remoto, sha256 publicado)
ARQUIVOS = [
    ("EOS_350D__IMG_1707.CR2", "EOS 350D/IMG_1707.CR2",
     "8cbb84e04d93b005fe082da9c954122a612b5281af00aa088d767850f343fd38"),
    ("EOS_5D_Mark_III__5G4A9394.CR2", "EOS 5D Mark III/5G4A9394.CR2",
     "ec069b178b9383d80c72f8cdc1b79bd54ca451e7c20793b109d8ad73bef6bdf6"),
    ("EOS_5D_Mark_III__5G4A9395.CR2", "EOS 5D Mark III/5G4A9395.CR2",
     "bca87871cd91523e0ff4450a51a1a677de9241c3110b213b99198b9ed3751f66"),
    ("EOS_5D_Mark_III__5G4A9396.CR2", "EOS 5D Mark III/5G4A9396.CR2",
     "a79065e78a6c5bdbc8726e786ade02d54a7d496cc3cb4504d804c924a3d999da"),
    ("EOS_5DS_R___DSR2002.CR2", "EOS 5DS R/_DSR2002.CR2",
     "01b94b0586419d64894ccdf2e7b9f1defeedc7b51dfcd306c622fe784181a9b8"),
    ("EOS_5D_Mark_IV__B13A0729.CR2", "EOS 5D Mark IV/B13A0729.CR2",
     "85bfec149261ffbae90797e45caae5e204e1e61ac62b92783925b5ee0f267d76"),
    ("EOS_80D__IMG_0096.CR2", "EOS 80D/IMG_0096.CR2",
     "f9c5404b57248c21e9b269721aa0d721c3b1281c94ebdee3c50bf32db42613a8"),
    # Etapa 3: casos críticos de nível de branco (ver DECISIONS.md D-16)
    ("EOS_2000D.CR2", "https://raw.pixls.us/getfile.php/2612/nice/Canon - EOS 2000D - RAW (3:2).CR2",
     "84015493df96c877c0387071a627d6940187d75695b0598694901ac0ff83876a"),
    ("EOS_7D_ISO1250.CR2", "https://raw.pixls.us/getfile.php/131/nice/Canon - EOS 7D - RAW (3:2).CR2",
     "b5e47c5fcf7332ac03e0134926f17a338a42e68c1fd7f83e16f45f4b767544e8"),
    ("EOS_60D.CR2", "https://raw.pixls.us/getfile.php/993/nice/Canon - EOS 60D - RAW (3:2).CR2",
     "865236ece3bf1f2f19a15001a8f0f99badf71e34b9eed1fead04d15daf87a154"),
    ("EOS_6D_Mark_II.CR2", "https://raw.pixls.us/getfile.php/1625/nice/Canon - EOS 6D Mark II - RAW (3:2).CR2",
     "712815b910fa473f7aaeb97c0804292d996b16dd6b974a3ab9a7195a2e41d90c"),
]


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def main() -> int:
    DESTINO.mkdir(parents=True, exist_ok=True)
    falhas = 0
    for nome, remoto, esperado in ARQUIVOS:
        alvo = DESTINO / nome
        if alvo.exists() and sha256(alvo) == esperado:
            print(f"ok (já presente)  {nome}")
            continue
        url = urllib.request.quote(remoto, safe=":/") if remoto.startswith("https://") else BASE + urllib.request.quote(remoto)
        print(f"baixando          {nome} ...", flush=True)
        temporario = alvo.with_suffix(".baixando")
        # urllib segue o redirecionamento 301 do servidor automaticamente
        with urllib.request.urlopen(url, timeout=300) as resp, temporario.open("wb") as f:
            while bloco := resp.read(1 << 20):
                f.write(bloco)
        obtido = sha256(temporario)
        if obtido != esperado:
            temporario.replace(alvo.with_suffix(".rejeitado"))
            print(f"FALHA de hash     {nome}: {obtido}")
            falhas += 1
        else:
            temporario.replace(alvo)
            print(f"ok (verificado)   {nome}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
