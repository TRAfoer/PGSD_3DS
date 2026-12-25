"""Capture the release game's round-18 reroll, shuffle, pick and drink sequence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image

from challenge_flow import APP, CHECKS, MENU
from full_art_flow import check_scripts, run
from story_fixture import write_challenge


NAME = 'animation-flow'
INPUTS = [*MENU, '400:A:30', '515:A:30', '1040:LEFT:25', '1120:A:25',
          '1360:RIGHT:25', '1490:A:25', '2110:A:30', '3000:START:35', '3110:X:40']
SHOTS = {
    'reroll': (1070, 1120, 1140, 1160, 1190, 1220, 1250, 1290, 1320, 1350),
    'accept': (1510, 1530, 1550),
    'shuffle': (1570, 1590, 1610, 1630, 1650, 1680),
    'pick': (1990, 2120, 2140, 2200),
    'cheers': (2260, 2310, 2350, 2390, 2430, 2470, 2500),
    'drink': (2600, 2800),
}


def companion_drink():
    # The optional bar drink uses its own camera, then looks at the board.
    # Before the camera fix the mesh appeared but its score widget was culled.
    with TemporaryDirectory(dir=CHECKS) as folder:
        tmp = Path(folder)
        write_challenge(tmp, wins=16, xp=750, coins=849, hard=True, search=True)
        shots = ','.join(map(str, range(2120, 3600, 42)))
        events = run('challenge-bar', APP, shots, [
            *MENU, '400:A:30', '515:A:30', '1050:A:25', '1390:A:25',
            '2190:DOWN:25', '2260:DOWN:25', '2330:DOWN:25', '2400:DOWN:25',
            '2470:A:25', '2670:A:25', '2940:A:25', '3210:A:25', '3500:A:25',
            *[f'{tick}:A:23' for tick in range(3670, 4650, 90)],
            '4900:START:35', '5000:X:40'], story=tmp)
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Serach_ConfirmFinishSearch')
    result = json.loads((CHECKS / 'challenge-bar-latest.json').read_bytes())
    frames = Path(result['folder'])
    def board_columns(t):
        with Image.open(frames / f'frame_{t:05d}_top.png') as frame:
            gray = frame.convert('L')
            return [sum(gray.crop((x, 88, x+23, 113)).histogram()[90:]) for x in (227, 269)]
    assert any(min(board_columns(t)) > 10 for t in range(3086, 3500, 42))
    assert any('checkpoint stage=2 level=5' in e and 'saved=1' in e for e in events)
    print('PASS: companion drink, board face and search checkpoint')


def main():
    ticks = ','.join(str(t) for group in SHOTS.values() for t in group)
    with TemporaryDirectory(dir=CHECKS) as folder:
        tmp = Path(folder)
        write_challenge(tmp, wins=17, xp=750, coins=849, seed=1234, hard=True, bar_drink=True)
        events = run(NAME, APP, ticks, INPUTS, story=tmp)

    assert 'PGSD challenge round=18 internal=3 limit=63' in events, events
    errors = [e for e in events if any(word in e.lower() for word in
              ('missing', 'interrupted', 'blocked=', 'failed', 'timeout', 'saved=0'))]
    assert not errors, errors
    check_scripts(events, 'CS_Title_Continue', 'CS_Search_Continue', 'CS_Battle_Start',
                  'CS_Battle_Bottle_Wait_Select', 'CS_Battle_Bottle_Cancel',
                  'CS_Battle_Bottle_Confirm', 'CS_Battle_Glass_Wait_Select',
                  'CS_Battle_Glass_Selected', 'CS_Battle_Cheers', 'CS_Battle_Judge_Start')
    actions = [e.split('action=')[1].split()[0] for e in events if e.startswith('PGSD phase=')]
    expected = ['reroll', 'accept', 'lock', 'settle']
    assert [a for a in actions if a in expected] == expected, actions

    result = json.loads((CHECKS / f'{NAME}-latest.json').read_bytes())
    frames = result['report']['frames']
    for step, group in SHOTS.items():
        assert len({frames[str(t)]['top'] for t in group}) > 1, (step, group)
    print('PASS: challenge round 18, reroll, confirmation, shuffle, pick, cheers and settlement')


if __name__ == '__main__':
    main()
    companion_drink()
