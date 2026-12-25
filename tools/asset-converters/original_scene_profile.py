"""Read-only source-camera triangle/frustum profile for the original PICA pack."""
import argparse
import json
import math
from pathlib import Path
import struct

import numpy as np

from scene_pack import main_camera, VERTEX

ROOT=Path(__file__).resolve().parents[2]


def camera_planes(eye,target,fov,aspect=16/9):
    forward=np.asarray(target,float)-eye;forward/=np.linalg.norm(forward)
    right=np.cross(forward,[0,1,0]);right/=np.linalg.norm(right)
    up=np.cross(right,forward)
    view=np.stack((right,up,forward))
    vertical=math.tan(math.radians(fov)*.5);horizontal=vertical*aspect
    sides=np.asarray([[1,0,horizontal],[-1,0,horizontal],[0,1,vertical],[0,-1,vertical]],float)
    return view,sides


def box_visible(centre,extent,planes,offset):
    return bool(np.all(planes@centre+offset>=-(np.abs(planes)@extent)))


def profile(folder,camera='match'):
    scene_dir=Path(folder)/'scene'
    packed=json.loads((scene_dir/'runtime-report.json').read_bytes())
    source=json.loads((scene_dir/'scene-catalog.json').read_bytes())
    eye,target,fov,_=main_camera(source,camera)
    view,sides=camera_planes(eye,target,fov)
    local_cache={};sources={};batches=[]
    for instance in packed['instances']:
        if camera=='search' and instance['flags']&8:continue
        if not packed['worlds'][instance['world_id']]['mask']&(2 if camera=='match' else 4) or instance['flags']&1:continue
        batch=packed['batches'][instance['mesh']]
        key=batch['source'];name=key.rsplit('/',1)[-1]
        row=sources.setdefault(key,dict(name=name,active_triangles=0,sphere_triangles=0,box_triangles=0,
            triangle_plane_test_triangles=0,active_draws=0,sphere_draws=0,box_draws=0))
        triangles=batch['indices']//3;row['active_triangles']+=triangles;row['active_draws']+=1
        matrix=np.asarray(instance['matrix'],float)
        planes=sides@view@matrix[:3,:3]
        offset=sides@view@(matrix[:3,3]-eye)
        sphere=bool(np.all(planes@batch['centre']+offset>=-batch['radius']*np.linalg.norm(planes,axis=1)))
        if sphere:row['sphere_triangles']+=triangles;row['sphere_draws']+=1
        ident=batch['id']
        if ident not in local_cache:
            data=(scene_dir/'mesh'/(ident+'.p3m')).read_bytes()
            count,index_count=struct.unpack_from('<II',data)
            vertices=np.frombuffer(data,VERTEX,count,8)['position'].astype(float)
            indices=np.frombuffer(data,'<u2',index_count,8+24*count).reshape(-1,3)
            if len(data)!=8+24*count+2*index_count or indices.max(initial=0)>=count:raise ValueError('PICA mesh layout')
            lo,hi=vertices.min(axis=0),vertices.max(axis=0)
            local_cache[ident]=(vertices,indices,(lo+hi)*.5,(hi-lo)*.5)
        vertices,indices,centre,extent=local_cache[ident]
        box=box_visible(centre,extent,planes,offset)
        if box:row['box_triangles']+=triangles;row['box_draws']+=1
        camera_vertices=(vertices@matrix[:3,:3].T+matrix[:3,3]-eye)@view.T
        distances=camera_vertices@sides.T
        rejected=np.any(np.all(distances[indices]<0,axis=1),axis=1)
        rejected|=np.all(camera_vertices[indices,2]<.03,axis=1)
        rejected|=np.all(camera_vertices[indices,2]>100,axis=1)
        visible=int(np.count_nonzero(~rejected))
        row['triangle_plane_test_triangles']+=visible
        batches.append(dict(source=key,world=instance['world'],export=instance['export'],mesh=instance['mesh'],
            material=batch['material'],triangles=triangles,sphere_visible=sphere,box_visible=box,triangle_plane_test_triangles=visible))
    fields=('active_triangles','sphere_triangles','box_triangles','triangle_plane_test_triangles','active_draws','sphere_draws','box_draws')
    totals={field:sum(row[field] for row in sources.values()) for field in fields}
    report=dict(camera=camera,eye=eye.tolist(),target=target.tolist(),fov_vertical=fov,totals=totals,
        sources=dict(sorted(sources.items(),key=lambda pair:pair[1]['sphere_triangles'],reverse=True)),batches=batches,
        notes=['Read-only: source geometry, LODs and runtime pack are not modified.',
               'Four side planes match the renderer; triangle checks also use near/far limits.',
               'Source-camera estimate excludes occlusion, backface rejection and runtime camera/walker changes.',
               'Per-triangle plane tests are a tighter conservative visibility estimate, not a full rasterizer.'])
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets',type=Path,default=ROOT/'.local/original-full')
    parser.add_argument('--camera',choices=('match','search'),default='match')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    report=profile(args.assets,args.camera)
    print(json.dumps(report['totals'],indent=2))
    if args.output:args.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
