"""Check the lower LCD interact guide and seat input on isolated 3DS saves."""
from PIL import Image
from azahar import BLACK_LCD
from battle_touch import APP, capture
from full_art_flow import check_scripts


def visit(shots, presses, taps, *, hold_r=False, search=False):
    folder, report = capture(APP, hold_r, shots=shots, presses=presses, taps=taps,
                             story=dict(search=search))
    events = report['events']
    assert report['exited'] and not report['memory_faults'] and 'PGSD exit' in events
    assert not any('event blocked=' in e or 'story interrupted' in e for e in events)
    lcd = {name: report['frames'][str(t)]['bottom'] for name, t in shots.items()}
    assert lcd['ready'] != BLACK_LCD and lcd['pressed'] not in (BLACK_LCD, lcd['ready'])
    assert lcd['after'] == BLACK_LCD
    if 'far' in shots:
        with Image.open(folder/f"frame_{shots['far']:05}_bottom.png") as screen:
            x, y, right, bottom = screen.convert('RGB').getbbox()
            assert 0 <= x < right <= 48 and 0 <= y < bottom <= 35
    return events, lcd


def main():
    # Release the stick at the stool. Holding forward now walks past it.
    events, lcd = visit(
        dict(far=690, ready=1040, drag=1120, cancel=1220, pause=1320, resume=1420,
             away=1610, back=1770, pressed=1870, after=2040),
        ['30:A:25', '105:DOWN:25', '170:DOWN:25', '250:A:25', '345:A:25',
         '830:PADUP:120', '1270:START:35', '1360:B:30', '1460:PADDOWN:42', '1630:PADUP:42',
         '2150:A:25', '2300:A:25', '2580:START:35', '2700:X:40'],
        # First tap is out of range. The next stroke slides off and back.
        # Only the last tap, near the right edge of the strip, should sit.
        ['720:160:196:35', '1100:160:196:38', '1138:16:110:37', '1175:160:196:30',
         '1810:258:196:100'])
    assert lcd['far'] == lcd['away'] != BLACK_LCD
    assert lcd['ready'] == lcd['cancel'] == lcd['resume'] == lcd['back']
    assert lcd['pause'] not in (BLACK_LCD, lcd['ready'])
    assert lcd['drag'] == lcd['pressed']
    assert [e for e in events if e.startswith('PGSD story stool=')] == [
        'PGSD story stool=1', 'PGSD story stool=0', 'PGSD story stool=1']
    assert sum(e.startswith('PGSD challenge round=') for e in events) == 1
    check_scripts(events, 'CS_Title_NewGame', 'CS_Battle_Start', 'CS_Battle_Bottle_Wait_Select')
    print('PASS: challenge stool, range, drag cancellation, pause and single seat')

    events, intro = visit(
        dict(far=2150, ready=2450, pressed=2550, after=2670, talk=3100),
        ['30:A:25', '200:A:32', '285:A:28', '640:A:30', '820:A:30', '1370:A:30',
         '1570:A:30', '1930:A:30', '2240:PADUP:120', '3180:START:35', '3290:X:40'],
        ['2510:160:196:70'], hold_r=True)
    assert intro['far'] == lcd['far'] and intro['ready'] == lcd['ready']
    assert events.count('PGSD story stool=1') == 1
    check_scripts(events, 'CS_Title_NewGame', 'CS_EVENT_000_00')
    assert not any('CS_Battle_Start' in e for e in events)
    print('PASS: story opening stool and tutorial dialogue with R held at launch')

    events, search = visit(
        dict(ready=1030, pressed=1150, after=1310, talk=1500),
        ['30:A:25', '110:DOWN:28', '200:A:32', '285:A:28', '1610:START:35', '1740:X:40'],
        ['1090:160:196:110'], search=True)
    assert search['ready'] == lcd['ready']
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Serach_ConfirmFinishSearch')
    assert not any('CS_Battle_Start' in e for e in events)
    print('PASS: search stool starts the original conversation before battle')


if __name__ == '__main__':
    main()
