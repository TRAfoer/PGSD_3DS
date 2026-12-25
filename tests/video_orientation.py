"""Compare the full-art opening and title LCD captures with decoded movie pixels.

Run after tests/full_art_flow.py, or select a run with --folder PATH.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
LATEST = ROOT / "build/full/checks/art-frontend-latest.json"
HEADER = struct.Struct("<8s8I")
ENTRY = struct.Struct("<4I")
WIDTH, HEIGHT, TOP = 400, 225, 7


def source_pixels(path, screen, visible):
    """Find the visible movie frame independently of asynchronous decode timing."""
    with path.open("rb") as stream:
        magic, w, h, tw, th, count, _, alpha, offset = HEADER.unpack(stream.read(HEADER.size))
        if (magic, w, h, tw, th, alpha) != (b"PGMOV001", WIDTH, HEIGHT, 512, 256, 0):
            raise ValueError(f"Unexpected full-screen movie format in {path}")
        if not count or offset != HEADER.size + count * ENTRY.size:
            raise ValueError(f"Invalid movie index in {path}")
        entries = list(ENTRY.iter_unpack(stream.read(count * ENTRY.size)))

        # Decode bottom-up 8x8 Morton tiles directly. Source row zero lives
        # at storage row 255, and rows 0..30 are transparent texture padding.
        y, x = np.indices((h, w))
        y = th - 1 - y
        index = ((y // 8) * (tw // 8) + x // 8) * 64
        for bit in range(3):
            index += ((x >> bit) & 1) << (2 * bit)
            index += ((y >> bit) & 1) << (2 * bit + 1)

        # Cheaply rank candidates on unobscured samples, then compare all
        # visible pixels below. The first exact match is sufficient.
        subset = visible & (x % 5 == 2) & (y % 5 == 2)
        sample = screen[subset]
        addresses = index[subset]
        best = float("inf")
        for frame, (start, size, expected, crc) in enumerate(entries):
            stream.seek(start)
            raw = zlib.decompress(stream.read(size))
            if len(raw) != expected or expected != tw * th * 2 or zlib.crc32(raw) != crc:
                raise ValueError(f"Damaged frame {frame} in {path}")
            words = np.frombuffer(raw, "<u2")
            score = np.abs(rgb(words[addresses]) - sample).mean()
            if score <= best:
                pixels = rgb(words[index])
                best, match = score, (frame, pixels)
                if score == 0 and np.array_equal(screen[visible], pixels[visible]):
                    break
        return match


def rgb(words):
    return (((words[..., None] >> np.array([12, 8, 4], np.uint16)) & 15) * 17).astype(np.int16)


def check(folder, movie, tick, overlay=None, *, caption=False):
    with Image.open(folder / f"frame_{tick:05d}_top.png") as image:
        lcd = np.asarray(image.convert("RGB"), dtype=np.int16)
    if lcd.shape != (240, WIDTH, 3):
        raise AssertionError(f"Unexpected upper LCD dimensions at tick {tick}")
    if lcd[:TOP].any() or lcd[TOP + HEIGHT:].any():
        raise AssertionError(f"Movie extends into the black bars at tick {tick}")

    screen = lcd[TOP:TOP + HEIGHT]
    visible = np.ones((HEIGHT, WIDTH), dtype=bool)
    if overlay:
        # The source frame surrounds the title. Exclude exactly its painted
        # pixels, not a guessed rectangle that could conceal a shifted movie.
        with Image.open(overlay) as page:
            visible=np.asarray(page.getchannel("A"))==0
    if caption:
        # SYS_NEWGAME_000 now stays on screen for the entire door movie.
        visible[:28, 80:320]=False
    assert visible.sum()>WIDTH*HEIGHT//4
    frame, source = source_pixels(movie, screen, visible)
    error = np.abs(screen - source)
    upright = error[visible].mean()
    inverted = np.abs(screen - source[::-1])[visible].mean()
    rows=np.flatnonzero(visible.any(axis=1))
    edges = [error[row, visible[row]].max() for row in (rows[0],rows[-1])]
    result = (f"{movie.name} tick {tick}, frame {frame}, {visible.sum()} visible pixels, "
              f"RGB MAE upright {upright:.4f}, inverted {inverted:.4f}, "
              f"top/bottom max error {edges[0]}/{edges[1]}")
    if upright != 0 or inverted <= upright or any(edges):
        raise AssertionError(result)
    print("PASS", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, help="Azahar run containing upper LCD screenshots")
    parser.add_argument("--assets", type=Path, default=ROOT / ".local/original-full")
    parser.add_argument("--opening-tick", type=int, default=20)
    parser.add_argument("--title-tick", type=int, default=100)
    args = parser.parse_args()
    folder = args.folder or Path(json.loads(LATEST.read_bytes())["folder"])
    media = args.assets / "media"
    movies = {clip["source"]: media / clip["file"]
              for clip in json.loads((media / "index.json").read_bytes())["clips"]}
    check(folder, movies["Logo/T_PRERENDER_OP_SC.mp4"], args.opening_tick)
    # Full builds unlock the challenge row in a private UMG layer. Respect
    # the tested binary's exact overlay, keeping the exported template for
    # historical runs. Never mask a region by guessed screen coordinates.
    layers=args.assets/"ui/runtime"
    build=ROOT/"build/full"
    app=build/"PGSD_3DS.3dsx"
    if (folder/"report.json").is_file() and app.is_file() and (build/"widgets/layouts.json").is_file():
        digest=json.loads((folder/"report.json").read_bytes())["sha256"]
        if hashlib.sha256(app.read_bytes()).hexdigest()==digest.lower():
            layers=build/"widgets"
    title=json.loads((layers/"layouts.json").read_bytes())["layers"]["title_0"]["file"]
    check(folder, movies["Event/T_PRERENDER_TITLE.mp4"], args.title_tick, layers/title)


if __name__ == "__main__":
    main()
