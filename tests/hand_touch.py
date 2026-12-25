"""Exercise an earned Check, including VM reaction, visible cup and empty hand."""
import argparse
import json
from PIL import Image, ImageStat

from azahar import BLACK_LCD, require
from battle_touch import APP, CHECKS, PRESSES, capture
from full_art_flow import check_scripts


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hold-r',action='store_true')
    args=parser.parse_args()
    presses=[*PRESSES[:5], '2820:Y:25',
             '3500:START:35', '3610:X:40']
    shots=dict(offer=420, hand=1380, animation=1850, cups=2700, locked=3330)
    taps=[]
    def tap(t,x,name,y=190):
        taps.append(f'{t}:{x}:{y}:30')
        shots[name]=t+60
    tap(460,160,'cards',84)
    tap(517,160,'preview',108)
    tap(590,160,'read_only',108)
    shots['offer_return']=705
    shots['selected']=1405
    tap(1390,160,'check',108)
    shots['single']=1560
    tap(1600,160,'one',108)
    tap(2890,270,'empty',17)
    tap(3000,250,'back')
    tap(3130,160,'centre',108)
    path,report=capture(APP,args.hold_r,shots=shots,presses=presses,taps=taps,
                        story=dict(xp=186,seed=1235,bar_drink=True))
    events=report['events']
    phase=[e for e in events if e.startswith('PGSD phase=')]
    require([e.split('action=')[1].split()[0] for e in phase]==['init','accept','lock'],
            f'Unexpected battle inputs: {phase}')
    require('focus=1 peek=1 pick=1' in phase[-1],'Selected cup did not match the uncovered cup')
    require([e for e in events if e.startswith('PGSD cards play')]==
            ['PGSD cards play id=1 rank=0 mask=2 left=0'],'Incorrect cost or target')
    check_scripts(events,'CS_Battle_Bottle_Confirm','CS_Battle_Trick_Wait_Select',
                  'CS_Battle_Trick_Select_End','CS_Trick_Check','CS_Trick_Check_Reaction',
                  'CS_Battle_Glass_Wait_Select','CS_Battle_Glass_Selected')
    lower={k:report['frames'][str(v)]['bottom'] for k,v in shots.items()}
    require(lower['read_only']!=lower['check'] and lower['cups']==lower['back'],
            'Read-only hand, consumable detail or return mismatch')
    # The offer's hands keep moving below the card backs after the fan closes.
    # Compare the static area against the original offer and check both transitions.
    def offer_region(name):
        with Image.open(path / f'frame_{shots[name]:05d}_bottom.png') as lcd:
            return lcd.crop((0,0,320,130)).tobytes()
    panels=[e.split('panel=')[1].split()[0] for e in events if e.startswith('PGSD touch panel=')]
    require(panels[:5]==['0','1','0','1','3'] and lower['single']==lower['check']
            and offer_region('offer')==offer_region('read_only')==offer_region('offer_return'),
            'Playing requires a single tap, inspection must return from the read-only fan')
    pages=['cards','read_only','hand','check','one','cups','empty']
    require(len({lower[n] for n in pages}|{BLACK_LCD})==len(pages)+1,'Missing hand stage')
    with Image.open(path / f'frame_{shots["hand"]:05d}_bottom.png') as lcd:
        require(ImageStat.Stat(lcd.crop((132,50,189,156)).convert('L')).stddev[0]>18,'Blank card')
    # A stale embedded sheet shows fragments of the status frame instead of '?'.
    with Image.open(path / f'frame_{shots["single"]:05d}_bottom.png') as lcd:
        for x in (70,160,250):
            glyph=lcd.crop((x-12,89,x+12,122)).convert('L')
            require(sum(p>195 for p in glyph.getdata())>80, f'Missing target glyph at {x}')
    require(not report['memory_faults'] and report['exited'],'Abnormal exit')
    name='hand-touch-hold-r-latest.json' if args.hold_r else 'hand-touch-latest.json'
    (CHECKS/name).write_text(json.dumps(dict(folder=str(path),shots=shots,report=report),indent=2)+'\n')
    print('PASS. Live Check, single consumption, blocked Y, empty hand return, matching cup and clean exit.')


if __name__=='__main__':
    main()
