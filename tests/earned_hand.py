"""Start at level one with no cards. Earn the first playable card from an actual drink."""
from battle_touch import APP, PRESSES, capture
from azahar import require
from full_art_flow import check_scripts
from challenge_flow import MENU
import sys


def play(double,hold_r):
    shots=dict(start=480, first=1390, result=2400, next=2800, hand=3780, selected=3850,
               target=4010, marked=4120, early=4220, second=4320, animation=4520, after=5170, end=5570)
    presses=[*PRESSES[:5],'1450:A:25','2600:A:25','3000:A:28','5750:START:32','5870:X:40']
    taps=['3940:160:108:30']
    if double:
        shots.update(left=4770,right=4960,cheers=5160)
        taps+=['4800:68:108:30','4940:68:108:30','5010:252:108:30']
    path,report=capture(APP,hold_r,shots=shots,presses=presses,taps=taps,story=dict(seed=1221 if double else 1234))
    events=report['events']
    moves=[e for e in events if e.startswith('PGSD phase=')]
    print(moves)
    require('PGSD cards start count=0 cap=2 first=0' in events,'Expected empty first turn')
    id=2 if double else 3
    require(f'PGSD cards draw count=1 cap=2 first={id}' in events,'Incorrect first draw')
    require([e for e in events if e.startswith('PGSD cards play')]==[
            f'PGSD cards play id={id} rank=0 mask=0 left=0'],'Unexpected card commit')
    skill='CS_Trick_TwoHand' if double else 'CS_Trick_CoolDown'
    check_scripts(events,'CS_Battle_Judge_Start','CS_Battle_Trick_Wait_Select',
                  'CS_Battle_Trick_Select_End',skill,skill+'_Reaction',
                  'CS_Battle_Glass_Selected' if double else 'CS_Battle_Glass_Wait_Select')
    if double:
        lcd=lambda name:report['frames'][str(shots[name])]['bottom']
        require(lcd('left')!=lcd('right'),'Second hand never entered cup selection')
        require([e for e in events if e.startswith('PGSD double ')]==
                ['PGSD double left=0','PGSD double right=2'],'Wrong order or duplicate pick')
        locks=[e for e in moves if 'action=lock ' in e]
        require(len(locks)==2 and 'pick=2 cpu=1' in locks[-1],'Wrong remaining cup')
        require(len([e for e in moves if 'action=settle ' in e])==2,'Expected two settlements')
    else:
        require('PGSD cards resolved id=3 known=0 heat=0 limit=12' in events,'Wrong cooling')
    require(not report['memory_faults'] and report['exited'],'Abnormal exit')
    print('PASS.',skill,'earned and spent on turn two')


def challenge():
    # Two opening cards. Try Cool Down at heat 1, then use Check with only
    # the D-pad and A. The invalid attempt must leave both cards intact.
    presses=[*MENU,'400:A:30','515:A:30','1050:A:28','1840:RIGHT:27','1920:A:26',
             '2000:A:28','2100:LEFT:26','2200:A:27','2300:RIGHT:27','2400:A:27',
             '3490:START:32','3610:X:40']
    shots=dict(start=985,hand=1770,blocked=1970,denied=2050,check=2160,select=2260,
               marked=2460,movie=2610,cups=3430)
    _,report=capture(APP,False,presses=presses,taps=[],shots=shots,
                     story=dict(seed=1224,challenge=True,wins=17,xp=1500,coins=849,bar_drink=True))
    events=report['events']
    require(any(e.startswith('PGSD challenge round=18 ') for e in events),'Wrong challenge slot')
    require([e for e in events if e.startswith('PGSD cards play')]==
            ['PGSD cards play id=1 rank=0 mask=2 left=1'],'Unexpected challenge card or target')
    require('PGSD cards resolved id=1 known=2 heat=1 limit=34' in events,'Wrong Check result')
    lcd=lambda name:report['frames'][str(shots[name])]['bottom']
    require(lcd('blocked')==lcd('denied')!=lcd('check'),'Lower LCD did not enforce threshold')
    require(not report['memory_faults'] and report['exited'],'Abnormal challenge exit')
    print('PASS. Round 18 D-pad, blocked Cool Down, Check and one remaining card')


if __name__=='__main__':
    for double in (True,False):
        play(double,'--hold-r' in sys.argv)
    challenge()
