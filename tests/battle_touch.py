"""Exercise the dual-touch release using a private story battle checkpoint."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageStat

from azahar import PROFILE_DIR, require
from full_art_flow import ASSETS, BUILD, ROOT, check_scripts
from story_fixture import write_story

CHECKS = BUILD / 'checks'
APP = CHECKS / 'dual-touch' / 'PGSD_3DS.3dsx'
STANDALONE = os.getenv('PGSD_STANDALONE_CXI')
if STANDALONE:
    APP = Path(STANDALONE).resolve(strict=True)
PRESSES = ['30:A:25', '110:DOWN:28', '200:A:32', '285:A:28', '770:A:30',
           '1700:START:35', '1820:START:35', '2430:START:35', '2550:X:40']
# Adjacent pointer intervals represent one continuous touch. The first starts
# during the shuffle and ends on the right cup after input becomes available.
# The second drags from the middle cup to the right and back, ending on the right without lifting.
# The Glass_Wait_Select line plays while cup selection is already active.
TAPS = ['850:160:108:145', '995:250:108:315',
        '1370:160:108:32', '1402:250:108:32', '1434:160:108:32', '1466:250:108:84',
        '2050:250:108:40']
SHOTS = dict(bottles=700, shuffle=875, ready=1350, dragged=1459, focused=1640,
             pause=1770, resumed=1890, before_tap=2020, locked=2270)


def capture(app, hold_r, *, shots=SHOTS, presses=PRESSES, taps=TAPS, story=None, stereo=None, new_3ds=False):
    cmd = [sys.executable, '-B', str(ROOT / 'tests/azahar.py'), '--app', str(app),
           '--shots', ','.join(map(str, shots.values())),
           '--expect-audio', '--expect-change', '--expect-exit']
    env=dict(os.environ, PGSD_FULL='1')
    if STANDALONE:
        env.pop("PGSD_ASSET_DIR", None)
        assert app.resolve()==APP and APP.suffix=='.cxi'
    else:
        cmd.extend(['--assets', str(ASSETS)])
    if new_3ds:
        cmd.append('--new-3ds')
    if stereo is not None:
        cmd.extend(['--stereo', str(stereo)])
    for spec in presses + (['180:R:95'] if hold_r else []):
        cmd.extend(['--press', spec])
    for spec in taps:
        cmd.extend(['--tap', spec])
    CHECKS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CHECKS) as tmp:
        write_story(tmp, **{'search':False, **(story or {})})
        run = subprocess.run([*cmd, '--import-story', tmp], cwd=ROOT, text=True,
                             env=env, timeout=210,
                             stdout=subprocess.PIPE)
    print(run.stdout, end='', flush=True)
    run.check_returncode()
    folder = next(Path(s.removeprefix('Run folder ')) for s in run.stdout.splitlines()
                  if s.startswith('Run folder '))
    if STANDALONE:
        assert not os.path.lexists(folder / PROFILE_DIR / 'assets')
    return folder, json.loads((folder / 'report.json').read_bytes())


def verify(folder, report):
    events = report['events']
    require(report['exited'] and not report['memory_faults'] and 'PGSD exit' in events,
            'Expected clean guest exit')
    trace = (folder / PROFILE_DIR / 'entry.log').read_text()
    require('mode=full slot=1' in trace and 'stable frame=8' in trace, 'Wrong story entry')
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Battle_Start',
                  'CS_Battle_Bottle_Wait_Select', 'CS_Battle_Bottle_Confirm',
                  'CS_Battle_Glass_Wait_Select', 'CS_Battle_Glass_Selected', 'CS_Battle_Cheers')
    require([e for e in events if e.startswith('PGSD pause=')] ==
            ['PGSD pause=1', 'PGSD pause=0', 'PGSD pause=1'], 'Expected pause, resume and exit menu')

    # Raw Azahar messages use absolute run ticks. Compare the battle events
    # against pointer releases relative to the first visible LCD frame.
    log = (folder / 'azahar.log').read_text(encoding='utf8', errors='replace')
    timed = [(int(t) - report['first_visible'], e)
             for t, e in re.findall(r'^(\d+) .*?\bPGSD (phase=.*|event start=.*)$', log, re.M)]
    waiting = [t for t, e in timed if 'event start=CS_Battle_Glass_Wait_Select ' in e]
    require(len(waiting) == 1 and 850 < waiting[0] < 1070,
            f'Test gesture did not span the shuffle transition: {waiting}')
    # The camera can now accept a cup even as the first-turn voice starts.
    panels = [int(t)-report['first_visible'] for t in
              re.findall(r'^(\d+) .*?\bPGSD touch panel=0 phase=1 ', log, re.M)]
    require(panels and 0 <= panels[0]-waiting[0] < 12,
            f'Cup input blocked by dialogue after shuffle: {waiting}, {panels}')
    actions = [(t, e) for t, e in timed if e.startswith('phase=')]
    print('Battle inputs', actions)
    require(sum('action=accept ' in e for _, e in actions) == 1, 'Expected one deal')
    require(not any(re.search(r'action=(cancel|reroll|peek|next|restart)\b', e)
                    for _, e in actions), 'Unexpected battle action')
    moves = [(t, e) for t, e in actions if 'action=move ' in e]
    require(moves and 1402 <= moves[0][0] < SHOTS['focused'] and
            'focus=2 ' in moves[-1][1] and all('pick=-1 ' in e for _, e in moves),
            f'Drag leaked through shuffle or failed to settle on right cup: {moves}')
    locks = [(t, e) for t, e in actions if 'action=lock ' in e]
    require(len(locks) == 1 and 2090 <= locks[0][0] < SHOTS['locked'] and
            'phase=reveal ' in locks[0][1] and 'pick=2 ' in locks[0][1],
            f'Expected one right-cup lock on a single tap after resume: {locks}')

    frames = report['frames']
    lower = {key: frames[str(tick)]['bottom'] for key, tick in SHOTS.items()}
    for name in ('ready', 'dragged', 'focused', 'resumed', 'before_tap'):
        with Image.open(folder / f'frame_{SHOTS[name]:05d}_bottom.png') as lcd:
            scale = 2 if 'right' in frames[str(SHOTS[name])] else 1
            require(lcd.size == (320 // scale, 240), 'Wrong touch LCD size')
            for x in (70, 160, 250):
                region = lcd.crop(((x - 32)//scale, 70, (x + 32)//scale, 146)).convert('L')
                require(ImageStat.Stat(region).stddev[0] > 3, f'Blank slider marker at {x} during {name}')
    require(lower['dragged'] != lower['focused'], 'Right-cup focus not visible')
    require(lower['pause'] not in (lower['focused'], lower['resumed']), 'Pause did not replace cups')
    require(frames[str(SHOTS['focused'])]['top'] != frames[str(SHOTS['locked'])]['top'],
            'Upper screen did not advance after cup selection')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=APP)
    parser.add_argument('--hold-r', action='store_true', help='Hold R when continuing the story')
    args = parser.parse_args()
    folder, report = capture(args.app.resolve(strict=True), args.hold_r)
    verify(folder, report)
    latest = CHECKS / ('battle-touch-hold-r-latest.json' if args.hold_r else 'battle-touch-latest.json')
    latest.write_text(json.dumps(dict(folder=str(folder), shots=SHOTS, report=report),
                                 indent=2) + '\n', encoding='utf8')
    print('PASS. Shuffle guard, slider drag, pause reset and single right-cup lock.')


if __name__ == '__main__':
    main()
