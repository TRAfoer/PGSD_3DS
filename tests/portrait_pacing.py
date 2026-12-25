"""Measure active portrait timing and holds on the touch_animation route."""
import argparse
import itertools
import json
from pathlib import Path


def measure(path):
    report = json.loads(path.read_bytes())
    events = report.get('report', report)['events']
    elapsed = 0
    samples = []
    pose = None
    for event in events:
        if event == 'PGSD pause=1':
            break
        if event.startswith('PGSD pose '):
            pose = list(map(int, event.split()[2:]))
        if event.startswith('PGSD frame '):
            frame = list(map(int, event.split()[2:]))
            elapsed += frame[2]
            if frame[1] in (5, 6, 7, 8, 20, 21, 22, 23):
                if pose is None:
                    raise ValueError('Missing pose timing or fallback to legacy decoder')
                samples.append((*pose, elapsed))
            pose = None
    results = []
    total_us = changes = 0
    for clip, group in itertools.groupby(samples, key=lambda r: r[0]):
        rows = list(group)
        length = rows[0][4]
        frames = [r for i, r in enumerate(rows) if r[2] != 0xffffffff and
                  (not i or r[2] != rows[i-1][2])]
        expected = rows[-1][1]+1
        if [r[2] for r in frames] != [n % length for n in range(expected)]:
            raise ValueError(f'Frame skip or reordering in clip {clip}, expected {expected} poses')
        # Include startup wait and late delivery, but stop at the final
        # requested pose. A wait for user input has no new frames to show.
        span = frames[-1][-1]-rows[0][-1]
        total_us += span
        changes += len(frames)-1
        gaps = [b[-1]-a[-1] for a,b in zip(frames, frames[1:])]
        results.append(dict(clip=clip, poses=len(frames), source_frames=length,
                            active_fps=round(1e6*(len(frames)-1)/span, 2),
                            first_pose_ms=round((frames[0][-1]-rows[0][-1])/1000, 1),
                            largest_gap_ms=round(max(gaps)/1000, 1),
                            hold_ms=round((rows[-1][-1]-frames[-1][-1])/1000, 1)))
    if len(results) != 5:
        raise ValueError('Expected five clips on the full round-18 route')
    return dict(active_fps=round(changes*1e6/total_us, 2), clips=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs='+')
    args = parser.parse_args()
    print(json.dumps({p.stem:measure(p) for p in args.reports}, indent=2))
