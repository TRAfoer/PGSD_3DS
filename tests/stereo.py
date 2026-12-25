"""Exercise the physical slider, both eyes and the single touch LCD in Old 3DS mode."""
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
from PIL import Image
from battle_touch import APP, ASSETS, CHECKS, ROOT, SHOTS, capture, verify
from challenge_flow import MENU


def views(folder, tick):
    with Image.open(folder/f'frame_{tick:05d}.png') as im:
        frame = np.asarray(im, dtype=float)
    assert np.array_equal(frame[240:, :200], frame[240:, 200:]), f'Lower LCD mismatch at {tick}'
    return frame[:240, :200], frame[:240, 200:]


def disparity(pair, box):
    # Half-width side-by-side pixels. Test both signs and vertical alignment.
    left, right = pair
    x, y, w, h = box
    crop = left[y:y+h, x:x+w]
    errors = {(dx, dy): abs(crop-right[y+dy:y+dy+h, x+dx:x+dx+w]).mean()
              for dx in range(-6, 7) for dy in range(-2, 3)}
    dx, dy = min(errors, key=errors.get)
    assert dy == 0, (box, dx, dy)
    return dx


def lounge():
    args = [sys.executable, '-B', 'tests/azahar.py', '--app', str(APP), '--assets', str(ASSETS),
            '--stereo', '100', '--shots', '160,370,810,955,1100,1240,1460,1660,1780',
            '--slider', '850:0', '--slider', '1000:50', '--slider', '1150:100',
            '--expect-exit', '--expect-audio']
    for spec in [*MENU, '1280:PADUP:190', '1510:START:30',
                 '1700:START:30', '1860:START:32', '1940:X:35']:
        args.extend(['--press', spec])
    proc = subprocess.run(args, cwd=ROOT, env=dict(os.environ, PGSD_FULL='1'),
                          stdout=subprocess.PIPE, text=True, timeout=160)
    print(proc.stdout, end='')
    proc.check_returncode()
    folder = Path(next(s.removeprefix('Run folder ') for s in proc.stdout.splitlines()
                       if s.startswith('Run folder ')))
    report = json.loads((folder/'report.json').read_bytes())
    for tick in (160, 370, 955):
        assert np.array_equal(*views(folder, tick)), tick
    for tick in (1460, 1660, 1780):
        assert not np.array_equal(*views(folder, tick)), tick
    shifts = [disparity(views(folder, t), (40, 60, 15, 55)) for t in (810, 955, 1100, 1240)]
    print('Door displacement in half-width pixels', shifts)
    assert shifts[0] == shifts[3] and shifts[1] == 0 < shifts[2] < shifts[3]
    assert [e.split()[1] for e in report['events'] if e.startswith('PGSD stereo=')] == [
        'stereo=1', 'stereo=0', 'stereo=1']
    return str(folder)


def battle(hold_r):
    folder, report = capture(APP, hold_r, shots=dict(title=165, **SHOTS), stereo=100)
    verify(folder, report)
    assert np.array_equal(*views(folder, 165))
    for tick in SHOTS.values():
        assert not np.array_equal(*views(folder, tick)), tick
    pair = views(folder, SHOTS['ready'])
    # In the old Fam Shuffle end pose a grey palm covered this part of
    # the cabinet. Both eyes should now show the normal idle silhouette.
    for eye in pair:
        roi = eye[148:184,124:149,:3]
        palm = (roi.min(axis=2)>75) & (np.ptp(roi,axis=2)<40)
        assert palm.sum()<90, f'Unexpected palm in cup selection: {palm.sum()}'
    # Score digits are fixed. The character stands behind the cups,
    # without any vertical disparity.
    board = [im[97:145, 154:188] for im in pair]
    assert board[0].std() > 5 and np.array_equal(*board)
    actor = disparity(pair, (60, 28, 77, 63))
    cups = disparity(pair, (76, 140, 43, 35))
    print('Actor and cup displacement', actor, cups)
    assert actor > cups >= 0
    return str(folder)


if __name__ == '__main__':
    runs = dict(lounge=lounge(), full=battle(False), hold_r=battle(True))
    (CHECKS/'stereo-latest.json').write_text(json.dumps(runs, indent=2), encoding='utf8')
    print('PASS: live stereo, fixed score, touch, pause, resume and exit')
