"""Overflow after drinking two special bottles. Exercise both LCDs and the real input router."""
from azahar import require
from battle_touch import APP, PRESSES, capture


def play(touch):
    # Two unlocked spirits and seed 1240 give a basic + a special on each
    # drink. Never inject hand contents or bypass the normal draw sequence.
    presses = [*PRESSES[:5], '1450:A:25', '2600:A:25', '4250:A:30',
               '5800:X:28', '6100:A:28', '6200:RIGHT:28', '6300:A:28',
               '6500:B:28', '6750:L:92', '6785:X:20', '6900:START:28', '7000:START:28',
               '7400:START:30', '7520:X:40']
    taps = ['3900:267:211:25', '5700:48:110:28', '5900:48:110:28',
            '6400:250:110:28', '6600:110:110:28', '6700:250:110:28']
    if touch:
        taps.append('7100:267:211:28')
    else:
        presses.append('7100:X:28')
    shots = dict(empty=5650, one=5750, denied=5850, undone=5950, two=6350,
                 cleared=6550, marked=6740, preview=6800, ready=6870, resumed=7060, returned=7250, closing=7620)
    _, report = capture(APP, False, shots=shots, presses=presses, taps=taps,
                        story=dict(seed=1240, souls=0x11))
    events = report['events']
    require([e for e in events if e.startswith('PGSD cards mark ')] ==
            [f'PGSD cards mark mask={mask} need=2' for mask in (1, 0, 1, 3, 2, 10)],
            'Unexpected toggle, over-selection or clear')
    require([e for e in events if e.startswith('PGSD cards discard ')] ==
            ['PGSD cards discard mask=10 left=2'], 'Expected one discard of slots 2 and 4')
    require(len([e for e in events if 'action=accept ' in e]) == 2, 'Discard accepted the next offer')
    overflow = events.index('PGSD cards overflow turn=3 need=2')
    commit = events.index('PGSD cards discard mask=10 left=2')
    next_turn = [i for i,e in enumerate(events) if 'phase=group round=3 action=next' in e]
    offers = [i for i,e in enumerate(events) if 'event start=CS_Battle_Bottle_Wait_Select ' in e]
    require(len(next_turn) == 1 and len(offers) == 3 and
            offers[1] < next_turn[0] < overflow < commit < offers[2],
            'Bottle selection overlapped discard')
    lcd = {name: report['frames'][str(tick)]['bottom'] for name, tick in shots.items()}
    require(lcd['empty'] == lcd['undone'] != lcd['one'] == lcd['denied'],
            'Touch did not toggle cleanly or early confirmation changed the hand')
    require(lcd['marked']==lcd['ready']!=lcd['preview'], 'L preview changed discard marks')
    require(lcd['two'] != lcd['cleared'] and lcd['ready'] != lcd['returned'],
            'Missing selection feedback or stuck in discard')
    require(not report['memory_faults'] and report['exited'], 'Abnormal guest exit')
    print('PASS. Batch discard via', 'touch' if touch else 'X')


if __name__ == '__main__':
    play(True)
    play(False)
