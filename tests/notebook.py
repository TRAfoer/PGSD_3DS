"""Collect a rabbit, read the awarded note and select entries on the lower LCD."""
import struct
import zlib
from PIL import Image

from azahar import PROFILE_DIR
from battle_touch import APP, PRESSES, capture


def main():
    folder, report = capture(
        APP, False, story=dict(search=True, coins=100, seed=1),
        shots=dict(distant=976, rabbit=1080, receipt=1660, book=2510, first=2680,
                   second=2810, back=2940, closed=3100),
        presses=PRESSES[:4] + ['915:LEFT:25', '990:PADUP:21', '2100:Y:25',
                               '2250:PADRIGHT:68', '2405:UP:7', '3200:START:35', '3320:X:40'],
        taps=['1160:160:196:28', '1920:160:168:25', '2570:160:196:28',
              '2750:72:46:28', '2880:160:46:28', '3030:245:198:28'])
    events = report['events']
    assert report['exited'] and not report['memory_faults']
    # The rabbit's pink fur must already be visible before the 1 m pickup trace hits.
    with Image.open(folder/'frame_00976_top.png') as lcd:
        fur=lcd.crop((178,100,230,155)).convert('RGB')
        assert sum(1 for r,g,b in fur.getdata() if 94<=r<=110 and 60<=g<=76 and 78<=b<=92)>150
    assert report['frames']['976']['bottom'] != report['frames']['1080']['bottom']
    assert events.count('PGSD discovery rabbit=1 note=2 coins=150') == 1
    assert 'PGSD focus BookPile' in events and 'PGSD examine=12' in events
    lcd = [report['frames'][str(t)]['bottom'] for t in (2680, 2810, 2940, 3100)]
    assert lcd[0] == lcd[2] and len(set(lcd)) == 3
    data = (folder / PROFILE_DIR / 'story1.sav').read_bytes()
    assert len(data) == 88 and zlib.crc32(data[:-4]) == struct.unpack_from('<I',data,84)[0]
    assert struct.unpack_from('<I', data, 48)[0] & (1 << 17)
    assert struct.unpack_from('<I', data, 64)[0] == 150
    assert struct.unpack_from('<I', data, 80)[0] == 4
    print('PASS: rabbit, reward, notebook, three-column selection, saved note and clean exit')


if __name__ == '__main__':
    main()
