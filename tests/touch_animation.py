"""Verify that WB_Choise moved to the touch LCD and in-world hands stayed above."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from animation_flow import INPUTS
from azahar import PROFILE_DIR, require
from battle_touch import APP, CHECKS
from full_art_flow import ASSETS, ROOT, check_scripts
from story_fixture import write_challenge


# Same saved deal and physical inputs as animation_flow. Cover several slices of
# the short response clips, rather than assuming the first paint after a press.
SHOTS = {
    'wait_right': (920, 980, 1020),
    'wait_left': (1070, 1090, 1110),
    'no': tuple(range(1130, 1200, 7)),
    'wait_again': (1420, 1450, 1480),
    'yes': tuple(range(1496, 1544, 6)),
    'pick': (1990, 2120),
    'pickup': (2160, 2180, 2200, 2220),
    'cheers': (2260, 2310, 2350),
    # Clip duration varies. Resolve the actual tally and reward frames using
    # guest event timestamps, relative to the first visible LCD.
    'result': tuple(range(2470,2961,5)),
}


def capture(app, hold_r):
    ticks = ','.join(str(t) for group in SHOTS.values() for t in group)
    cmd = [sys.executable, '-B', str(ROOT/'tests/azahar.py'), '--app', str(app),
           '--assets', str(ASSETS), '--shots', ticks, '--expect-audio', '--expect-change', '--expect-exit']
    for spec in INPUTS + (['365:R:95'] if hold_r else []):
        cmd.extend(['--press', spec])
    CHECKS.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CHECKS) as tmp:
        write_challenge(tmp, wins=17, xp=750, coins=849, seed=1234, hard=True, bar_drink=True)
        run = subprocess.run([*cmd, '--import-story', tmp], cwd=ROOT, text=True,
                             env=dict(os.environ, PGSD_FULL='1'), timeout=210,
                             stdout=subprocess.PIPE)
    print(run.stdout, end='', flush=True)
    run.check_returncode()
    folder = next(Path(s.removeprefix('Run folder ')) for s in run.stdout.splitlines()
                  if s.startswith('Run folder '))
    return folder, json.loads((folder/'report.json').read_bytes())


def hand_masks(folder, tick, lcd):
    # The old upper-LCD WB_Choise has a mauve glove with white highlights and a
    # hot-pink ribbon. Exclude the centre of the scene and the bright windows.
    # Broad colour bands tolerate RGBA4 quantization and filtered edges.
    with Image.open(folder/f'frame_{tick:05d}_{lcd}.png') as image:
        rgb = np.asarray(image.convert('RGB'), dtype=np.int16)
    sides = np.stack((rgb[117:, :108], rgb[117:, -108:]))
    r, g, b = np.moveaxis(sides, -1, 0)
    white = (r > 205) & (g > 205) & (b > 205) & (abs(r-g) < 18)
    mauve = ((r > 115) & (r < 195) & (g > 100) & (g < 172) &
             (r-g > 10) & (r-g < 30) & (b-g > 8) & (b-g < 26))
    pink = (r > 195) & (g < 80) & (b > 44) & (b < 145)
    return white | mauve, pink


def check_score_board(folder,tally):
    def read(tick):
        with Image.open(folder/f'frame_{tick:05d}_top.png') as image:
            return np.asarray(image.convert('RGB'), dtype=np.int16)

    # The saved challenge starts at 1/63 and 1/28. Inspect both labels,
    # current values and limits in the right margin of both camera rigs.
    for tick in (980,1990):
        wide=read(tick).min(axis=2)>140
        for x in (324,359):
            require(wide[87:101,x-15:x+15].sum()>18, f'Missing column name at {x}')
            require(wide[102:123,x-6:x+6].sum()>24, f'Missing current value at {x}')
            for start in (x-8,x):
                require(wide[127:144,start:start+8].sum()>10, f'Obscured limit at {start}')
        require(wide[148:176,311:337].sum()>80, 'Missing unlit rule sticker')
        require(wide[86:136,19:73].sum()<15,'Duplicated score on the left')

    # Two equal drinks produce different levels because the limits differ.
    # The player column counts after FEMME. Neither limit should move.
    shots=np.stack([read(tick) for tick in tally])
    bright=shots.min(axis=3)>140
    red,green,blue=np.moveaxis(shots,-1,0)
    left=((red>165)&(red>green+12)&(blue>130))[:,158:186,210:217].sum(axis=(1,2))
    right=((green>165)&(green>red+12)&(blue>130))[:,147:190,317:325].sum(axis=(1,2))
    require(left[-1]>20 and right[-1]>left[-1] and right[-1]>right[0]+25,
            f'Liquid levels did not follow tally {left}, {right}')
    # After both values settle, colour should still move inside the liquid.
    liquid=shots[-3:,166:188,319:323]
    require(np.ptp(liquid,axis=0).max(axis=2).mean()>5, 'Frozen flow texture')
    require(liquid[:,-5:,:,0].mean()>liquid[:,:5,:,0].mean()+25, 'Missing base glow')
    for x in (228,273):
        fixed=bright[:,134:154,x:x+27].sum(axis=(1,2))
        require(fixed.min()>50 and np.ptp(fixed)<8, f'Limit moved at {x}: {fixed}')
    print('Score board tally, pink and mint pixels',left.tolist(),right.tolist())


def verify(folder, report):
    events = report['events']
    require(report['exited'] and not report['memory_faults'] and 'PGSD exit' in events, 'Guest fault or exit')
    trace = (folder/PROFILE_DIR/'entry.log').read_text()
    require("mode=full slot=2" in trace, 'Wrong release entry')
    require(any(e.startswith('PGSD challenge round=18 ') for e in events), 'Wrong challenge checkpoint')
    check_scripts(events, 'CS_Battle_Bottle_Wait_Select', 'CS_Battle_Bottle_Cancel',
                  'CS_Battle_Bottle_Confirm', 'CS_Battle_Glass_Wait_Select',
                  'CS_Battle_Glass_Selected', 'CS_Battle_Cheers', 'CS_Battle_Judge_Start')
    actions = [e.split('action=')[1].split()[0] for e in events if e.startswith('PGSD phase=')]
    expected = ['reroll', 'accept', 'lock', 'settle']
    require([a for a in actions if a in expected] == expected, f'Unexpected battle commits {actions}')

    masks = {group: {lcd: np.stack([hand_masks(folder, tick, lcd) for tick in ticks])
                     for lcd in ('top', 'bottom')} for group, ticks in SHOTS.items()}
    # Each matrix is [sample, hand or ribbon, left or right].
    area = {group: {lcd: data.sum(axis=(-1, -2)) for lcd, data in panels.items()}
            for group, panels in masks.items()}
    for group, side in [('wait_right', 1), ('wait_left', 0), ('wait_again', 1)]:
        panel = area[group]['bottom']
        hand, ribbon = np.median(panel, axis=0)
        print(group, 'lower hands', hand.tolist(), 'ribbons', ribbon.tolist())
        # Historical unscaled hand areas were ~4,000 pixels per side. Allow
        # substantial reflow, but a text-only button cannot count as a hand.
        require(hand.min() > 600, f'{group}: missing lower waiting hand')
        require(ribbon[side] > 180 and ribbon[side] > 2*ribbon[1-side],
                f'{group}: focused ribbon did not follow the selected hand')

    for group, side, rest in [('no', 0, 'wait_left'), ('yes', 1, 'wait_again')]:
        idle = masks[rest]['bottom'][:, 0, side]
        baseline = idle.sum(axis=(-1, -2)).mean()
        response = masks[group]['bottom'][:, 0, side]
        # Ignore samples after the hand has left. Blanking the LCD on a
        # disabled-input frame must never pass as a confirmation animation.
        visible = response[response.sum(axis=(-1, -2)) > baseline*.2]
        require(len(visible) >= 2, f'{group}: lower gesture disappeared on confirmation')
        idle_change = (idle ^ idle[0]).sum(axis=(-1, -2)).max()
        motion = (visible ^ idle[0]).sum(axis=(-1, -2)).max()
        print(group, 'rest/response silhouette change', int(idle_change), int(motion))
        require(motion > idle_change + baseline*.12, f'{group}: only the waiting pose remained')

    offers = np.concatenate([area[k]['top'] for k in ('wait_right', 'wait_left', 'no', 'wait_again', 'yes')])
    # After migration these corners are mostly the dark tavern surface.
    require(offers[:, 0].max() < 500 and offers[:, 1].max() < 200,
            f'Upper LCD still shows a choice hand or ribbon: {offers.max(axis=0)}')
    before = area['pick']['top'][:, 0, 1].max()
    for group in ('pickup', 'cheers'):
        above = area[group]['top'][:, 0, 1].max()
        below = area[group]['bottom'][:, 0, 1].max()
        print(group, 'right hand, upper/lower', int(above), int(below))
        require(above > before + 700 and above > 2*below,
                f'{group}: missing upper-scene hand or hand duplicated below')
    log=(folder/'azahar.log').read_text(encoding='utf8',errors='replace').splitlines()
    def event_tick(key):
        return next(int(line.split()[0]) for line in log if key in line)-report['first_visible']
    def sample(t):
        return min(SHOTS['result'],key=lambda v:abs(t-v))
    reveal=event_tick('PGSD cards reveal')
    next_turn=event_tick('action=next ')
    require(148<=next_turn-reveal<=155, 'Expected a 2.5 second draw')
    judge=event_tick('PGSD tally from=')
    check_score_board(folder,[sample(judge+t) for t in (6,24,45,70)]+
                             [sample(reveal+t) for t in (-21,-14,-8)])
    draw=[sample(reveal+t) for t in (24,54,113,195)]
    require(events.count('PGSD cards reveal kept=1 gained=1 source=0')==1, 'Wrong draw')
    require(actions.count('next')==1, 'Draw must advance once')
    def pixels(t,lcd):
        with Image.open(folder/f'frame_{t:05d}_{lcd}.png') as im:
            return np.asarray(im.convert('RGB'),dtype=np.int16)
    top=pixels(980,'top')
    lower=pixels(980,'bottom')
    def ribbon(a):
        r,g,b=a.transpose(2,0,1)
        return ((r>170)&(g<100)&(b>55)).sum()
    require(ribbon(top[164:178,130:270])>600 and ribbon(lower[52:66,90:230])<100,
            'Challenge bonus should only be below the upper bottle rack')
    cup,face,hand,offer=[pixels(t,'bottom') for t in draw]
    require((cup[61:119,137:183].min(2)>160).sum()>350, 'Missing reward glass')
    require(face[50:132,137:183].std()>32 and hand[50:132,137:183].std()<16,
            'Reward never turned into a card or never moved')
    require(np.array_equal(cup[145:205,120:149],hand[145:205,120:149]),
            'Old card moved during reveal')
    require(hand[145:205,169:204].std()>30 and offer[145:205,169:204].std()>20,
            'Missing new card or next offer')
    for t in draw[:3]:
        require((pixels(t,'top')[86:144,313:380].min(2)>140).sum()>100,
                'Camera stayed in tally close-up during the draw')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, default=APP)
    parser.add_argument('--hold-r', action='store_true')
    args = parser.parse_args()
    folder, report = capture(args.app.resolve(strict=True), args.hold_r)
    verify(folder, report)
    name = 'touch-animation-hold-r-latest.json' if args.hold_r else 'touch-animation-latest.json'
    (CHECKS/name).write_text(json.dumps(dict(folder=str(folder), shots=SHOTS, report=report), indent=2)+'\n',
                             encoding='utf8')
    print('PASS. Choice hands and ribbons below, pickup and cheers above, one completed deal.')


if __name__ == '__main__':
    main()
