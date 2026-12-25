"""Compare static room submissions using existing, unpacked Compact512 assets."""
import argparse
import struct
import collections
from pathlib import Path

import numpy as np
from scene_occlusion import SCENE, Scene, walk_points, bake, emit, OUTPUT


def geometry(scene, romfs, grid):
    data=(romfs/'scene-stream.bin').read_bytes()
    magic,count=struct.unpack_from('<8sI',data)
    assert magic==b'PGSTR001'
    blobs={key.rstrip(b'\0').decode():memoryview(data)[pos:pos+size]
           for key,pos,size in struct.iter_unpack('<32sII',data[12:12+40*count])}
    layout=(romfs/'scene/scene.bin').read_bytes()
    assert layout==(SCENE/'scene.bin').read_bytes()
    solids={wall for cell in grid for wall in cell.values()}
    colour=layout.index(b'PGLIT001')+32+len(scene.items)*4+2*512*512*3
    centres,axes,full,far,limits,active=[],[],[],[],[],[]
    for i,(batch,flags,world,*_) in enumerate(scene.items):
        key,nv,ni,material,*_=scene.batches[batch]
        key=key.rstrip(b'\0').decode()
        name='mesh/'+key+'.p3m'
        raw=blobs[name]
        n,indices=struct.unpack_from('<II',raw)
        assert (n&0x7fffffff,indices)==(nv,ni)
        lod=n>>31
        if i in solids:
            tex=scene.tex[material&0x7ffffff][0].rstrip(b'\0').decode()
            fmt=struct.unpack_from('<I',blobs['texture/'+tex+'.pgt'])[0]
            assert fmt&0xc0000000 and not lod
            if scene.light[i]==2:
                assert set(layout[colour+3:colour+4*nv:4])=={255}
        if scene.light[i]==2:
            colour+=4*nv
        off=20 if lod else 8
        assert raw[off:off+24*nv+ni*2]==(SCENE/name).read_bytes()[8:]
        _,_,v,m=scene.mesh(i)
        rot=m[:3,:3]
        centres.append(rot@((v.min(0)+v.max(0))/2)+m[:3,3])
        axes.append(rot*(np.ptp(v,axis=0)/2))
        reduced,_,error=struct.unpack_from('<IIf',raw,8) if lod else (ni,0,0)
        full.append(ni//3)
        far.append(reduced//3)
        limits.append(max(.85,200*error*np.linalg.norm(rot,axis=0).max()))
        on=bool(scene.worlds[world][1]&4)
        # Static room only, without board, story items, moving rack or sprites.
        common=not (flags & (1|8|16) or material==0x80000000 or
                    key in ('fbb47dd13db84e95','dcb6d9a75cfbd89c') or
                    (key=='9e06e3d4757b21db' and scene.tex[material&0x7ffffff][0].rstrip(b'\0')
                     in (b'f97b666863133b41',b'6b353e06ed221bdd',b'b57960a35e2d563d')))
        active.append([common and on,common and (world==14 or (on and world!=13))])
    return map(np.array,(centres,axes,full,far,limits,active))


def sample(scene,grid,romfs,protected):
    centres,axes,full,far,limits,active=geometry(scene,romfs,grid)
    fov=struct.unpack_from('<f',(SCENE/'scene.bin').read_bytes(),76)[0]
    ty=np.tan(np.deg2rad(fov/2))
    tx=ty*16/9
    poses=[(yaw,pitch) for yaw in range(0,360,45) for pitch in (-30,0,30)]
    poses.append((0,-10+np.rad2deg(.13)))
    yaw,pitch=np.deg2rad(poses).T
    c,s=np.cos(yaw),np.sin(yaw)
    forward=np.stack((s*np.cos(pitch),np.sin(pitch),-c*np.cos(pitch)),1)
    right=np.stack((c,np.zeros_like(c),s),1)
    up=np.cross(right,forward)
    planes=np.stack([forward+r for r in (right/tx,-right/tx,up/ty,-up/ty)],1)
    # original_scene.c in_view uses the projected radius of each local box.
    radii=abs(np.einsum('pij,njk->pink',planes,axes)).sum(-1)
    points=dict(walk_points())
    points[-1]=(0,1.8400109,0)
    # Main room origin, grid origin (-8,-7) with 4 cells/metre.
    grid=grid+[grid[28*64+32]]
    for cell,eye in points.items():
        lower=eye[1]<0
        delta=centres-eye
        visible=((np.einsum('pij,nj->pin',planes,delta)+radii>=0).all(1)
                 & active[:,int(lower)])
        use_far=forward@delta.T>limits
        use_far[:,protected]=False
        cost=visible*np.where(use_far,far,full)
        skip=np.zeros_like(visible)
        for prop,wall in grid[cell].items():
            if prop not in protected:
                skip[:,prop]=visible[:,wall]&visible[:,prop]
        saved=cost*skip
        for j in ([-1] if cell==-1 else range(len(poses)-1)):
            yield ('start' if cell==-1 else 'lower' if lower else 'bar',
                   eye,poses[j],int(cost[j].sum()),int(saved[j].sum()),int(skip[j].sum()),
                   int(saved[j,310]),int(saved[j,160]),int(visible[j].sum()))


def summary(rows):
    for zone in ('bar','lower','start'):
        sub=[r for r in rows if r[0]==zone]
        a=np.array([r[3:] for r in sub])
        before,saved,draws,broom,mirror,total=a.mean(0)
        print(zone,len(sub),'samples',round(before,1),'->',round(before-saved,1),
              'saved',round(saved,1),round(saved/before*100,2),'% draws',round(draws,2),'of',round(total,2),
              'any',sum(a[:,1]>0),'median',np.median(a[:,1]))
        if len(sub)>=10:
            heavy=a[a[:,0].argsort()[::-1]][:round(.1*len(a))]
            print('Highest 10% by baseline triangles',len(heavy),
                  round(heavy[:,0].mean(),1),'->',round((heavy[:,0]-heavy[:,1]).mean(),1),
                  'saved',round(100*heavy[:,1].sum()/heavy[:,0].sum(),2),'%')
        for k,name in ((1,'all'),(3,'broom'),(4,'mirror')):
            counts=collections.Counter(a[:,k].tolist())
            del counts[0]
            if counts:
                print(name,sum(counts.values()),counts.most_common(3),'max example',sub[a[:,k].argmax()])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('romfs',type=Path)
    args=parser.parse_args()
    scene=Scene(SCENE)
    grid=bake(scene)
    assert emit(scene,grid)==OUTPUT.read_text('ascii')
    # WallMirror, Armor and Gramophone are the only search overlays that
    # overlap the table. Exercise the fallback when all three are active.
    for protected in ([],[160,161,163,164,165,166,167,168]):
        print('Protected interaction slots',protected)
        summary(list(sample(scene,grid,args.romfs,protected)))
