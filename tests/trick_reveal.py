"""Inspect both eyes of the release build during a real Check on the middle glass."""
from PIL import Image
import numpy as np
from battle_touch import APP, PRESSES, capture


def main():
    shots=[1520,1670,*range(1960,2111,10),2250]
    presses=[*PRESSES[:5],'1410:RIGHT:24','1470:LEFT:24','1580:A:25',
             '1650:RIGHT:22','1700:A:25','1770:A:25','2530:START:32','2670:X:40']
    path,report=capture(APP,False,stereo=60,shots={t:t for t in shots},presses=presses,
                        taps=[],story=dict(xp=186,seed=1235,bar_drink=True))
    assert report['exited'] and not report['memory_faults']
    assert sum('cards resolved id=1 known=2' in e for e in report['events'])==1
    for eye in ('top','right'):
        def flame(t):
            with Image.open(path/f'frame_{t:05d}_{eye}.png') as image:
                # Azahar saves side-by-side stereo at half width per eye.
                mid=image.width//2
                area=image.crop((mid-13,120,mid+13,181))
                a=np.asarray(area.convert('RGB'),dtype=np.int16)
                return ((a[:,:,2]-a[:,:,0]>45)&(a[:,:,2]>182)).sum()
        assert max(map(flame,shots))>120 and flame(2250)<80,eye
    print('PASS. One Check, blue flame on both eyes, effect cleared.')


if __name__=='__main__':
    main()
