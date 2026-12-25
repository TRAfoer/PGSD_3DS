"""Hold L outside the normal card and glass selectors in a live match."""
from PIL import Image
from animation_flow import INPUTS
from battle_touch import APP, capture


def main():
    presses = [*INPUTS[:6], '670:L:215', '710:A:20', '790:X:24',
               '1040:LEFT:25', '1120:A:25', '1148:L:148', '1360:RIGHT:25',
               '1490:A:25', '1520:L:355', '1740:A:20', '1930:B:25',
               '2110:A:25', '2150:L:1070', '2290:A:24', '2530:B:27',
               '3260:START:35', '3380:X:40']
    ticks = [645, 740, 850, 980, 1170, 1260, 1410, 1550, 1620, 1820, 1905,
             2040, 2200, 2330, 2450, 2540, *range(2580, 3081, 10), 3190, 3240]
    folder, report = capture(APP, False, presses=presses, shots={t:t for t in ticks},
                             taps=['650:265:180:90', '1650:160:108:150'],
                             story=dict(challenge=True, wins=17, xp=750, coins=849,
                                        seed=1235, hard=True, bar_drink=True))
    assert report['exited'] and not report['memory_faults']
    events = report['events']
    actions = [e.split('action=')[1].split()[0] for e in events if e.startswith('PGSD phase=')]
    assert [a for a in actions if a in ('reroll','accept','lock','settle','next')] == [
        'reroll','accept','lock','settle','next'], actions
    assert not any('cards play' in e or 'story interrupted' in e for e in events)

    def region(t, box):
        with Image.open(folder/f'frame_{t:05d}_bottom.png') as image:
            return image.convert('RGB').crop(box).tobytes()

    # The wallet changes after reroll. Compare only the fan and description.
    fan = (0, 32, 320, 240)
    original = region(740, fan)
    for t in (850,1170,1260,1550,1620,1820,2200,2330,2450,2540):
        assert region(t, fan)==original, f'Preview changed at {t}'
    assert all(region(t,fan)!=original for t in (645,980,1410,1905,2040,3240))
    assert report['frames']['2200']['top']!=report['frames']['2450']['top']
    # Newly drawn cards are present in the model at settlement, but should
    # only appear on the LCD once the flip has actually started.
    lines = (folder/'azahar.log').read_text(encoding='utf8',errors='replace').splitlines()
    reveal = next(row for row in lines if 'PGSD cards reveal' in row)
    flip = int(reveal.split()[0])-report['first_visible']
    assert 'kept=1' in reveal
    assert region(min(ticks,key=lambda t:abs(t-flip-12)),fan)==original
    assert region(min(ticks,key=lambda t:abs(t-flip-75)),fan)!=original
    print('PASS. L during idle, reroll, shuffle, pickup, drink, settlement and draw. No leaked input.')


if __name__=='__main__':
    main()
