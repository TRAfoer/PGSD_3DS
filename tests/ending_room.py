"""Walk to Fam's door and skip the third night's comic on the release build."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from azahar import PROFILE_DIR
from battle_touch import APP, ASSETS, ROOT, STANDALONE
from story_fixture import write_story


def seed_room(folder):
    path = write_story(folder, wins=2, level=3, seed=1224, coins=3002, lives=2)
    data = bytearray(path.read_bytes()[:-4])
    data.extend(bytes(92 - len(data)))
    data[:8] = b'PGSTORY4'
    struct.pack_into('<I', data, 40, 1 << 4)  # EVENT_FAM_IN_ROOM
    struct.pack_into('<I', data, 88, 2)       # prior nights
    path.write_bytes(data + struct.pack('<I', zlib.crc32(data)))


def run(touch):
    args = [sys.executable, '-B', 'tests/azahar.py', '--app', str(APP),
            '--expect-audio', '--expect-change', '--shots', '550,1070,1490,1640,1930,2850']
    env = dict(os.environ, PGSD_FULL='1')
    env.pop('PGSD_ASSET_DIR', None)
    if not STANDALONE:
        args.extend(['--assets', str(ASSETS)])
    # Try A at the counter first. Walk around its right end and face the iron door.
    for key in ["30:A:25","110:DOWN:28","200:A:32","285:A:28","515:A:14"] + [
            '560:PADDOWN:33', '600:PADRIGHT:104', '740:PADUP:89', '840:PADLEFT:143',
            '990:LEFT:45', '1046:DOWN:7', '1090:A:15', '1380:A:13', '1420:DOWN:15',
            '1454:DOWN:15', '1505:A:14', '2160:A:17']:
        args.extend(['--press', key])
    args.extend(['--tap', '1700:250:210:14'] if touch else ['--press', '1700:B:15'])
    with tempfile.TemporaryDirectory() as tmp:
        seed_room(tmp)
        result = subprocess.run([*args, '--import-story', tmp], cwd=ROOT, env=env,
                                check=True, stdout=subprocess.PIPE, text=True, timeout=210)
    folder = Path(result.stdout.splitlines()[0].removeprefix('Run folder '))
    report = json.loads((folder / 'report.json').read_bytes())
    assert not report['memory_faults']
    trace = (folder / 'azahar.log').read_text('utf8', errors='ignore').splitlines()

    def ticks(marker):
        return [int(line.split()[0]) - report['first_visible'] for line in trace if marker in line]

    door, = ticks('PGSD event start=CS_Search_FamRoomDoor')
    room, = ticks('PGSD audio stream=737 bus=1 ')
    ending, = ticks('PGSD audio stream=652 bus=1 ')
    title, = ticks('PGSD return title')
    assert 1090 <= door < 1380 and 1505 < room < 1700 < ending < 1930 < title
    data = (folder / PROFILE_DIR / 'story1.sav').read_bytes()
    assert len(data) == 96 and data[:8] == b'PGSTORY4'
    assert zlib.crc32(data[:-4]) == struct.unpack_from('<I', data, 92)[0]
    assert struct.unpack_from('<I', data, 52)[0] == 2  # ending 2
    assert struct.unpack_from('<II', data, 84) == (2, 3)  # run mask, nights
    print('PASS', 'touch' if touch else 'B', folder, door, room, ending, title)


if __name__ == '__main__':
    run(False)
    run(True)
