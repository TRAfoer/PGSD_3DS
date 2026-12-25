"""Bake conservative visibility for static, expensive bar props. No mesh edits."""
from pathlib import Path
import argparse
import itertools
import re
import struct
import zlib

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT/'.local/original-full/scene'
OUTPUT = ROOT/'source/scene_occlusion.inc'
# Only solid, depth-writing architecture with no distance LOD. Use the actual
# triangles, not enclosing boxes for walls (which would close the doorways).
SOLIDS = ('SM_Backroom01', 'SM_Wall03', 'SM_Floor01', 'SM_Wall02', 'SM_Wall01', 'SM_Table01')
SIGNS = np.array(list(itertools.product((-1,1), repeat=3)))
# origin X/Z, width, height, eye min/max. Cells are 25 cm square.
GRIDS = [(-8,-7,64,34,1.82,1.86), (-16,-9,20,24,-4.15,-4.05)]


class Scene:
    def __init__(self, folder):
        import json
        self.folder = folder
        data = (folder/'scene.bin').read_bytes()
        magic, nm, ni, nt, nw = struct.unpack_from('<8s4I', data)
        assert magic == b'PGSCN006' and ni < 65535
        end = 104+52*nm+76*ni
        self.crc = zlib.crc32(data[104:end])
        self.batches = list(struct.iter_unpack('<24sIII4f',data[104:104+52*nm]))
        self.items = list(struct.iter_unpack('<III16f',data[104+52*nm:end]))
        self.tex = list(struct.iter_unpack('<24sII',data[end:end+32*nt]))
        start = end+32*nt
        self.worlds = list(struct.iter_unpack('<160sI',data[start:start+164*nw]))
        start += 164*nw+28
        assert data[start:start+8] == b'PGLIT001'
        self.light = np.frombuffer(data, '<u4', ni, start+32)
        report = json.loads((folder/'runtime-report.json').read_bytes())
        self.names = [report['batches'][i[0]]['source'].split('/')[-1] for i in self.items]
        self.geometry = {}

    def mesh(self, i):
        if i not in self.geometry:
            batch, flags, world, *matrix = self.items[i]
            key, nv, ni, *_ = self.batches[batch]
            raw = (self.folder/'mesh'/(key.rstrip(b'\0').decode()+'.p3m')).read_bytes()
            assert struct.unpack_from('<II', raw) == (nv,ni)
            v = np.frombuffer(raw,'<f4',nv*6,8).reshape(-1,6)[:,:3].astype(float)
            idx = np.frombuffer(raw,'<u2',ni,8+24*nv).reshape(-1,3)
            m = np.array(matrix).reshape(4,4)
            self.geometry[i] = v @ m[:3,:3].T + m[:3,3], idx, v, m
        return self.geometry[i]


def face_pairs(scene):
    for i, name in enumerate(scene.names):
        batch, flags, world, *_ = scene.items[i]
        if name not in SOLIDS or flags != 6 or scene.light[i] not in (1,2):
            continue
        _, _, count, mat, *_ = scene.batches[batch]
        if count>=3000 or mat & 0xe8000000:
            continue
        v, idx, _, m = scene.mesh(i)
        assert np.linalg.det(m[:3,:3]) > 0
        # Merge only adjacent, consistently wound, planar convex pairs.
        for a,b in zip(idx[::2],idx[1::2]):
            common = set(a) & set(b)
            if len(common)!=2 or len(set(a))!=3 or len(set(b))!=3:
                continue
            j = next(j for j,k in enumerate(a) if k not in common)
            first, second, third = np.roll(a,-j)
            fourth = next(k for k in b if k not in common)
            q = v[[first,second,fourth,third]]
            n = np.cross(q[1]-q[0],q[3]-q[0])
            if np.linalg.norm(n)<1.0:
                continue
            n /= np.linalg.norm(n)
            if abs((q[2]-q[0])@n)>1e-5 or np.cross(v[b[1]]-v[b[0]],v[b[2]]-v[b[0]])@n<1:
                continue
            edges = np.cross(n, np.roll(q,-1,axis=0)-q)
            edges /= np.linalg.norm(edges,axis=1)[:,None]
            if np.min(((np.roll(q,-2,axis=0)-q)*edges).sum(1))<.1:
                continue
            yield i,q,n,edges


def panels(scene):
    # A wall split into upper and lower rectangles can cover a prop that
    # straddles the seam. Require an exactly shared edge and straight sides.
    faces=list(face_pairs(scene))
    yield from faces
    for index,(i,q,n,edges) in enumerate(faces):
        for j,r,m,_ in faces[:index]:
            if i!=j or n@m<.999999:
                continue
            for a,b in zip(*np.where((q[:,None]==r).all(2))):
                if not np.array_equal(q[(a+1)%4],r[b-1]):
                    continue
                merged=np.array([q[a-1],r[(b+1)%4],r[(b+2)%4],q[(a+2)%4]])
                if max(abs((merged-q[a])@n))>1e-5:
                    continue
                sides=np.cross(n,np.roll(merged,-1,axis=0)-merged)
                sides/=np.linalg.norm(sides,axis=1)[:,None]
                if (abs((merged[1]-q[a])@edges[a-1])<1e-5 and
                    abs((merged[2]-q[(a+1)%4])@edges[(a+1)%4])<1e-5 and
                    np.min(((np.roll(merged,-2,axis=0)-merged)*sides).sum(1))>.1):
                    yield i,merged,n,sides


def cells():
    for x,z,w,h,lo,hi in GRIDS:
        u,v = np.meshgrid(np.arange(w),np.arange(h))
        yield np.column_stack((x+(u.ravel()+.5)/4,np.full(w*h,(lo+hi)/2),z+(v.ravel()+.5)/4)), \
              np.array([.125+.025,(hi-lo)/2+.001,.125+.025])


def walk_points():
    """Return one reachable sample near the centre of each occupied cell."""
    data=(ROOT/'source/lounge_walkmap.inc').read_text()
    start=0
    for level,(x,z,w,h,lo,hi) in zip(('bar','lose'),GRIDS):
        desc=data.split('WalkMap '+level+'_map={')[1]
        ox,oz,width,height=map(int,desc.split(',')[:4])
        bits=data.split(level+'_map_cells[]={')[1].split('};')[0]
        mask=np.unpackbits(np.array(re.findall(r'\d+',bits),dtype=np.uint8),bitorder='little')
        v,u=np.where(mask.reshape(height,width))
        u+=(ox-x)*40
        v+=(oz-z)*40
        assert min(u)>=0 and max(u)<10*w and min(v)>=0 and max(v)<10*h
        best={}
        for a,b in zip(u.tolist(),v.tolist()):
            key=start+a//10+w*(b//10)
            d=(a%10-5)**2+(b%10-5)**2
            if key not in best or d<best[key][0]:
                best[key]=(d,(x+a/40,(lo+hi)/2,z+b/40))
        for key,(_,point) in best.items():
            yield key,point
        start+=w*h


def bake(scene):
    # At the maximum supported 80-degree horizontal field of view, the
    # off-axis eye moves <14 mm. Expand every cell by 25 mm on both axes.
    camera = list(cells())
    grid = [dict() for _ in range(sum(len(c) for c,_ in camera))]
    walls = list(panels(scene))
    for i,(batch,flags,world,*_) in enumerate(scene.items):
        key,_,count,mat,*_ = scene.batches[batch]
        if key.rstrip(b'\0')==b'fbb47dd13db84e95':  # animated drink rack
            continue
        if count<3000 or flags not in (6,38,4) or mat & 0xe0000000:
            continue
        v=scene.mesh(i)[0]
        box=(v.max(0)+v.min(0))/2+SIGNS*(np.ptp(v,axis=0)/2+.005)
        for wall,q,n,edges in walls:
            behind=(q[0]-box)@n
            if min(behind)<.35:
                continue
            # For each edge E of the inset quad, intersection is inside iff
            # E(eye) + distance(eye)*E(target)/behind(target) > 0.
            # The ratio reaches its minimum at a box corner. The remaining
            # test is affine in the eye, so bound the entire cell, not a ray.
            ratios=(((box[:,None,:]-q)*edges).sum(2)-.05)/behind[:,None]
            planes=edges+ratios.min(0)[:,None]*n
            start=0
            for centres,extent in camera:
                front=(centres-q[0])@n > .12+extent@abs(n)
                threshold=(planes*q).sum(1)+.05+abs(planes)@extent
                inside=(centres@planes.T > threshold).all(1)
                for cell in np.flatnonzero(front & inside):
                    grid[start+cell].setdefault(i,wall)
                start+=len(centres)
    occupied=dict(walk_points())
    return [cell if j in occupied else {} for j,cell in enumerate(grid)]


def emit(scene,grid):
    records={():0}
    entries=[(0,0)]
    offsets=[]
    for cell in grid:
        key=tuple(cell.items())
        if key not in records:
            records[key]=len(entries)
            entries.extend(key)
            entries.append((0,0))
        offsets.append(records[key])
    assert len(entries)<65536
    solids=sorted(set(wall for prop,wall in entries if wall))
    assert all(prop and wall and prop not in solids for prop,wall in entries if prop or wall)
    lines=['/* Generated by tools/scene_occlusion.py. Offsets into (prop, solid) lists. */',
           f'#define OCCLUSION_LAYOUT 0x{scene.crc:08x}u',
           f'#define OCCLUSION_INSTANCES {len(scene.items)}',
           'static const uint16_t occlusion_solids[]={'+','.join(map(str,solids))+'};',
           'static const OcclusionGrid occlusion_grids[]={']
    start=0
    for x,z,w,h,lo,hi in GRIDS:
        lines.append(f'    {{{x},{z},{w},{h},{start},{lo}f,{hi}f}},')
        start+=w*h
    lines+=['};','static const uint16_t occlusion_offsets[]={']
    lines+=['    '+','.join(map(str,offsets[i:i+16]))+',' for i in range(0,len(offsets),16)]
    lines+=['};','static const OcclusionPair occlusion_pairs[]={']
    lines+=['    '+','.join('{%d,%d}'%p for p in entries[i:i+10])+',' for i in range(0,len(entries),10)]
    print(len(records),'lists,',len(entries)*4+len(offsets)*2,'bytes')
    return '\n'.join(lines+['};',''])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args=parser.parse_args()
    scene=Scene(SCENE)
    result=emit(scene,bake(scene))
    if args.check:
        assert result==OUTPUT.read_text('ascii')
    else:
        OUTPUT.write_text(result,encoding='ascii',newline='\n')
