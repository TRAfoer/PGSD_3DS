"""Test a verified, self-contained CXI and isolated Old 3DS preferences."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import cv2

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'build/full/checks/dual-touch/cia/compact512'
STAGE = BASE/json.loads((BASE/'verified.json').read_bytes())['stage']
PROFILE = Path('Azahar/sdmc/3ds/PGSD_3DS')


def capture(ticks, inputs, prefs=None):
    cmd = [sys.executable,'-B',str(ROOT/'tests/azahar.py'),'--app',str(STAGE/'game.cxi'),
           '--shots',ticks]
    if prefs:
        cmd.extend(['--import-settings', str(prefs)])
    for spec in inputs.split():
        cmd.extend(['--tap' if spec.split(':')[1].isdigit() else '--press', spec+':18'])
    output = subprocess.check_output(cmd, text=True, encoding='utf8')
    folder = Path(output.splitlines()[0].removeprefix('Run folder '))
    report = json.loads((folder/'report.json').read_bytes())
    assert not report['memory_faults']
    print(folder, flush=True)
    return folder, report['events']


def tables():
    sys.path.insert(0,str(ROOT/'tools/cia'))
    from game_locales import ASSETS, LANGUAGES
    metadata=(STAGE/'icon.smdh').read_bytes()
    for slot in range(16):
        start=8+512*slot
        fields=[metadata[start+i:start+j].decode('utf-16le').rstrip('\0')
                for i,j in ((0,128),(128,384),(384,512))]
        assert fields[0]=='酒鬼女神的酒诡' and '原作 Alliance Arts / WHO YOU' in fields[1]
        assert fields[2]=='PGSD_3DS（非官方移植）' and fields[2] in fields[1]
    rows={key:{k.lower():v for k,v in row.items()}
          for path in (ASSETS/'texts').glob('*.json')
          for key,row in json.loads(path.read_bytes()).items()}
    for idx,lang in enumerate(LANGUAGES[1:],1):
        blob=(STAGE/f'romfs/locale/{idx}.bin').read_bytes()
        magic,count,size,crc=struct.unpack_from('<8sIII',blob)
        assert magic==b'PGLOC001' and len(blob)==20+size and zlib.crc32(blob[20:])==crc
        offsets=dict(struct.iter_unpack('<II',blob[20:20+8*count]))
        assert len(offsets)==count and list(offsets)==sorted(offsets)
        for key,row in rows.items():
            pos=20+8*count+offsets[zlib.crc32(key.encode())]
            assert blob[pos:blob.index(0,pos)].decode()==row[lang]
    print('PASS: 16 HOME slots,',len(rows),'entries in',len(LANGUAGES),'languages')


if __name__=='__main__':
    tables()
    first,events=capture('120,210,400,510,620,810,935,1110,1210,1360',
        '30:A 155:158:225 280:B 340:160:135 450:75:69 550:250:95 690:250:120 '
        '760:240:65 875:75:113 970:160:198 1050:X 1140:R 1260:B 1310:SELECT')
    assert 'PGSD settings saved language=3 sensitivity=2 invert=1 speed=1 fx=1' in events
    screen=cv2.imread(str(first/'frame_00210.png'))
    assert cv2.QRCodeDetector().detectAndDecode(screen)[0]=='https://alliance-arts.co.jp/news-detail/3383/'
    # SELECT must keep the same QR but show translated credits after apply.
    shortcut=cv2.imread(str(first/'frame_01360.png'))
    assert cv2.QRCodeDetector().detectAndDecode(shortcut)[0]=='https://alliance-arts.co.jp/news-detail/3383/'
    assert cv2.absdiff(screen[268:450,76:324],shortcut[268:450,76:324]).mean()>3
    second,events=capture('200,310,505,745,925,1020,1120',
        '30:A 120:X 240:L 360:LEFT 435:B 540:X 605:L 675:DOWN 800:R 860:R 900:UP 970:A 1040:160:196',
        first/PROFILE)
    assert 'PGSD settings loaded language=3 serial=1' in events
    assert 'PGSD settings saved language=0 sensitivity=2 invert=1 speed=1 fx=1' in events
    assert any(e.startswith('PGSD menu caption=') and e.isascii() for e in events)
    # Corrupt only the newest slot of this disposable test profile.
    (second/PROFILE/'settings0.bin').write_bytes(bytes(52))
    third,events=capture('200,325,485,655,855',
        '30:A 120:X 270:121:126 410:249:126 560:121:164 710:249:164 810:B',second/PROFILE)
    assert 'PGSD settings loaded language=3 serial=1' in events
    assert 'PGSD volume master=50 se=50 music=50 voice=50' in events
    assert [e for e in events if 'PGSD volume' in e][-1]=='PGSD volume master=100 se=100 music=100 voice=100'
    print('PASS: QR, touch, shoulders, cross-tab apply, rollback, cold reload and alternate slot')
