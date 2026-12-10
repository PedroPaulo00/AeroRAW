"""Spike 02 — Inspeção dos CR2 do acervo e verificação de que a leitura não altera o original.

Para cada arquivo: SHA-256 antes, metadados do sensor expostos pela LibRaw,
SHA-256 depois. Confirma também se 'raw_type' distingue sRAW/mRAW (Stack)
de Bayer (Flat), pois sRAW já vem demosaicado pela câmera.
"""
import glob, hashlib, sys, os
import rawpy

def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

for p in sorted(glob.glob("tests/corpus/*.CR2")):
    h0 = sha256(p)
    with rawpy.imread(p) as r:
        s = r.sizes
        other = r.other
        lens = r.lens
        print(f"\n## {os.path.basename(p)}  ({os.path.getsize(p)/1e6:.1f} MB)")
        print(f"  raw_type={r.raw_type.name} cores={r.num_colors} desc={r.color_desc!r} padrão={r.raw_pattern.tolist() if r.raw_pattern is not None else None}")
        print(f"  raw={s.raw_width}x{s.raw_height} visível={s.width}x{s.height} margens(top,left)=({s.top_margin},{s.left_margin}) iwidth/iheight={s.iwidth}x{s.iheight} flip={s.flip}")
        print(f"  preto/canal={r.black_level_per_channel} branco={r.white_level} branco_cam/canal={r.camera_white_level_per_channel}")
        print(f"  WB câmera={[round(x,4) for x in r.camera_whitebalance]} WB luz-do-dia={[round(x,4) for x in r.daylight_whitebalance]}")
        print(f"  other={other}")
        try:
            rv = r.raw_image_visible
            print(f"  raw_image_visible dtype={rv.dtype} shape={rv.shape} min={rv.min()} max={rv.max()}")
        except Exception as e:
            print(f"  raw_image_visible indisponível: {e}")
    h1 = sha256(p)
    print(f"  SHA-256 inalterado: {h0 == h1}  ({h0[:16]}…)")
