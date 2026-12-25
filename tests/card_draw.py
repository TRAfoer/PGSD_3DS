"""An unlocked Mamontreau should award both the glass and bottle cards."""
from animation_flow import INPUTS
from azahar import require
from battle_touch import APP, CHECKS, capture
from PIL import Image
import json
import numpy as np


def main():
    ticks=list(range(2470,2960,2))
    # One base soul in each of the seven drink families. No modified game ROM.
    folder,report=capture(APP,False,shots={t:t for t in [980,1990,*ticks]},
                          presses=INPUTS,taps=[],story=dict(challenge=True,wins=17,xp=750,coins=849,
                          seed=1237,hard=True,bar_drink=True,souls=0x1111111))
    require(report['exited'] and not report['memory_faults'],'Unclean exit')
    events=report['events']
    require(events.count('PGSD cards reveal kept=1 gained=2 source=9')==1,'Expected one double draw')
    require(sum('action=next ' in e for e in events)==1,'Failed to resume')
    lines=(folder/'azahar.log').read_text(encoding='utf8',errors='replace').splitlines()
    draw=next(i for i,s in enumerate(lines) if 'PGSD cards reveal' in s)
    t0=int(lines[draw].split()[0])-report['first_visible']
    pose=next(s for s in reversed(lines[:draw]) if 'PGSD animation ' in s)
    require('Idle' in pose and int(pose.split()[0])==int(lines[draw].split()[0]),
            'Fam must enter idle as soon as the draw starts')
    require(not any('PGSD animation ' in s and 'Idle' not in s and
                    int(s.split()[0])-report['first_visible'] < t0+110 for s in lines[draw:]),
            'Result pose resumed during the draw')

    def lower(delta):
        tick=min(ticks,key=lambda t:abs(t-t0-delta))
        with Image.open(folder/f'frame_{tick:05d}_bottom.png') as img:
            return np.asarray(img.convert('RGB'),dtype=np.int16)
    sources,faces,settled=map(lower,[23,54,113])
    r,g,b=sources.transpose(2,0,1)
    require((sources[63:117,78:116].min(2)>160).sum()>300,'Missing glass')
    require(((r>85)&(g>68)&(b<70))[46:130,198:246].sum()>150,'Wrong bottle')
    for x in (98,222):
        require(faces[55:130,x-21:x+21].std()>30,'Missing new face')
    for x in (107,160,213):
        require(settled[142:213,x-20:x+20].std()>30,'Missing landing')
    require(np.array_equal(sources[145:211,90:125],settled[145:211,90:125]),'Moved old card')
    require(settled[145:211,142:178,2].mean()>settled[145:211,195:231,2].mean()+20,
            'The violet bottle card should cross the glass card')
    (CHECKS/'card-draw-latest.json').write_text(json.dumps(dict(folder=str(folder),shots=ticks,start=t0)),encoding='utf8')
    print('PASS. Mamontreau and glass resolved once, crossed and landed beside the retained card.')

if __name__=='__main__':
    main()
