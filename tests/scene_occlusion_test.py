"""Check baked cells against the original wall triangles, including stereo margins."""
import collections
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from scene_occlusion import SCENE, OUTPUT, Scene, SIGNS, bake, cells, emit


def blocked(scene,wall,eyes,targets):
    """Intersect segments with front-facing triangles without using baked planes."""
    v,index,*_=scene.mesh(wall)
    pending=np.arange(len(eyes))
    for a,b,c in v[index]:
        u,w=b-a,c-a
        n=np.cross(u,w)
        if n@n<1.e-14:
            continue
        start=eyes[pending]-a
        end=targets[pending]-a
        front=start@n
        back=end@n
        valid=(front>.1)&(back<-.3)
        if not valid.any():
            continue
        t=front[valid]/(front[valid]-back[valid])
        hit=start[valid]*(1-t[:,None])+end[valid]*t[:,None]
        x=hit@np.cross(w,n)/(n@n)
        y=hit@np.cross(n,u)/(n@n)
        valid[valid]=(x>=-1.e-8)&(y>=-1.e-8)&(x+y<=1+1.e-8)
        pending=pending[~valid]
        if not len(pending):
            break
    return pending


@unittest.skipUnless((SCENE/'scene.bin').exists(),'locally extracted scene required')
class Occlusion(unittest.TestCase):
    def test_coverage(self):
        scene=Scene(SCENE)
        grid=bake(scene)
        self.assertEqual(emit(scene,grid),OUTPUT.read_text('ascii'))
        cameras=np.concatenate([centre[:,None,:]+SIGNS*extent for centre,extent in cells()])
        by_wall=collections.defaultdict(list)
        boxes={}
        for cell,records in enumerate(grid):
            for prop,wall in records.items():
                if prop not in boxes:
                    v=scene.mesh(prop)[0]
                    boxes[prop]=(v.min(0)+v.max(0))/2+SIGNS*(np.ptp(v,axis=0)/2+.005)
                by_wall[wall].append((cell,prop))
        names={scene.names[i] for i in boxes}
        self.assertTrue({'SM_OvalMirrorFrame01','SM_Broom'}<=names)
        self.assertNotIn('SM_ChainShelf01',names)
        self.assertFalse(set(boxes)&set(by_wall))
        for wall,records in by_wall.items():
            for j in range(0,len(records),256):
                part=records[j:j+256]
                eyes=np.repeat(cameras[[k for k,i in part]],8,axis=1).reshape(-1,3)
                targets=np.tile([boxes[i] for k,i in part],(1,8,1)).reshape(-1,3)
                misses=blocked(scene,wall,eyes,targets)
                if len(misses):
                    self.fail(f'wall {wall}, cell and prop {part[misses[0]//64]}: uncovered corner')
        print(sum(map(len,by_wall.values()))*64,'segments checked')


if __name__=='__main__':
    unittest.main()
