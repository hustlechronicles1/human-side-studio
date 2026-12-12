"""Contact sheets of the top stock candidates for each stock scene, to choose pins before rendering.

Usage:  python -m studio.candidates episodes/010-x.json episodes/011-y.json
        python -m studio.candidates "q:woman staring dark"        # a raw photo search
Writes out/candidates/*.jpg: 12 tiles per scene, each labelled with the ref to put in "pin".
"""
import io
import json
import os
import sys

import requests
from PIL import Image, ImageDraw, ImageFont

from . import config, media

TILE_W, TILE_H, COLS, ROWS = 270, 480, 6, 2
FONT = config.ROOT / "assets" / "fonts" / "Montserrat-SemiBold.ttf"


def _font(size):
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def _tile(c, mark=""):
    tile = Image.new("RGB", (TILE_W, TILE_H), (30, 30, 30))
    if c["kind"] == "photo":
        try:
            r = requests.get(c["url"], headers=media.UA, timeout=60)
            r.raise_for_status()
            img = Image.open(io.BytesIO(r.content)).convert("RGB")
            scale = max(TILE_W / img.width, TILE_H / img.height)
            img = img.resize((round(img.width * scale), round(img.height * scale)))
            x, y = (img.width - TILE_W) // 2, (img.height - TILE_H) // 2
            tile.paste(img.crop((x, y, x + TILE_W, y + TILE_H)))
        except Exception as e:                      # keep the sheet going if one download fails
            print(f"  could not load {c['ref']}: {e}")
    d = ImageDraw.Draw(tile)
    d.rectangle((0, TILE_H - 58, TILE_W, TILE_H), fill=(0, 0, 0))
    d.text((8, TILE_H - 54), f"{mark}{c['ref']}", font=_font(20), fill=(245, 183, 0))
    d.text((8, TILE_H - 28), " ".join(sorted(c["tags"]))[:34], font=_font(14), fill=(220, 220, 220))
    return tile


def sheet(title, cands, out, pinned=None):
    tiles = ([_tile(pinned, "PIN ")] if pinned else []) + [_tile(c) for c in cands]
    tiles = tiles[:COLS * ROWS]
    img = Image.new("RGB", (COLS * TILE_W, ROWS * TILE_H + 50), (0, 0, 0))
    ImageDraw.Draw(img).text((10, 12), title[:110], font=_font(24), fill=(255, 255, 255))
    for i, t in enumerate(tiles):
        img.paste(t, ((i % COLS) * TILE_W, 50 + (i // COLS) * TILE_H))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=85)
    print(f"wrote {out}")


def main(args):
    out_dir = config.OUT_DIR / "candidates"
    queries = [a[2:].strip() for a in args if a.startswith("q:")]
    queries += [q.strip() for q in os.environ.get("QUERIES", "").split("|") if q.strip()]
    paths = " ".join(a for a in args if not a.startswith("q:")).replace(",", " ").split()
    for query in queries:
        pool = media.ranked({"query": query, "visual": "photo"})
        sheet(f"search: {query}", pool, out_dir / f"q-{query.replace(' ', '-')[:40]}.jpg")
    for path in paths:
        ep = json.loads(open(path, encoding="utf-8").read())
        for n, scene in enumerate(ep["scenes"], 1):
            if scene.get("visual") == "chat":
                continue
            pinned = media._pinned(scene["pin"]) if scene.get("pin") else None
            free = {k: v for k, v in scene.items() if k != "pin"}
            pool = [c for c in media.ranked(free) if not pinned or c["ref"] != pinned["ref"]]
            sheet(f"{ep['id']} scene {n}: {scene['text']}", pool, out_dir / f"{ep['id']}-s{n:02d}.jpg", pinned)


if __name__ == "__main__":
    main(sys.argv[1:])
