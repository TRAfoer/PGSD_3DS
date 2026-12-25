"""Drive the actual release with discrete D-pad presses, including nested menus."""
import json
from pathlib import Path

from PIL import Image

from full_art_flow import BUILD, run, check_scripts

APP = BUILD / 'PGSD_3DS.3dsx'


def capture(name, inputs, shots, story=None):
    presses = [f'{tick}:{key}:26' for tick, key in inputs]
    events = run(name, APP, ','.join(map(str, shots)), presses, story=story)
    folder = Path(json.loads((BUILD / 'checks' / f'{name}-latest.json').read_bytes())['folder'])
    def crop(tick, rect):
        with Image.open(folder / f'frame_{tick:05d}_top.png') as screen:
            return screen.convert('RGB').crop(rect).tobytes()
    return events, crop


def main():
    # Settings from title, then back to the same title selection.
    events, crop = capture('menu-sound', [
        (30,'A'),(110,'UP'),(190,'UP'),(270,'A'),(360,'LEFT'),(450,'DOWN'),
        (540,'LEFT'),(630,'DOWN'),(720,'LEFT'),(810,'DOWN'),(900,'LEFT'),
        (990,'DOWN'),(1080,'A'),(1200,'A'),(1290,'UP'),(1370,'A'),
        (1460,'B'),(1550,'X'),(1640,'B'),(1730,'START')],
        [235,320,410,490,590,680,765,860,950,1040,1140,1250,1340,1420,1510,1600])
    for start, end, x, y in [(320,410,31,103),(490,590,204,103),
                              (680,765,31,123),(860,950,204,123)]:
        rect = (x+60,y,x+163,y+13)
        assert crop(start,rect) != crop(end,rect), (start,end)
    assert crop(410,(31,103,194,116)) == crop(1250,(31,103,194,116))
    assert crop(320,(31,103,194,116)) != crop(1250,(31,103,194,116))
    assert crop(1250,(31,103,194,116)) == crop(1600,(31,103,194,116))
    print('PASS: four sound sliders, confirm, reopen, defaults and cancel from title')

    events, crop = capture('menu-pause', [
        (30,'A'),(110,'DOWN'),(200,'A'),(285,'A'),(940,'START'),
        (1040,'A'),(1140,'B'),(1240,'DOWN'),(1330,'A'),(1420,'LEFT'),(1510,'B'),
        (1610,'DOWN'),(1700,'DOWN'),(1790,'A'),(1880,'A'),(1970,'DOWN'),
        (2060,'A'),(2190,'START'),(2280,'DOWN'),(2370,'DOWN'),(2460,'A'),
        (2550,'LEFT'),(2640,'A'),(2860,'A'),(2960,'A'),(3670,'START'),(3800,'X')],
        [850,995,1095,1195,1290,1385,1480,1570,1660,1750,1840,1930,2020,
         2140,2330,2415,2510,2600,2780,3570], story='search')
    for row, tick in enumerate([995,1290,1660,1750,2020]):
        rect = (216,83+25*row,318,101+25*row) if row<4 else (305,187,372,202)
        other = 1290 if row==0 else 995
        assert crop(tick,rect) != crop(other,rect), (tick,row)
    assert crop(995,(215,82,372,202)) == crop(1195,(215,82,372,202))
    assert crop(1290,(215,82,372,202)) == crop(1570,(215,82,372,202))
    assert crop(1840,(85,66,315,166)) != crop(1930,(85,66,315,166))
    assert crop(2510,(85,66,315,166)) != crop(2600,(85,66,315,166))
    assert crop(850,(42,43,135,165)) == crop(2140,(42,43,135,165))
    check_scripts(events,'CS_Title_Continue','CS_Search_Continue','CS_Title_Continue','CS_Search_Continue')
    assert not any('PGSD phase=' in e for e in events)
    print('PASS: pause focus on five rows, submenus, decline exit, resume, return to title and continue')

    events, crop = capture('menu-tricks', [
        (30,'A'),(110,'DOWN'),(200,'A'),(285,'A'),(1050,'START'),(1150,'A'),
        (1250,'DOWN'),(1350,'RIGHT'),(1450,'DOWN'),(1550,'A'),(1650,'UP'),
        (1750,'UP'),(1850,'A'),(1950,'UP'),(2050,'A')],
        [990,1100,1200,1300,1400,1500,1600,1700,1800,1900,2000], story='battle')
    check_scripts(events,'CS_Title_Continue','CS_Search_Continue','CS_Battle_Start')
    assert not any('action=accept ' in e or 'action=reroll ' in e for e in events)
    assert len({crop(t,(90,43,308,186)) for t in [1200,1300,1400,1500]}) == 4
    assert crop(1100,(216,83,318,101)) == crop(1600,(216,83,318,101))
    assert crop(1900,(145,116,255,169)) != crop(2000,(145,116,255,169))
    print('PASS: trick grid focus, return, confirmed quit and no battle input leakage')


if __name__ == '__main__':
    main()
