"""Check that the New 3DS C-Stick can target the same mirror as the D-pad."""
from battle_touch import APP, PRESSES, capture


def visit(new_3ds, stick):
    prefix = 'C' if stick else ''
    presses = PRESSES[:4] + [
        f'700:{prefix}LEFT:92', f'755:{prefix}UP:27', '845:PADUP:8',
        f'975:{prefix}RIGHT:92', f'1030:{prefix}DOWN:27',
        '1210:START:35', '1410:X:40']
    shots = dict(bar=630, turn=750, mirror=820, approach=942, back=1100, pause=1310)
    _, report = capture(APP, False, shots=shots, presses=presses, taps=[],
                        story=dict(search=True, wins=3, seed=23, coins=500),
                        new_3ds=new_3ds)
    assert report['exited'] and not report['memory_faults']
    assert 'PGSD exit' in report['events']
    assert ('PGSD focus WallMirror' in report['events']) == (new_3ds or not stick)
    print('PASS', report['settings']['citra_is_new_3ds'], 'C-Stick' if stick else 'D-pad')


if __name__ == '__main__':
    visit(True, True)
    visit(False, True)
    visit(False, False)
