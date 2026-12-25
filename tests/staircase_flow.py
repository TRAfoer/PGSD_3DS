"""Verify both staircase routes with isolated pre-rolled restroom saves."""
from PIL import Image
from battle_touch import APP, PRESSES, capture
from azahar import require
from full_art_flow import check_scripts

TRIP_PENDING = 1 << 20


def run(trip):
    presses = PRESSES[:4] + ['980:RIGHT:51', '980:UP:30', '1170:A:30']
    shots = dict(restroom=900, door=1090, stairs=1250, landing=1480, after=1580)
    if trip:
        shots.update(fall=1650, death=1850, title=2050, line1=2140, line2=2300, end=2520, resume=2880)
        presses += ['2070:A:26', '2230:A:26', '2380:A:26', '2700:A:26']
    else:
        presses += ['2240:START:35', '2360:X:40']
    taps = ['3010:160:201:30', '3130:160:138:30'] if trip else []
    path, report = capture(APP, False, shots=shots, presses=presses, taps=taps,
                           story=dict(search=True, lost=True, seed=1224, coins=100,
                                      inspected=TRIP_PENDING if trip else 0))
    events = report['events']
    print(path)
    print([e for e in events if 'PGSD event' in e or 'PGSD story' in e][-15:])
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Search_DoorToBar')
    require(not report['memory_faults'] and report['exited'], 'Abnormal exit')
    require(not any('story interrupted' in e for e in events), 'Script interrupted')
    if trip:
        require('PGSD return title' in events, 'Ending did not return to the title')
        for key in ('line1', 'line2'):
            with Image.open(path / f'frame_{shots[key]:05d}_top.png') as frame:
                require(frame.convert('L').getextrema()[1] > 128, 'Dialogue hidden by fade')
        require(report['frames'][str(shots['line1'])]['top'] != report['frames'][str(shots['line2'])]['top'],
                'Missing second dialogue')
    require(len({report['frames'][str(t)]['top'] for t in shots.values()}) >= 5,
            'Expected distinct restroom, door, stairs and transition frames')


if __name__ == '__main__':
    run(False)
    run(True)
