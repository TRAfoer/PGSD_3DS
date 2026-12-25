"""Capture the upper LCD for the interactive two-screen layout study."""
import json
from pathlib import Path
import sys

from animation_flow import INPUTS
from azahar import require
from battle_touch import APP, CHECKS, capture


def record(app, out, name, keys, times, times_status, times_hand=()):
    ticks = set(times)
    for start in times_status:
        ticks.update(range(start, start + 20, 2))
    for start in times_hand:
        ticks.update(range(start, start + 44, 2))
    folder, report = capture(
        app, False, shots={t: t for t in sorted(ticks)},
        presses=[*INPUTS[:-3], *keys], taps=[],
        story=dict(challenge=True, wins=17, xp=750, coins=849, seed=1235,
                   hard=True, bar_drink=True))
    events = report['events']
    require(report['exited'] and not report['memory_faults'], 'Guest exit failed')
    require([e for e in events if 'status_check=' in e] ==
            ['PGSD status_check=1', 'PGSD status_check=0'] * 2, 'Status did not return')
    require(not any('action=lock ' in e for e in events), 'Cup committed during preview')
    if name == 'known':
        require(events.count('PGSD cards resolved id=1 known=2 heat=1 limit=28') == 1,
                'Expected only the middle glass to be identified')
    for start in (*times_status, *times_hand):
        require(len({report['frames'][str(t)]['top'] for t in range(start, start+20, 2)}) >= 3,
                f'No motion at {start}')
    (out / (name + '.json')).write_text(json.dumps(
        dict(folder=str(folder), ticks=sorted(ticks))), encoding='utf8')


if __name__ == '__main__':
    out = CHECKS / 'camera-preview'
    out.mkdir(exist_ok=True)
    app = Path(sys.argv[1]) if len(sys.argv) > 1 else APP
    record(app, out, 'shots', [
        '2110:L:110', '2350:B:23', '2560:L:90',
        '2760:UP:24', '3050:START:35', '3170:X:40'],
        [2010, 2144], [2110, 2220], [2350, 2760])
    record(app, out, 'known', [
        '2110:L:180', '2440:A:25', '2540:A:25', '2640:RIGHT:25',
        '2740:A:25', '2840:A:25', '3820:L:140', '4080:RIGHT:25',
        '4180:RIGHT:25', '4460:START:35', '4580:X:40'],
        [3910, 4020, 4120, 4230], [3820, 3960])
