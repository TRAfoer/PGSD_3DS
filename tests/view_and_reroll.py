"""Test drag ownership and the actual story wallet through the packaged UI."""
from battle_touch import APP, PRESSES, capture


def run():
    _, report = capture(APP, False, story=dict(coins=30, seed=1234),
                        shots=dict(before=680, free=1040, paid=1420, empty=1800, denied=2110, cups=2740),
                        presses=PRESSES[:4]+['2900:START:35', '3010:X:40'],
                        taps=[f'{t}:53:182:30' for t in (720,1100,1480,1860)] + ['2210:266:182:30'])
    assert report['exited'] and not report['memory_faults']
    costs = [e for e in report['events'] if e.startswith('PGSD reroll=')]
    assert costs == ['PGSD reroll=1 cost=0 coins=30', 'PGSD reroll=2 cost=10 coins=20',
                     'PGSD reroll=3 cost=20 coins=0'], costs
    assert sum('action=accept ' in e for e in report['events']) == 1
    print('PASS. One tap per offer, free then 10/20, no extra reroll at zero.')

    _, report = capture(APP, False, story=dict(search=True, seed=1),
                        shots=dict(before=920, side=1070, back=1220, menu=1380),
                        presses=PRESSES[:4]+['1450:X:40'],
                        taps=['940:240:110:25','965:80:110:30',
                              '1090:80:110:25','1115:240:110:30','1280:24:18:28'])
    assert report['exited'] and not report['memory_faults']
    assert [e for e in report['events'] if e.startswith('PGSD pause=')] == ['PGSD pause=1']
    # The view crosses the stool prompt boundary, then returns to the same button.
    lcd = [report['frames'][str(t)]['bottom'] for t in (920,1070,1220)]
    assert lcd[0] == lcd[2] != lcd[1]
    print('PASS. Drag both directions then use the menu button.')


if __name__ == '__main__':
    run()
