"""Status view from a live hand, then the same deal with one glass identified."""
import json
import numpy as np
from PIL import Image
from battle_touch import APP,CHECKS,capture
from animation_flow import INPUTS
from azahar import require


def main():
    presses=[*INPUTS[:-3],'2110:L:180','2440:A:25','2540:A:25','2640:RIGHT:25',
             '2740:A:25','2840:A:25','3820:L:140','4460:START:35','4580:X:40']
    taps=['4070:53:211:200']
    shots=dict(hand=1990,unknown=2200,restored=2360,cups=3750,known=3910,back=4020,
               touch=4180,returned=4380)
    folder,r=capture(APP,False,shots=shots,presses=presses,taps=taps,
                     story=dict(challenge=True,wins=17,xp=750,coins=849,seed=1235,hard=True,bar_drink=True))
    require(r['exited'] and not r['memory_faults'],'Guest did not exit cleanly')
    events=r['events']
    require([e for e in events if 'status_check=' in e]==['PGSD status_check=1','PGSD status_check=0']*3,
            'Hold/release L or touch did not restore the table')
    require(events.count('PGSD cards resolved id=1 known=2 heat=1 limit=28')==1,'Check did not resolve once')
    require(not any('action=lock ' in e for e in events),'Status committed a cup')
    def lcd(name):
        return r['frames'][str(shots[name])]['bottom']
    require(lcd('hand')==lcd('restored') and lcd('cups')==lcd('back')==lcd('returned'),
            'Modal failed to restore original controls')
    def region(name,box):
        with Image.open(folder/f"frame_{shots[name]:05d}_bottom.png") as im:
            return im.crop(box).convert("RGB")
    title=region('unknown',(60,190,260,207))
    require(sum(1 for r,g,b in title.getdata() if r<60 and g>180 and b>130)>40,
            'Missing held card title on status screen')
    require(lcd('known')==lcd('touch')!=lcd('unknown'),'Empty preview differs for L and touch')
    empty=region('known',(90,100,230,125)).convert('L')
    require(sum(v>170 for v in empty.getdata())>50,'Missing empty hand message')
    def top(name):
        with Image.open(folder/f"frame_{shots[name]:05d}_top.png") as im:
            return np.asarray(im.convert('RGB'),dtype=np.int16)
    # Cup labels also belong on the regular upper table, even when the
    # lower screen has the targets. The centre changes from ? to 1.
    for name in ('hand','cups'):
        pixels=top(name)
        bright=(pixels[:,:,0]>185) & (pixels[:,:,1]>125)
        require(all(bright[144:169,x-8:x+8].sum()>18 for x in (158,200,242)),
                'Upper cup values missing outside the status panorama')
    for name in ('unknown','known','touch'):
        pixels=top(name).min(axis=2)>140
        require(pixels[60:82,62:130].sum()>35 and pixels[90:150,309:380].sum()>100,
                'Missing bottle strengths or score')
        require(all(pixels[145:169,x-8:x+8].sum()>20 for x in (158,200,242)), 'Missing glass label')
        mark=pixels[192:204,182:192].sum()+pixels[192:204,208:218].sum()
        require((mark>4)==(name!='unknown'),'Wrong mat ring')
    (CHECKS/'status-view-latest.json').write_text(json.dumps(dict(folder=str(folder),shots=shots)),encoding='utf8')
    print('PASS. Hold and release L from hand, Check, L and touch from cups, one known glass.')

if __name__=='__main__':
    main()
