"""Summarize PGSD_FRAME_PROFILE guest timings on the touch_animation route."""
import argparse
import json
from pathlib import Path

import numpy as np


def summarize(path):
    events = json.loads(path.read_bytes())
    events = events.get('report', events)['events']
    frames = []
    for event in events:
        if event == 'PGSD pause=1':
            break
        if event.startswith('PGSD frame '):
            frames.append([int(x) for x in event.split()[2:]])
    if len(frames) < 2:
        raise ValueError('Use a PGSD_FRAME_PROFILE=1 build with tests/touch_animation.py')
    data = np.asarray(frames, dtype=np.int64)
    # Each loop measures time since the previous loop. Attribute that
    # interval to the state which produced the frame, never wrap at EOF.
    states = data[:-1, 1]
    dt = data[1:, 2] / 1000
    portrait = data[:, 11]
    changes = (portrait[1:] != portrait[:-1]) & (portrait[1:] != 0xffffffff) & (portrait[:-1] != 0xffffffff)
    summary = {}
    for phase, ids in [('playing', [5, 6, 7, 8, 20, 21, 22, 23]), ('shuffle', [20]),
                       ('cheers', [6]), ('drink', [7])]:
        mask = np.isin(states, ids)
        times = dt[mask]
        if not len(times):
            raise ValueError(f'Missing phase {phase}')
        summary[phase] = dict(frames=len(times), seconds=round(times.sum()/1000, 2),
                              mean_fps=round(1000/times.mean(), 1),
                              p95_ms=round(float(np.percentile(times, 95)), 1),
                              worst_ms=round(float(times.max()), 1),
                              over_50ms=int((times > 50).sum()),
                              portrait_changes_per_second=round(float(1000*changes[mask].sum()/times.sum()), 1))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs='+')
    args = parser.parse_args()
    print(json.dumps({str(p): summarize(p) for p in args.reports}, indent=2))
