"""Exercise both movie controls on an unmodified dual-screen build."""
from azahar import BLACK_LCD, require
from battle_touch import APP, PRESSES, capture

SHOTS = dict(hand=1380, first=1690, preview=1725, returned=1870, replay=2200, reveal=2330,
             cups=2460, pickup=2540, cheers=2650)

def inputs(touch):
    keys=PRESSES[:5]+['1700:L:34','1705:A:17','2500:A:24']
    taps=[f'{tick}:160:108:25' for tick in (1390,1610,1910,2130)]
    if touch:
        taps+=['1740:86:200:30','2220:234:200:30']
    else:
        keys+=['1770:B:25','2250:A:25']
    return keys,taps

def verify(r):
    events=r['events']
    moves=[e for e in events if e.startswith(('PGSD cards play','PGSD movie cancel','PGSD movie skip','PGSD cards resolved'))]
    require(len(moves)==5 and moves[0]==moves[2]=='PGSD cards play id=1 rank=0 mask=2 left=0'
            and moves[1]=='PGSD movie cancel id=1 slot=0' and moves[3]=='PGSD movie skip id=1 slot=0'
            and moves[4].startswith('PGSD cards resolved id=1 known=2 '),str(moves))
    locks=[e for e in events if 'action=lock' in e]
    require(len(locks)==1 and 'peek=1' in locks[0],str(locks))
    lower=lambda key:r['frames'][str(SHOTS[key])]['bottom']
    require(lower('preview') not in (lower('first'),BLACK_LCD), 'Missing L preview during movie')
    require(lower('first')==lower('replay')!=BLACK_LCD and lower('returned')!=lower('first'),
            'Missing controls or failed to return to hand')
    require(r['exited'] and not r['memory_faults'],'Abnormal guest exit')

if __name__=='__main__':
    for touch in (False,True):
        keys,taps=inputs(touch)
        folder,r=capture(APP,False,shots=SHOTS,presses=keys+['2750:START:30','2870:X:36'],
                         taps=taps,story=dict(xp=186,seed=1235,bar_drink=True))
        verify(r)
        print('PASS. Cancel, replay, skip, reveal and single cup lock', 'touch' if touch else 'A/B')
