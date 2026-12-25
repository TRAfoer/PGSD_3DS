"""Exercise scene AA settings, legacy slots and the physical slider on a standalone CXI."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from azahar import PROFILE_DIR, ROOT
from story_fixture import write_story


def run(app, shots, buttons, settings=None, extra=()):
    cmd = [sys.executable, '-B', 'tests/azahar.py', '--app', str(app),
           '--shots', shots, *extra]
    for spec in buttons.split():
        cmd.extend(['--tap' if spec.split(':')[1].isdigit() else '--press', spec])
    if settings:
        cmd.extend(['--import-settings', str(settings)])
    output = subprocess.check_output(cmd, text=True, cwd=ROOT,
                                     env=dict(os.environ, PGSD_FULL='1'))
    folder = Path(output.splitlines()[0].removeprefix('Run folder '))
    report = json.loads((folder/'report.json').read_bytes())
    assert not report['memory_faults']
    print(folder, flush=True)
    return folder/PROFILE_DIR, report['frames']


def saved(profile, serial, aa, effects):
    raw = (profile/f'settings{serial & 1}.bin').read_bytes()
    assert zlib.crc32(raw[:-4]) == struct.unpack_from('<I', raw, 48)[0]
    assert struct.unpack_from('<4s5I2H', raw) == (b'PGS2', serial, 1, 0, 1, effects, 0, aa)


def check(app, tmp):
    write_story(tmp)
    # Old files had a 32-bit language field and shared the effects toggle.
    old = struct.pack('<4s11I', b'PGS1', 1, 1, 0, 1, 0, 0, 100, 100, 100, 100, 0)
    (tmp/'settings1.bin').write_bytes(old+struct.pack('<I', zlib.crc32(old)))
    menu = '30:A:18 120:X:18 240:L:18 '
    off, _ = run(app, '310,420,520', menu+'360:250:153:18 460:160:198:18', tmp)
    saved(off, 2, 0, 1)
    two, _ = run(app, '310,420,520', menu+'360:250:173:18 460:160:198:18', off)
    saved(two, 3, 1, 1)
    four, _ = run(app, '310,615,820', menu+
                  '320:DOWN:18 375:DOWN:18 430:DOWN:18 485:DOWN:18 '
                  '550:RIGHT:18 640:DOWN:18 710:A:18', two)
    saved(four, 4, 2, 1)

    # Keep the camera still and compare only the cabinet, outside animated UI.
    from PIL import Image
    mono, stereo = [], []
    for settings in (off, two, four):
        profile, frames = run(app, '710,900,1120,1390',
                              '30:A:25 110:DOWN:28 200:A:32 285:A:28', settings,
                              ['--import-story', str(tmp), '--stereo', '0',
                               '--slider', '790:100', '--slider', '1000:50', '--slider', '1240:0'])
        def cabinet(t):
            with Image.open(profile.parents[len(PROFILE_DIR.parts)-1]/f'frame_{t:05d}_top.png') as im:
                return im.crop((33, 12, 72, 158)).tobytes()
        for t, pair in frames.items():
            assert (pair['top'] != pair['right']) == (t in ('900', '1120'))
        assert cabinet(710) == cabinet(1390)
        mono.append(cabinet(710))
        stereo.append(cabinet(900))
    assert len(set(mono)) == 3
    assert stereo[0] == stereo[1] != stereo[2]
    print('PASS. Three AA levels, stereo step-down, slider restore and independent effects.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', type=Path, required=True)
    with tempfile.TemporaryDirectory() as directory:
        check(parser.parse_args().app.resolve(strict=True), Path(directory))
