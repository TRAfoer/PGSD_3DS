"""Drive the dual-touch release through a round-18 reroll and card album."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image

from azahar import BLACK_LCD, PROFILE_DIR, require
from battle_touch import APP, CHECKS, STANDALONE
from challenge_flow import MENU
from full_art_flow import ASSETS, ROOT, check_scripts
from story_fixture import write_challenge


CARDS = [(x, y) for y in (76, 146) for x in (72, 116, 160, 204, 248)]
PRESSES = [*MENU, '400:A:30', '515:A:30', '1500:START:32', '2810:START:32',
           '3820:START:32', '3930:X:40']
TAPS = ['880:160:84:30',  # challenge plate here, should not open the hand
        '1160:70:190:30', '1600:233:92:30']
SHOTS = dict(deal=980, change=1178, rerolled=1440, pause=1560, album=1670)
# The album opens at index zero. Traverse all ten slots and return to zero.
# A second tap on a ordinary card opens its description.
for step, index in enumerate([*range(1, 10), 0]):
    tick = 1720 + step * 90
    x, y = CARDS[index]
    TAPS.append(f'{tick}:{x}:{y}:26')
    SHOTS[f'card_{index}'] = tick + 60
TAPS.extend(['2600:72:76:22','2660:70:190:22','2720:255:194:26','3050:250:190:30'])
SHOTS.update(detail=2645, album_back=2705, back=2770, resumed=2880, accept=3065, shuffling=3180, cups=3710)


def capture(app, hold_r):
    cmd = [sys.executable, '-B', str(ROOT / 'tests/azahar.py'), '--app', str(app),
           '--shots', ','.join(map(str, SHOTS.values())),
           '--expect-audio', '--expect-change', '--expect-exit']
    if not STANDALONE:
        cmd.extend(['--assets', str(ASSETS)])
    for spec in PRESSES + (['365:R:95'] if hold_r else []):
        cmd.extend(['--press', spec])
    for spec in TAPS:
        cmd.extend(['--tap', spec])
    CHECKS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CHECKS) as tmp:
        write_challenge(tmp, wins=17, xp=750, coins=849, hard=True, bar_drink=True)
        run = subprocess.run([*cmd, '--import-story', tmp], cwd=ROOT, text=True,
                             env=dict(os.environ, PGSD_FULL='1'), timeout=210,
                             stdout=subprocess.PIPE)
    print(run.stdout, end='', flush=True)
    run.check_returncode()
    folder = next(Path(s.removeprefix('Run folder ')) for s in run.stdout.splitlines()
                  if s.startswith('Run folder '))
    return folder, json.loads((folder / 'report.json').read_bytes())


def verify(folder, report):
    events = report['events']
    require(report['exited'] and not report['memory_faults'] and 'PGSD exit' in events,
            'Expected clean exit')
    trace = (folder / PROFILE_DIR / 'entry.log').read_text()
    require('mode=full slot=2' in trace and 'stable frame=8' in trace, 'Wrong challenge entry')
    require(any(e.startswith('PGSD challenge round=18 ') for e in events), 'Wrong round')
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Battle_Start',
                  'CS_Battle_Bottle_Wait_Select', 'CS_Battle_Bottle_Cancel',
                  'CS_Battle_Bottle_Confirm', 'CS_Battle_Glass_Wait_Select')
    require([e for e in events if e.startswith('PGSD pause=')] ==
            ['PGSD pause=1', 'PGSD pause=0', 'PGSD pause=1'], 'Unexpected pause transitions')
    log = (folder / 'azahar.log').read_text(encoding='utf8', errors='replace')
    actions = [(int(t) - report['first_visible'], name) for t, name in re.findall(
        r'^(\d+) .*?\bPGSD phase=\w+ round=\d+ action=(\w+)', log, re.M)]
    print('Challenge actions', actions)
    commits = [(t, name) for t, name in actions if name not in ('init', 'move')]
    require([name for _, name in commits] == ['reroll', 'accept'],
            f'Expected exactly one change and one acceptance, got {commits}')
    require(1190 <= commits[0][0] < SHOTS['rerolled'] and
            3080 <= commits[1][0] < SHOTS['cups'],
            f'Bottle choices must commit on the first release: {commits}')

    lower = {name: report['frames'][str(tick)]['bottom'] for name, tick in SHOTS.items()}
    for name in ('deal', 'change', 'rerolled', 'pause', 'album', 'resumed', 'accept', 'cups'):
        require(lower[name] != BLACK_LCD, f'Missing lower screen at {name}')
    require(lower['deal'] != lower['change'], 'No change hand response')
    require(lower['pause'] == lower['back'] != lower['album'], 'Album did not return to pause')
    require(lower['album'] == lower['card_0'] == lower['album_back'] != lower['detail']
            and lower['detail']!=BLACK_LCD,'Card details or album return failed')
    require(lower['resumed'] != lower['back'] and lower['cups'] != lower['accept'],
            'Battle did not resume or show the cup choices')

    # The card backs are fixed. Compare each focus frame with the album as
    # opened, checking where the border moved without requiring a specific tint.
    def regions(name):
        with Image.open(folder / f'frame_{SHOTS[name]:05d}_bottom.png') as lcd:
            require(lcd.size == (320, 240), 'Wrong touch screen size')
            return [lcd.crop((x-20, y-33, x+20, y+33)).tobytes() for x, y in CARDS]

    original = regions('album')
    for index in range(1, len(CARDS)):
        current = regions(f'card_{index}')
        changed = [i for i, pair in enumerate(zip(original, current)) if pair[0] != pair[1]]
        require(changed == [0, index], f'Card {index} tap changed regions {changed}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=APP)
    parser.add_argument('--hold-r', action='store_true', help='Hold R when continuing the challenge')
    args = parser.parse_args()
    folder, report = capture(args.app.resolve(strict=True), args.hold_r)
    verify(folder, report)
    latest = CHECKS / ('touch-choices-hold-r-latest.json' if args.hold_r else 'touch-choices-latest.json')
    latest.write_text(json.dumps(dict(folder=str(folder), shots=SHOTS, report=report),
                                 indent=2) + '\n', encoding='utf8')
    print('PASS. One reroll, ten card targets, details, back, resume and one acceptance.')


if __name__ == '__main__':
    main()
