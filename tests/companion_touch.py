"""Verify character visibility before, during and after a companion drink."""
import numpy as np
from PIL import Image

from azahar import PROFILE_DIR
from battle_touch import APP, capture


def main():
    taps = [(30, 160, 130), (165, 160, 151), (285, 160, 115),
            (1090, 160, 196), (1540, 160, 112), (1740, 160, 168)]
    taps += [(t, 160, 130) for t in range(1990, 4100, 165)]
    folder, report = capture(
        APP, False, shots=dict(talk=1620, seated=1990, cheers=2160, reply=2640, back=3020),
        presses=['4300:START:30', '4440:X:30'],
        taps=[f'{t}:{x}:{y}:28' for t,x,y in taps], story=dict(search=True))
    assert report['exited'] and not report['memory_faults']
    events = report['events']
    assert sum(e.startswith('PGSD story search level=') for e in events) == 2
    assert not any('event blocked=' in e or 'story interrupted' in e for e in events)
    for tick, x, y, width, height, minimum in [
            (1620, 225, 30, 165, 160, 1800), (1990, 105, 10, 190, 150, 1800),
            (2160, 105, 10, 190, 150, 1800), (2640, 200, 35, 175, 140, 1800),
            (3020, 163, 39, 76, 106, 400)]:
        with Image.open(folder/f'frame_{tick:05d}_top.png') as image:
            rgb = np.asarray(image.convert('RGB'), dtype=int)
        r,g,b = rgb[y:y+height,x:x+width].transpose(2,0,1)
        # Pink hair, excluding the saturated magenta cabinet windows.
        pink = (r>150) & (g>72) & (r-g>28) & (b<r) & (b>g)
        assert pink.sum()>minimum, (tick, pink.sum())
    log = (folder/PROFILE_DIR/'entry.log').read_text()
    assert 'perf room eyes=1' in log and 'perf battle eyes=1' in log
    print('PASS: talk, companion drink, reply, return to exploration and timing report')


if __name__ == '__main__':
    main()
