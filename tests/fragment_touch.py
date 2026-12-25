"""Play Kiss, pick up the fragment and acknowledge the receipt on a private save."""
import struct
import zlib

from PIL import Image
from azahar import BLACK_LCD, PROFILE_DIR
from battle_touch import APP, PRESSES, capture


def main():
    shots = dict(before=10640, release=10692, bowed=10720, last=10780, prompt=11180,
                 receipt=11400, held=11590, resumed=11800, search=13700)
    presses = PRESSES[:5] + [
        '1450:A:25', '2600:A:25', '3460:A:25', '4780:A:25', '5700:A:25',
        '7100:A:25', '7820:X:20', '8120:A:24', '8750:RIGHT:24', '8880:A:24',
        '9300:A:24', '9810:A:24', '10600:A:22', '12100:A:20', '12400:A:20',
        '12800:A:24', '13200:A:24', '13900:START:32', '14050:X:40']
    # A second tap in the pickup area must not also dismiss the new panel.
    taps = ['3220:267:211:25', '5420:267:211:25', '7600:48:110:25',
            '7710:110:110:25', '11200:160:120:24', '11450:160:120:24',
            '11600:160:201:28']
    folder, report = capture(APP, False, shots=shots, presses=presses, taps=taps,
                             story=dict(search=False, seed=23, souls=1 << 8, coins=500))
    events = report['events']
    assert report['exited'] and not report['memory_faults']
    assert any('start=CS_Trick_PukeyKiss ' in event for event in events)
    assert events.count('PGSD item receipt=4') == 1
    assert any('story search level=1' in event for event in events)
    lcd = {k: report['frames'][str(t)]['bottom'] for k, t in shots.items()}
    # The non-looping follow-through holds the bowed pose. The rose
    # vanishes on pickup, so compare the hair beside it, away from the HUD.
    def portrait(name):
        with Image.open(folder / f"frame_{shots[name]:05}_top.png") as frame:
            return frame.crop((151, 144, 175, 180)).tobytes()
    assert len({portrait(k) for k in ('before', 'release', 'bowed')}) == 3
    assert len({portrait(k) for k in ('last', 'prompt', 'receipt', 'held')}) == 1
    start = next(i for i, e in enumerate(events) if 'DA_FamAnim_Event_010_02 ms=1125' in e)
    receipt = events.index('PGSD item receipt=4')
    assert start < receipt and not any('PGSD animation ' in e for e in events[start+1:receipt])
    assert lcd['receipt'] == lcd['held'] and lcd['receipt'] != lcd['resumed']
    assert len({BLACK_LCD, lcd['receipt'], lcd['prompt']}) == 3
    data = (folder / PROFILE_DIR / 'story1.sav').read_bytes()
    assert struct.unpack_from('<I', data, len(data)-4)[0] == zlib.crc32(data[:-4])
    assert struct.unpack_from('<I', data, 40)[0] & (1 << 19)
    print('PASS: Kiss, held fragment pose, modal touch confirmation and saved fragment')


if __name__ == '__main__':
    main()
