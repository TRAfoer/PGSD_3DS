"""Exercise three full drinks, inspect a proposal, pay once, accept and resume."""
import argparse
from PIL import Image
from animation_flow import INPUTS
from battle_touch import APP, capture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--special', action='store_true')
    args = parser.parse_args()
    wins = 19 if args.special else 17
    story = dict(challenge=True, wins=wins, xp=750, coins=849, seed=1235, hard=True, bar_drink=True)
    # Keep the third turn's Check to leave two cards in hand. End the
    # auto-advance sequence before the rule, even on the faster normal route.
    presses = [*INPUTS[:6], *[f'{t}:A:20' for t in range(1050, 4630, 134)],
               '4780:B:30', '5110:A:30', '5650:A:20',
               '6330:RIGHT:26', '6440:A:25', '6630:B:25',
               '6750:X:30', '6850:B:30', '6950:LEFT:25', '7060:B:30',
               '7170:RIGHT:25', '7300:L:140', '7350:B:20', '7560:DOWN:18',
               '7920:L:140', '7960:A:25', '8440:A:20', '8650:A:20', '8680:A:20',
               '9270:START:35', '9390:X:35']
    # On the hand, preview with L and the left button. On the proposal,
    # start a press over Accept, then hold L. Neither release may answer it.
    taps = ['6150:231:18:30', '6510:118:112:32', '7330:118:110:34', '7540:53:211:110',
            '7720:266:211:30', '7880:262:211:130', '8180:160:211:120']
    ticks = [6140,6200,6280,6400,6480,6580,6700,6800,6910,7010,7120,
             7240,7320,7390,7490,7600,7690,7810,8020,8120,8250,8360,8580,
             *range(8670,8930,10),9140]
    folder, report = capture(APP, False, presses=presses, shots={t:t for t in ticks},
                             taps=taps, story=story)
    lcd = {t: report['frames'][str(t)]['bottom'] for t in ticks}
    assert lcd[6140] == lcd[6700] == lcd[6910] != lcd[6800]
    assert lcd[6280] == lcd[6580] == lcd[7120] != lcd[6140]
    assert lcd[6400] == lcd[6480] == lcd[7240] != lcd[6280]
    assert lcd[7240] == lcd[7490] == lcd[7690] != lcd[7390]
    # Tap the first card in the L preview. Repeat with Down while the
    # stylus holds Status. Both releases must restore the second card.
    assert lcd[7390] == lcd[7600] != lcd[7320]
    assert lcd[7320] == lcd[8020] == lcd[8250]
    # Compare the selected face only. The proposal darkens the table
    # behind the fan, while the status preview uses the unshaded table.
    def face(tick,x):
        with Image.open(folder/f'frame_{tick:05d}_bottom.png') as image:
            return image.crop((x-27,48,x+27,162)).tobytes()
    assert face(7390,119)==face(6280,119)!=face(7240,119)
    assert face(8020,201)==face(7240,201)!=face(6280,201)
    with Image.open(folder/'frame_08020_bottom.png') as image:
        title=image.crop((60,190,260,207)).convert('RGB')
        assert sum(1 for r,g,b in title.getdata() if r<60 and g>180 and b>130)>40
        assert image.crop((10,208,310,236)).convert('L').getextrema()[1]>175
    assert lcd[7010] == lcd[7810] == lcd[8120] == lcd[8360] != lcd[6140]
    assert lcd[8020] == lcd[8250] != lcd[8120]
    assert lcd[8580] not in (lcd[7010],lcd[6140])
    assert [e for e in report['events'] if 'Fam status=' in e] == [
        'PGSD Fam status=1','PGSD Fam status=0']*4
    # Only the settled scores belong in this preview. No new bottles yet.
    for tick in (7390,7600,8020,8250):
        with Image.open(folder/f'frame_{tick:05d}_top.png') as image:
            board=image.crop((309,90,380,150)).convert('L')
            assert sum(v>170 for v in board.getdata())>90, f'Missing board at {tick}'
    # The mint card title belongs only to the hand, never to the proposal.
    for tick in (6140,6280,6400,6700,7120,7390,7490,7600,7690,7810):
        with Image.open(folder/f'frame_{tick:05d}_top.png') as image:
            title=image.crop((100,165,300,181)).convert('RGB')
            mint=sum(1 for r,g,b in title.getdata() if r<60 and g>180 and b>130)
            assert (mint>50) == (tick in (6280,6400,7120,7490,7690)), (tick,mint)
    assert report['exited'] and not report['memory_faults']
    log = (folder/'azahar.log').read_text(encoding='utf8', errors='replace')
    before, cut = log.split('PGSD Fam cut ')
    assert before.count('action=settle') == 3
    assert before.count('PGSD Fam offer ') == 2
    proposal=before.split('PGSD Fam offer ',1)[1]
    assert 'PGSD cards play' not in proposal and 'action=reroll' not in proposal
    assert 'PGSD cards draw count=2' in before
    assert before.count('animation Bacchus.Anim.Fam.MainGame.Suggest.Yes ->') == 1
    assert before.count('DA_FamAnim_Idle_C_06_Loop') == int(args.special)
    assert 'special='+str(int(args.special)) in cut.splitlines()[0]
    assert cut.index('animation Bacchus.Anim.Fam.MainGame.Idle') < cut.index('CS_Battle_Bottle_Wait_Select')
    assert 'PGSD story interrupted' not in log
    print('PASS. Read-only proposal hand, L and touch status, focus restore, rule change, single acceptance and next deal.')


if __name__ == '__main__':
    main()
