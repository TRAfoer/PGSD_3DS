"""Build a single native-size, alpha-only PICA glyph atlas from the local game fonts."""
import argparse
from functools import lru_cache
from pathlib import Path
import re
import struct
import zlib

from fontTools.ttLib import TTFont
import numpy as np
from PIL import ImageFont

from original_media import morton_order

ROOT = Path(__file__).resolve().parents[2]
HEADER = struct.Struct("<8s4I")
GLYPH = struct.Struct("<3H2B2b2B")
WIDTH, HEIGHT = 1024, 512
FULL = (8, 10, 13)
HUD = (6, 7, 9, 11, 12, 16, 18)


def sources(assets):
    ui = assets / "ui"
    codes = set(map(int, (ui / "font-codepoints.txt").read_text("ascii").split()))
    from gallery import characters
    if (assets/"audio/index.json").exists():
        codes.update(characters(assets))
    codes.update(map(ord, "松左右"))  # Hold-to-preview and left/right hand prompts.
    if ord("?") not in codes or not all(32 <= cp <= 0xffff for cp in codes):
        raise ValueError("Invalid BMP font whitelist")
    # All localized text is present in the three main strikes. Additional
    # sizes for HUD literals and counters need only a small subset of these.
    extra = set(range(32, 127))
    for path in (ROOT / "source").glob("original_*.c"):
        # The optional touch panel only needs the full 10/13px strikes
        # and ASCII counters. Keep the stable builds' HUD atlas unchanged.
        if path.name == "original_touch.c":
            continue
        for text in re.findall(r'"(?:\\.|[^"\\])*"', path.read_text("utf8")):
            extra.update(ord(c) for c in text if ord(c) > 127)
    paths = {}
    for entry in (ui / "font-inputs.txt").read_text("utf8").splitlines():
        path = ui / entry
        with TTFont(path, lazy=True) as font:
            for cp in codes.intersection(font.getBestCmap()):
                paths.setdefault(cp, path)
    if not extra <= codes or set(paths) != codes:
        raise ValueError(f"Font coverage gap: {sorted((codes | extra) - paths.keys())}")
    return paths, extra


@lru_cache(maxsize=48)
def face(path, size):
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


def raster(path, cp, size):
    font = face(path, size)
    text = chr(cp)
    advance = round(font.getlength(text))
    mask, (dx, dy) = font.getmask2(text, mode="L", anchor="ls")
    # Reference the baseline of the whole strike, never centre each glyph
    # independently (punctuation and descenders must stay in place).
    dy += round(0.88 * size)
    if not mask.getbbox():
        return dx, dy, advance, np.empty((0, 0), dtype=np.uint8)
    left, top, right, bottom = mask.getbbox()
    alpha = np.frombuffer(bytes(mask), dtype=np.uint8).reshape(mask.size[::-1])
    alpha = alpha[top:bottom, left:right]
    if size <= 10:
        # Restore contrast at the small LCD sizes, retaining antialiased edges.
        alpha = np.clip((alpha.astype(np.int16)-25)*5//4, 0, 255).astype(np.uint8)
    return dx+left, dy+top, advance, alpha


def compile_font(assets, out):
    paths, extra = sources(assets)
    glyphs = []
    for cp, path in paths.items():
        for size in FULL + (HUD if cp in extra else ()):
            glyphs.append((cp, size, *raster(path, cp, size)))
    pack(glyphs, out, HEIGHT)


def pack(glyphs, out, height):
    glyphs.sort(key=lambda g: (-g[-1].shape[0], -g[-1].shape[1], g[0], g[1]))
    texture = np.zeros((height, WIDTH), np.uint8)
    entries = {}
    x = y = row = 0
    for cp, size, dx, dy, advance, alpha in glyphs:
        h, w = alpha.shape
        if x+w > WIDTH:
            x, y, row = 0, y+row, 0
        if y+h > height:
            raise ValueError("Font exceeds its linear-memory budget")
        texture[y:y+h, x:x+w] = alpha
        entries[cp, size] = GLYPH.pack(cp, x, y, w, h, dx, dy, advance, size)
        x += w
        row = max(row, h)
    # Unrotated Tex3DS coordinates, row zero at V=1. The runtime always
    # uses nearest sampling and the exact integer width/height of each crop.
    tiled = np.empty(WIDTH*height, dtype=np.uint8)
    tiled[morton_order(WIDTH, height)] = texture.ravel()
    body = b"".join(entries[key] for key in sorted(entries)) + tiled.tobytes()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(HEADER.pack(b"PGFONT01", WIDTH, height, len(entries), zlib.crc32(body))+body)
    print(f"Native font: {len({g[0] for g in glyphs})} codepoints, {len(entries)} glyphs, "
          f"{y+row}/{height} rows, {texture.nbytes//1024} KiB linear")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    compile_font(args.assets, args.out)
