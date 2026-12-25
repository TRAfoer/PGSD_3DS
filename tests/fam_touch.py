"""Exercise three full drinks, inspect a proposal, pay once, accept and resume."""
import argparse
from animation_flow import INPUTS
from battle_touch import APP, capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--special', action='store_true')
    args = parser.parse_args()
    wins = 19 if args.special else 17
    story = dict(challenge=True, wins=wins, xp=750, coins=849, seed=1235, hard=True, bar_drink=True)
    presses = [*INPUTS[:6], *[f'{t}:A:20' for t in range(1050, 6150, 134)],
               '6400:X:30', '6530:B:30', '6920:A:20', '6950:A:20',
               '7530:START:35', '7670:X:35']
    ticks = [2130, 3800, 5500, 6000, 6300, 6480, 6600, 6860,
             *range(6940, 7200, 10), 7400]
    folder, report = capture(APP, False, presses=presses, shots={t:t for t in ticks},
                             taps=['6700:81:211:40'], story=story)
    assert report['exited'] and not report['memory_faults']
    log = (folder/'azahar.log').read_text(encoding='utf8', errors='replace')
    before, cut = log.split('PGSD Fam cut ')
    assert before.count('action=settle') == 3
    assert before.count('PGSD Fam offer ') == 2
    assert before.count('animation Bacchus.Anim.Fam.MainGame.Suggest.Yes ->') == 1
    assert before.count('DA_FamAnim_Idle_C_06_Loop') == int(args.special)
    assert 'special='+str(int(args.special)) in cut.splitlines()[0]
    assert cut.index('animation Bacchus.Anim.Fam.MainGame.Idle') < cut.index('CS_Battle_Bottle_Wait_Select')
    assert 'PGSD story interrupted' not in log
    print('PASS. Three drinks, rule change, single acceptance, idle and next bottle deal.')


if __name__ == '__main__':
    main()
