"""Exercise the two-LCD menu build on Azahar with a private round-18 save."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from azahar import BLACK_LCD, PROFILE_DIR, require
from full_art_flow import ASSETS, BUILD, ROOT, check_scripts
from story_fixture import write_challenge

CHECKS = BUILD / 'checks'
APP = CHECKS / 'dual-menu' / 'PGSD_3DS.3dsx'

# A in a separate press after choosing Continue skips its voice line.
# Leave the actual deal untouched so the upper-screen comparison is repeatable.
PRESSES = [
    (30, 'A'), (110, 'DOWN'), (200, 'DOWN'), (290, 'A'),
    (390, 'DOWN'), (490, 'A'), (590, 'LEFT'), (690, 'RIGHT'), (790, 'B'),
    (890, 'UP'), (990, 'A'), (1100, 'A'),
    (1700, 'START'), (1820, 'A'), (1920, 'RIGHT'), (2020, 'B'),
    (2120, 'DOWN'), (2220, 'A'), (2320, 'LEFT'), (2420, 'DOWN'), (2520, 'B'),
    (2620, 'B'), (2780, 'START'), (2880, 'UP'), (2980, 'UP'),
    (3080, 'A'), (3180, 'LEFT'), (3280, 'A'),
]
SHOTS = {
    'opening': 20, 'title_new': 85, 'title_continue': 165, 'title_challenge': 255,
    'continue': 350, 'new': 450, 'overwrite_no': 550, 'overwrite_yes': 650,
    'cancel': 850, 'continue_again': 950, 'game': 1620, 'pause': 1770,
    'tricks': 1880, 'tricks_right': 1980, 'pause_again': 2080, 'sound_row': 2180,
    'sound': 2280, 'quieter': 2380, 'effects': 2480, 'sound_cancel': 2580,
    'resumed': 2710, 'pause_reset': 2840, 'resume_row': 2940, 'quit_row': 3040,
    'quit_no': 3140, 'quit_yes': 3240,
}


def capture(app, hold_r):
    cmd = [sys.executable, '-B', str(ROOT / 'tests/azahar.py'), '--app', str(app),
           '--assets', str(ASSETS), '--shots', ','.join(map(str, SHOTS.values())),
           '--expect-audio', '--expect-change', '--expect-exit']
    for tick, key in PRESSES:
        cmd.extend(['--press', f'{tick}:{key}:30'])
    if hold_r:
        cmd.extend(['--press', '965:R:95'])
    with TemporaryDirectory(dir=CHECKS) as tmp:
        write_challenge(tmp, wins=17, xp=750, coins=849, hard=True, bar_drink=True)
        result = subprocess.run([*cmd, '--import-story', tmp], cwd=ROOT, text=True,
                                stdout=subprocess.PIPE, timeout=210, env=dict(os.environ, PGSD_FULL='1'))
    print(result.stdout, end='', flush=True)
    result.check_returncode()
    folder = next(Path(s.removeprefix('Run folder ')) for s in result.stdout.splitlines()
                  if s.startswith('Run folder '))
    return folder, json.loads((folder / 'report.json').read_bytes())


def picture(folder, name):
    # Measure brightness and normalized edge contrast separately. Dimming
    # preserves edge contrast while a reduced-resolution pass would lose it.
    with Image.open(folder / f'frame_{SHOTS[name]:05d}_top.png') as lcd:
        scene = np.asarray(lcd.convert('L').crop((45, 18, 355, 170)), dtype=float)
    require(scene.std() > 3, f'Blank upper screen at {name}')
    detail = sum(np.abs(np.diff(scene, n=2, axis=i)).mean() for i in (0, 1)) / scene.std()
    return dict(mean=float(scene.mean()), detail=float(detail))


def lower_region(folder, tick, bounds):
    """Compare fixed controls independently of the current hand animation frame."""
    with Image.open(folder / f'frame_{tick:05d}_bottom.png') as lcd:
        require(lcd.size == (320, 240), f'Wrong lower LCD size at {tick}')
        return lcd.crop(bounds).convert('RGB').tobytes()


def check_offer_focus(folder, tick):
    # Hand motion changes the exact caption locations. Count the original
    # highlighted brush on either side, leaving the hand-check area out.
    with Image.open(folder / f'frame_{tick:05d}_bottom.png') as lcd:
        rgb = np.asarray(lcd.convert('RGB'))
    pink = (rgb[:, :, 0] > 175) & (rgb[:, :, 1] < 90)
    left, right = (pink[135:233, x-55:x+55].sum() for x in (65, 255))
    require(right > 150 and right > 2*left, f'Wrong bottle focus at {tick}: {left}, {right}')


def memory_sample(events, trace):
    """Free linear bytes at repeatable points in the same round-18 deal."""
    checkpoints = {'scene': 'PGSD original scene=1 ', 'ui': 'PGSD original ui=1 ',
                   'begin': 'PGSD begin ', 'frame_1': 'world queue complete frame=1 ',
                   'frame_8': 'stable frame=8 '}
    values = {}
    for name, marker in checkpoints.items():
        lines = trace.splitlines() if name.startswith('frame_') else events
        matches = [int(m[1]) for line in lines if marker in line
                   and (m := re.search(r'\blinear=(\d+)', line))]
        require(len(matches) == 1, f'Missing or ambiguous linear memory sample at {name}')
        values[name] = matches[0]
    print('Free linear bytes', values, f"({values['frame_8']/2**20:.2f} MiB at frame 8)")
    return values


def verify(folder, report, touch=False):
    events = report['events']
    require(report['exited'] and not report['memory_faults'] and 'PGSD exit' in events, 'Exit failed')
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Battle_Start',
                  'CS_Battle_Bottle_Wait_Select')
    require(any(e.startswith('PGSD challenge round=18 ') for e in events), 'Wrong save or overwrite')
    trace = (folder / PROFILE_DIR / 'entry.log').read_text()
    require('mode=full slot=2' in trace and 'stable frame=8' in trace, 'Entry incomplete')
    memory = memory_sample(events, trace)
    require([e for e in events if e.startswith('PGSD pause=')] ==
            ['PGSD pause=1', 'PGSD pause=0', 'PGSD pause=1'], 'Unexpected pause transitions')
    require([e for e in events if e.startswith('PGSD volume ')] == [
        'PGSD volume master=95 se=100 music=100 voice=100',
        'PGSD volume master=100 se=100 music=100 voice=100'], 'Volume adjustment or rollback failed')
    require(not any(e.startswith('PGSD phase=') and 'action=init ' not in e for e in events),
            'Menu input altered the deal')

    bottom = {name: report['frames'][str(tick)]['bottom'] for name, tick in SHOTS.items()}
    for name, digest in bottom.items():
        if name == 'opening' or (not touch and name in ('game', 'resumed')):
            require(digest == BLACK_LCD, f'Menu remained on lower screen at {name}')
        else:
            with Image.open(folder / f'frame_{SHOTS[name]:05d}_bottom.png') as lcd:
                require(lcd.size == (320, 240) and np.asarray(lcd.convert('L')).std() > 3,
                        f'Missing lower menu at {name}')
    if touch:
        # The header and challenge totals must survive a pause. WB_Choise's
        # looping hand frames below y=120 are allowed to keep moving.
        fixed = (28, 0, 292, 112)
        before, after, paused = (lower_region(folder, SHOTS[n], fixed)
                                 for n in ('game', 'resumed', 'pause'))
        require(before == after != paused, 'Deal header or challenge values failed to resume')
        for name in ('game', 'resumed'):
            check_offer_focus(folder, SHOTS[name])
    for group in [('title_new', 'title_continue', 'title_challenge'),
                  ('continue', 'new', 'overwrite_no', 'overwrite_yes'),
                  ('pause', 'tricks', 'tricks_right', 'sound_row', 'resume_row', 'quit_row'),
                  ('sound', 'quieter', 'effects'), ('quit_no', 'quit_yes')]:
        require(len({bottom[name] for name in group}) == len(group), f'Missing focus change in {group}')

    for name, yes in [('overwrite_no', False), ('overwrite_yes', True),
                      ('quit_no', False), ('quit_yes', True)]:
        with Image.open(folder / f'frame_{SHOTS[name]:05d}_bottom.png') as lcd:
            rgb = np.asarray(lcd.convert('RGB'))
        pink = (rgb[:,:,0] > 175) & (rgb[:,:,1] < 90)
        # Match the actual filled area of the 200x35 focus brush, not just
        # the page digest (the title movie can also change that digest).
        rows = [pink[y:y+35,60:260].sum() for y in (120, 163)]
        require(rows[0 if yes else 1] > 5000 and rows[1 if yes else 0] < 200,
                f'Wrong confirmation size or default focus at {name}: {rows}')
    metrics = {name: picture(folder, name) for name in ('game', 'pause', 'sound', 'resumed')}
    print('Upper LCD luminance and detail', metrics)
    for name in ('pause', 'sound'):
        for ref in ('game','resumed'):
            ratio = metrics[name]['mean'] / metrics[ref]['mean']
            edges = metrics[name]['detail'] / metrics[ref]['detail']
            require(.34 < ratio < .56 and .75 < edges < 1.3,
                    f'Expected sharp dimmed picture during {name}: brightness {ratio}, edges {edges}')
    require(abs(metrics['pause']['mean']-metrics['sound']['mean']) < 1,
            'Holding or changing a menu accumulated darkness')
    return metrics, memory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path)
    parser.add_argument('--battle-touch', action='store_true', help='Check the optional lower battle panel')
    parser.add_argument('--hold-r', action='store_true', help='Hold R when continuing the challenge')
    parser.add_argument('--min-linear-mib', type=float, help='Required free linear MiB at entry frame 8')
    args = parser.parse_args()
    variant = 'dual-touch' if args.battle_touch else 'dual-menu'
    app = args.app or (CHECKS / variant / APP.name)
    folder, report = capture(app.resolve(strict=True), args.hold_r)
    metrics, memory = verify(folder, report, args.battle_touch)
    if args.min_linear_mib is not None:
        require(memory['frame_8'] >= args.min_linear_mib * 2**20, 'Free linear memory below target')
    latest = CHECKS / (variant + ('-hold-r-latest.json' if args.hold_r else '-latest.json'))
    latest.write_text(json.dumps(dict(folder=str(folder), shots=SHOTS, detail=metrics,
                                      free_linear_bytes=memory, report=report),
                                 indent=2) + '\n', encoding='utf8')
    print('PASS. Lower menus, large confirmations, D-pad, dimming, resumed deal and confirmed exit.')


if __name__ == '__main__':
    main()
