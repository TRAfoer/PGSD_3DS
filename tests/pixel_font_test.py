"""Check font coverage and packing. --emulator also compares a 1:1 glyph on the upper LCD."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zlib

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / ".local/original-full"
CHECKS = ROOT / "build/full/checks"
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
import pixel_font as font


def verify(pgf):
    raw = pgf.read_bytes()
    magic, w, h, count, crc = font.HEADER.unpack_from(raw)
    assert magic == b"PGFONT01" and (w, h) == (1024, 512)
    assert zlib.crc32(raw[font.HEADER.size:]) == crc
    table = list(font.GLYPH.iter_unpack(raw[font.HEADER.size:-w*h]))
    assert len(table) == count
    keys = [(g[0], g[-1]) for g in table]
    assert keys == sorted(set(keys))
    codes = set(map(int, (ASSETS / "ui/font-codepoints.txt").read_text("ascii").split()))
    for size in font.FULL:
        assert {cp for cp, px in keys if px == size} == codes
    texture = np.frombuffer(raw[-w*h:], "u1")[font.morton_order(w, h)].reshape(h, w)
    occupied = np.zeros((h, w), bool)
    for cp, x, y, width, height, dx, dy, advance, size in table:
        assert x+width <= w and y+height <= h
        box = occupied[y:y+height, x:x+width]
        assert not box.any()
        box[:] = True
        if cp == ord('梵') and size == 12:
            sample = (dx, dy, texture[y:y+height, x:x+width])
    assert np.count_nonzero(sample[2]) > 30
    print(f"PASS. {len(codes)} characters, {count} regions, no overlaps, {w*h//1024} KiB A8.")
    return sample


BUILD = r"""
set -eu
source /mnt/c/devkitPro/3ds/env.sh
export TMPDIR="$PWD/$1"
arm-none-eabi-gcc -march=armv6k -mtune=mpcore -mfloat-abi=hard -mtp=soft \
    -std=gnu11 -O2 -Wall -Wextra -Werror -mword-relocations -ffunction-sections -fdata-sections \
    -D__3DS__ -DPGSD_FULL -Isource -isystem "$CTRULIB/include" -isystem "$PORTLIBS/include" \
    -specs=3dsx.specs -Wl,--gc-sections source/original_ui.c tests/ui_font_probe.c \
    -L"$CTRULIB/lib" -L"$PORTLIBS/lib" -lcitro2d -lcitro3d -lctru -lz -lm -o "$1/probe.elf"
3dsxtool "$1/probe.elf" "$1/probe.3dsx" --smdh=build/full/arm/app.smdh --romfs="$1/stage"
"""


def capture(path):
    subprocess.run(['wsl.exe', '-d', 'Ubuntu', '-e', 'bash', '-s', '--',
                    path.relative_to(ROOT).as_posix()], cwd=ROOT, input=BUILD.encode(), check=True)
    run = subprocess.run([sys.executable, '-B', 'tests/azahar.py', '--app', str(path/'probe.3dsx'),
                          '--shots', '10', '--press', '40:START:20', '--expect-exit', '--no-dsp'],
                         cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True, timeout=90,
                         env=dict(os.environ, PGSD_FULL="1"))
    folder = Path(next(s.removeprefix('Run folder ') for s in run.stdout.splitlines()
                       if s.startswith("Run folder ")))
    report = json.loads((folder/'report.json').read_bytes())
    assert report['exited'] and not report['memory_faults']
    with Image.open(folder/'frame_00010_top.png') as image:
        return np.array(image.convert("RGB"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emulator", action="store_true")
    args = parser.parse_args()
    CHECKS.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=CHECKS) as work:
        path = Path(work)
        ui = path / 'stage/original/ui'
        pgf = ui / 'font.pgf'
        font.compile_font(ASSETS, pgf)
        dx, dy, alpha = verify(pgf)
        if args.emulator:
            for name in ('index.bin', 'page_000.t3x'):
                shutil.copyfile(ASSETS/'ui'/name, ui/name)
            lcd = capture(path)
            # ui_font_probe.c draws white text at (15,20) over RGB(30,25,30).
            x, y = 15+dx, 20+dy
            height, width = alpha.shape
            expected = 30+225*alpha.astype(float)/255
            error = np.max(np.abs(lcd[y:y+height, x:x+width, 0]-expected))
            assert error <= 1, error
            print(f"PASS. Native 12 px glyph, maximum red-channel blend error {error:.3f}/255.")
            # Corrupt one alpha sample. CRC failure must release the new atlas
            # before the legacy BCFNT fallback runs.
            data = bytearray(pgf.read_bytes())
            data[-1] ^= 1
            pgf.write_bytes(data)
            shutil.copyfile(ASSETS/'ui/font.bcfnt', ui/'font.bcfnt')
            backup = capture(path)
            assert backup[12:110, 12:180, 0].max() > 170
            assert not np.array_equal(lcd, backup)
            print("PASS. Damaged atlas falls back to the existing font.")


if __name__ == '__main__':
    main()
