"""Generate the standalone cup-control study from private Azahar test runs."""
import base64
import json
from io import BytesIO
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/full/checks/cup-table'
RUNS = OUT / 'no-marker.json'
PICK = range(4200, 4302, 2)
ENTER = range(3820, 3854, 2)
LEAVE = range(3960, 3994, 2)
FOCUS = range(3600, 3648, 2)
RESET = range(3700, 3748, 2)


def record():
    sys.path.insert(0, str(ROOT / 'tests'))
    from battle_touch import capture
    # Isolated renderer only. The release binary still includes the green focus strip.
    APP = ROOT / 'build/tmp/cup-study.3dsx'
    from animation_flow import INPUTS
    story = dict(challenge=True, wins=17, xp=750, coins=849, seed=1235, hard=True, bar_drink=True)
    runs = []
    setup = [*INPUTS[:-3], '2110:L:180', '2440:A:25', '2540:A:25', '2640:RIGHT:25',
             '2740:A:25', '2840:A:25']
    for slot in range(3):
        step = ['3600:RIGHT:25']
        if slot != 1:
            step.append('3700:' + ('LEFT' if slot == 0 else 'RIGHT') + ':25')
        keys = [*setup, *step, '3820:L:140', '4200:A:25',
                '4460:START:35', '4580:X:40']
        ticks = [*(FOCUS if slot == 1 else RESET), *ENTER, 3910, *LEAVE, 4170, *PICK]
        folder, report = capture(APP, False, presses=keys, taps=[], shots={t:t for t in ticks}, story=story)
        assert report['exited'] and not report['memory_faults']
        locks = [e for e in report['events'] if 'action=lock ' in e]
        assert len(locks) == 1 and f'pick={slot} ' in locks[0], locks
        runs.append(folder.name)
    keys = [*setup, '3600:RIGHT:25', '4000:B:25', '4240:B:25',
            '4460:START:35', '4580:X:40']
    folder, report = capture(APP, False, presses=keys, taps=[], shots={4140:4140, 4510:4510}, story=story)
    assert report['exited'] and not report['memory_faults']
    runs.append(folder.name)
    RUNS.write_text(json.dumps(runs), encoding='utf8')

def uri(data):
    return 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')


def build():
    sys.path.insert(0, str(ROOT / 'tools/asset-converters'))
    from original_widgets import Widgets
    art = Widgets(ROOT / '.local/original-full')
    from original_ui import ALIASES, PREFIX
    track = art.image(PREFIX + ALIASES['line.alcohol'])
    png = BytesIO()
    track.save(png, 'PNG')
    widgets = OUT.parent / 'dual-touch/widgets'
    layout = json.loads((widgets / 'layouts.json').read_bytes())['layers']
    mat = uri((widgets / layout['lcd_table']['file']).read_bytes())
    runs = json.loads(RUNS.read_bytes())
    assert len(runs) == 4

    def shot(i, tick, lcd='top'):
        return uri((OUT.parent / runs[i] / f'frame_{tick:05d}_{lcd}.png').read_bytes())

    def series(i, ticks):
        return [shot(i, t) for t in ticks]

    slots = [dict(top=shot(i, 4170), lower=shot(i, 4170, 'bottom'),
                  focus=series(i, FOCUS[1:] if i == 1 else RESET[1:]),
                  wide=shot(i, 3910), enter=series(i, ENTER), leave=series(i, LEAVE),
                  take=series(i, PICK)) for i in range(3)]
    data = dict(slots=slots, mat=mat, track=uri(png.getvalue()),
                hand=shot(3, 4140, 'bottom'), pause=shot(3, 4510, 'bottom'))
    template = Path(__file__).with_name('cup_table.html').read_text(encoding='utf8')
    (OUT / 'index.html').write_text(template.replace('__CAPTURES__', json.dumps(data)), encoding='utf8')


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    if '--capture' in sys.argv or not RUNS.exists():
        record()
    build()
