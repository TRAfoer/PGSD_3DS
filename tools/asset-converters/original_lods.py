"""Make seam-preserving original-mesh LODs with checked meshoptimizer QEM error.

Run `python -B tools/asset-converters/original_lods.py` after original_scene.py.
Requires NumPy, SciPy, Git and g++; the pinned MIT meshoptimizer source is
checked out and built under .local only. Original native NPZs remain untouched.
The output manifest contains drop-in scene-catalog LOD records and diagnostics;
triangle goals yield to the 1% sampled surface limit and UV/material constraints.
"""
from __future__ import annotations
import argparse
from collections import Counter
import ctypes as ct
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ROOT=Path(__file__).resolve().parents[2]
LIB_SOURCE=ROOT/'.local/thirdparty/meshoptimizer'
LIB_REVISION='67a14bf4845963b35b67f857234ab3baf62260d9'
WRAPPER='''#include "meshoptimizer.h"
extern "C" __declspec(dllexport) size_t pgsd_simplify(unsigned int* out,const unsigned int* indices,size_t count,
 const float* positions,size_t vertices,const float* attributes,size_t attribute_count,const float* weights,
 const unsigned char* locks,size_t target,float error,unsigned int flags,float* result_error) {
 return meshopt_simplifyWithAttributes(out,indices,count,positions,vertices,12,attributes,attribute_count*4,
 weights,attribute_count,locks,target,error,flags,result_error);
}
'''


def sha256(path):
    with Path(path).open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


class Simplifier:
    def __init__(self):
        if not (LIB_SOURCE/'src/meshoptimizer.h').is_file():
            LIB_SOURCE.parent.mkdir(parents=True,exist_ok=True)
            subprocess.run(['git','clone','--no-checkout','https://github.com/zeux/meshoptimizer',str(LIB_SOURCE)],check=True)
            subprocess.run(['git','checkout','--detach',LIB_REVISION],cwd=LIB_SOURCE,check=True)
        self.revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=LIB_SOURCE,text=True).strip()
        if self.revision!=LIB_REVISION:
            raise ValueError('meshoptimizer checkout must be pinned to '+LIB_REVISION)
        subprocess.run(['git','diff','--exit-code','--quiet','--','src'],cwd=LIB_SOURCE,check=True)
        work=ROOT/'.local/lods'
        work.mkdir(parents=True,exist_ok=True)
        signature=hashlib.sha256((WRAPPER+self.revision).encode()).hexdigest()
        dll=work/('meshoptimizer_pgsd_'+signature[:12]+'.dll')
        signature_file=work/'build.json'
        if not dll.is_file() or not signature_file.is_file() or json.loads(signature_file.read_bytes()).get('signature')!=signature:
            wrapper=work/'meshoptimizer_pgsd.cpp'
            wrapper.write_text(WRAPPER,encoding='ascii')
            subprocess.run(['g++','-O2','-DNDEBUG','-std=c++17','-shared','-static-libgcc','-static-libstdc++',
                            '-I'+str(LIB_SOURCE/'src'),str(wrapper),
                            *[str(path) for path in sorted((LIB_SOURCE/'src').glob('*.cpp'))],'-o',str(dll)],check=True)
            signature_file.write_text(json.dumps(dict(signature=signature,revision=self.revision,dll_sha256=sha256(dll))),encoding='utf8')
        library=ct.CDLL(str(dll))
        self.call=library.pgsd_simplify
        self.call.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t,ct.c_void_p,
                            ct.c_size_t,ct.c_void_p,ct.c_void_p,ct.c_size_t,ct.c_float,ct.c_uint,ct.c_void_p]
        self.call.restype=ct.c_size_t
        self.dll_sha256=sha256(dll)

    def simplify(self,indices,positions,attributes,weights,locks,target,error,permissive=True,lock_border=True):
        indices=np.ascontiguousarray(indices,dtype=np.uint32)
        output=np.empty_like(indices)
        positions=np.ascontiguousarray(positions,dtype=np.float32)
        attributes=np.ascontiguousarray(attributes,dtype=np.float32)
        weights=np.ascontiguousarray(weights,dtype=np.float32)
        locks=np.ascontiguousarray(locks,dtype=np.uint8)
        result=ct.c_float()
        # Sparse + absolute error; permissive may collapse normal-only splits,
        # while Protect vertices keep all UV/colour discontinuities intact.
        # Lock geometric borders as well: a plane-distance metric otherwise
        # cannot protect the in-plane silhouette of thin reliefs/open sheets.
        options=(1 if lock_border else 0)|2|4|(32 if permissive else 0)
        count=self.call(output.ctypes.data,indices.ctypes.data,len(indices),positions.ctypes.data,len(positions),
                        attributes.ctypes.data,attributes.shape[1],weights.ctypes.data,locks.ctypes.data,
                        min(len(indices),max(3,target*3)),error,options,ct.byref(result))
        if count>len(indices) or count%3 or not np.isfinite(result.value) or result.value>error*1.001:
            raise ValueError('Invalid simplifier result/error')
        return output[:count].copy(),float(result.value)


def source_arrays(path):
    with np.load(path) as archive:arrays={key:archive[key].copy() for key in archive.files}
    count=len(arrays['position'])
    if arrays['position'].shape!=(count,3) or arrays['normal'].shape!=(count,3):raise ValueError('Mesh vertex layout')
    if not np.isfinite(arrays['position']).all() or not np.isfinite(arrays['uv']).all():raise ValueError('Non-finite mesh')
    if len(arrays['indices'])%3 or arrays['indices'].max(initial=0)>=count:raise ValueError('Mesh index bounds')
    return arrays


def attributes_and_locks(arrays,sections):
    position=np.asarray(arrays['position'],np.float32)
    diagonal=float(np.linalg.norm(np.ptp(position,axis=0)))
    scale=max(diagonal,1e-12)
    normalized=(position-position.mean(axis=0))/scale
    # Connectivity tolerates sub-micron exporter roundoff. Output coordinates
    # remain exact original samples; this quantization is never written out.
    normalized=np.round(normalized,7).astype(np.float32)
    _,groups=np.unique(normalized,axis=0,return_inverse=True)
    uv=np.asarray(arrays['uv'],np.float32).reshape(len(position),-1)
    colour=np.asarray(arrays['color'])
    appearance=uv
    if len(colour):appearance=np.concatenate((appearance,colour.astype(np.float32)/255),axis=1)
    order=np.argsort(groups,kind='stable')
    starts=np.r_[0,np.flatnonzero(np.diff(groups[order]))+1]
    minima=np.minimum.reduceat(appearance[order],starts,axis=0)
    maxima=np.maximum.reduceat(appearance[order],starts,axis=0)
    seam=np.any(maxima-minima>1e-6,axis=1)
    locks=np.where(seam[groups],2,0).astype(np.uint8)
    # Boundaries between material sections retain their exact original positions.
    owners=np.full(len(starts),-1,np.int32)
    section_boundary=np.zeros(len(starts),bool)
    for index,section in enumerate(sections):
        first=section['first_index'];count=section['triangles']*3
        used=np.unique(groups[arrays['indices'][first:first+count]])
        section_boundary[used]|=(owners[used]>=0)&(owners[used]!=index)
        owners[used]=index
    locks[section_boundary[groups]]=1
    attributes=np.concatenate((appearance,np.asarray(arrays['normal'],np.float32)),axis=1)
    weights=np.r_[np.ones(appearance.shape[1]),np.full(3,0.025)].astype(np.float32)
    if attributes.shape[1]>32:raise ValueError('Too many vertex attributes')
    return normalized,attributes,weights,locks,diagonal


def simplify_mesh(arrays,sections,target,error,simplifier):
    positions,attributes,weights,locks,diagonal=attributes_and_locks(arrays,sections)
    total=sum(section['triangles'] for section in sections)
    output,section_records,maximum=[],[],0.0
    component_count,small_components=0,0
    first=0
    for section in sections:
        offset=section['first_index'];indices=arrays['indices'][offset:offset+section['triangles']*3]
        # Process geometric connected components separately. Otherwise an
        # entire tiny closed detail can collapse away with a zero plane score,
        # even without meshopt_SimplifyPrune. Preserve all <=12-face components
        # exactly, including remote flecks present in the original asset.
        faces=indices.reshape(-1,3)
        _,groups=np.unique(positions,axis=0,return_inverse=True)
        joined=groups[faces]
        graph=coo_matrix((np.ones(len(faces)*2,np.uint8),
            (np.r_[joined[:,0],joined[:,1]],np.r_[joined[:,1],joined[:,2]])),shape=(int(groups.max())+1,)*2)
        _,labels=connected_components(graph,directed=False)
        face_labels=labels[joined[:,0]]
        parts=[]
        for label in np.unique(face_labels):
            component=faces[face_labels==label].reshape(-1)
            component_count+=1
            if len(component)<=36:
                small_components+=1;parts.append(component.copy());continue
            goal=max(4,round(target*(len(component)//3)/max(1,total)))
            reduced,result=simplifier.simplify(component,positions,attributes,weights,locks,goal,error)
            if not len(reduced):reduced=component.copy();result=0
            maximum=max(maximum,result)
            parts.append(reduced)
        reduced=np.concatenate(parts) if parts else indices.copy()
        output.append(reduced)
        section_records.append(dict(section,first_index=first,triangles=len(reduced)//3))
        first+=len(reduced)
    indices=np.concatenate(output) if output else np.empty(0,np.uint32)
    used,remap=np.unique(indices,return_inverse=True)
    result={key:(value[used].copy() if key!='indices' and len(value)==len(arrays['position']) else value.copy()) for key,value in arrays.items()}
    result['indices']=remap.astype(np.uint32)
    for section in section_records:
        values=result['indices'][section['first_index']:section['first_index']+section['triangles']*3]
        section.update(min_vertex=int(values.min()),max_vertex=int(values.max()))
    return result,section_records,dict(qem_error_relative_diagonal=maximum,diagonal=diagonal,
                                      seam_vertices=int(np.count_nonzero(locks&2)),
                                      section_boundary_locked_vertices=int(np.count_nonzero(locks&1)),
                                      geometric_components=component_count,unchanged_small_components=small_components,
                                      original_vertex_map=used)


def point_triangle_distances(points,triangles):
    a,b,c=(triangles[:,:,i,:] for i in range(3))
    p=points[:,None,:]
    ab,ac,ap=b-a,c-a,p-a
    normal=np.cross(ab,ac)
    nn=np.einsum('...i,...i->...',normal,normal)
    signed=np.einsum('...i,...i->...',ap,normal)
    aa=np.einsum('...i,...i->...',ab,ab);cc=np.einsum('...i,...i->...',ac,ac)
    cross=np.einsum('...i,...i->...',ab,ac)
    pa=np.einsum('...i,...i->...',ap,ab);pc=np.einsum('...i,...i->...',ap,ac)
    denominator=aa*cc-cross*cross
    u=np.divide(cc*pa-cross*pc,denominator,out=np.zeros_like(pa),where=denominator>1e-30)
    v=np.divide(aa*pc-cross*pa,denominator,out=np.zeros_like(pc),where=denominator>1e-30)
    inside=(denominator>1e-30)&(u>=0)&(v>=0)&(u+v<=1)
    distance=np.where(inside,np.divide(signed*signed,nn,out=np.full_like(nn,np.inf),where=nn>1e-30),np.inf)
    for start,end in ((a,b),(b,c),(c,a)):
        direction=end-start
        length=np.einsum('...i,...i->...',direction,direction)
        amount=np.divide(np.einsum('...i,...i->...',p-start,direction),length,out=np.zeros_like(length),where=length>1e-30)
        nearest=start+np.clip(amount,0,1)[...,None]*direction
        delta=p-nearest
        distance=np.minimum(distance,np.einsum('...i,...i->...',delta,delta))
    return np.sqrt(np.maximum(0,distance.min(axis=1)))


def sampled_distance(source,destination,bound):
    triangles=np.asarray(destination['position'],float)[destination['indices'].reshape(-1,3)]
    centres=triangles.mean(axis=1)
    tree=cKDTree(centres)
    lower,upper=triangles.min(axis=1),triangles.max(axis=1)
    radius=float(np.linalg.norm(triangles-centres[:,None,:],axis=2).max(initial=0))
    points=np.asarray(source['position'],float)
    faces=points[source['indices'].reshape(-1,3)]
    points=np.concatenate((points,faces.mean(axis=1),(faces[:,0]+faces[:,1])*.5,
                           (faces[:,1]+faces[:,2])*.5,(faces[:,2]+faces[:,0])*.5))
    maximum=0.0
    for offset in range(0,len(points),4096):
        block=points[offset:offset+4096]
        _,nearest=tree.query(block,k=min(16,len(triangles)))
        nearest=np.asarray(nearest).reshape(len(block),-1)
        distances=point_triangle_distances(block,triangles[nearest])
        # A long triangle's centre may be far away even when its surface is
        # close. Resolve every apparent failure using all triangles that could
        # intersect the error sphere, rather than trusting centroid neighbours.
        for index in np.flatnonzero(distances>bound):
            point=block[index]
            possible=np.asarray(tree.query_ball_point(point,radius+bound),np.intp)
            delta=np.maximum(np.maximum(lower[possible]-point,point-upper[possible]),0)
            possible=possible[np.einsum('ij,ij->i',delta,delta)<=bound*bound*1.00001]
            if len(possible):
                distances[index]=min(distances[index],float(point_triangle_distances(point[None,:],triangles[possible][None,:,:,:])[0]))
        maximum=max(maximum,float(distances.max(initial=0)))
    return maximum,len(points)


def geometric_check(source,destination,error,diagonal):
    bound=max(diagonal,1e-12)*error
    forward,first=sampled_distance(source,destination,bound)
    reverse,second=sampled_distance(destination,source,bound)
    return dict(sampled_surface_error=max(forward,reverse),sampled_error_relative_diagonal=max(forward,reverse)/max(diagonal,1e-12),
                surface_samples=first+second,accepted=max(forward,reverse)<=bound*1.001)


def triangle_budget(diagonal_world_cm,source_count):
    target=300 if diagonal_world_cm<50 else 600 if diagonal_world_cm<120 else 1200 if diagonal_world_cm<250 else 3000
    return min(source_count,target)


def convert(folder,error=0.01,mesh_filter=None):
    folder=Path(folder).resolve()
    scene_dir=folder/'scene'
    catalog=json.loads((scene_dir/'scene-catalog.json').read_bytes())
    output=scene_dir/'lods';output.mkdir(exist_ok=True)
    simplifier=Simplifier()
    counts=Counter();scales={}
    for world,level in catalog['worlds'].items():
        active=world.rsplit('/',1)[-1] in ('LV_Sandbox_MainGame','LV_Sandbox_MainGame_Env','LV_Sandbox_MainGame_Prop',
            'LV_Sandbox_MainGame_GamePlay','LV_Sandbox_MainGame_InteractObject','LV_Sandbox_MainGame_Light_MainGame',
            'LV_Sandbox_Opening_Env')
        for instance in level.get('instances',[]):
            mesh=instance['mesh']
            transform=np.asarray(instance['matrix'],float)[:3,:3]
            scale=float(np.linalg.svd(transform,compute_uv=False).max())
            scales.setdefault(mesh,[]).append(scale)
            if active:counts[mesh]+=1
    records={}
    for number,(package,mesh) in enumerate(sorted(catalog['meshes'].items())):
        if mesh_filter and mesh_filter not in package:continue
        lod0=mesh['lods'][0];source_file=scene_dir/lod0['file'];source=source_arrays(source_file)
        diagonal=float(np.linalg.norm(np.ptp(source['position'],axis=0)))
        world_diagonal=diagonal*max(scales.get(package,[1]))
        target=triangle_budget(world_diagonal,lod0['triangles'])
        selected,sections,info=source,lod0['sections'],dict(qem_error_relative_diagonal=0.0)
        chosen_lod=0;kind='original'
        if lod0['triangles']>target:
            # Consider the source's own lower LODs before synthesizing one.
            for index,lod in sorted(enumerate(mesh['lods']),key=lambda pair:pair[1]['triangles']):
                if index==0 or lod['triangles']>=lod0['triangles']:continue
                native=source_arrays(scene_dir/lod['file'])
                check=geometric_check(source,native,error,diagonal)
                if check['accepted'] and len(native['indices'])<len(selected['indices']):
                    selected,sections,info=native,lod['sections'],dict(check,qem_error_relative_diagonal=None)
                    chosen_lod=index;kind='source_lod'
                    if len(native['indices'])//3<=target:break
            if len(selected['indices'])//3>target:
                attempts=[]
                failed_fraction=None
                # QEM's score is an accumulated plane/attribute metric, not a
                # Hausdorff guarantee. Tighten it until the independent surface
                # check passes; never silently substitute a failed candidate.
                for fraction in (1.0,.65,.4,.25,.12,.05):
                    candidate,candidate_sections,metrics=simplify_mesh(source,lod0['sections'],target,error*fraction,simplifier)
                    if len(candidate['indices'])>=len(selected['indices']):continue
                    check=geometric_check(source,candidate,error,diagonal)
                    attempts.append(dict(qem_limit=error*fraction,triangles=len(candidate['indices'])//3,**check))
                    if check['accepted']:
                        selected,sections,info=candidate,candidate_sections,dict(metrics,**check)
                        chosen_lod=0;kind='meshoptimizer_attributes'
                        if failed_fraction is not None:
                            passed_fraction=fraction
                            for _ in range(2):
                                trial=(passed_fraction+failed_fraction)*.5
                                refined,refined_sections,refined_metrics=simplify_mesh(source,lod0['sections'],target,error*trial,simplifier)
                                refined_check=geometric_check(source,refined,error,diagonal)
                                attempts.append(dict(qem_limit=error*trial,triangles=len(refined['indices'])//3,**refined_check))
                                if refined_check['accepted']:
                                    passed_fraction=trial
                                    if len(refined['indices'])<len(selected['indices']):
                                        selected,sections,info=refined,refined_sections,dict(refined_metrics,**refined_check)
                                else:failed_fraction=trial
                        break
                    failed_fraction=fraction
                info['simplification_attempts']=attempts
        ident=hashlib.sha256(package.encode()).hexdigest()[:16]
        path=output/(ident+'.npz')
        np.savez(path,**selected)
        used=info.pop('original_vertex_map',None)
        if used is not None:
            vertex_map=output/(ident+'.vertex-map.npy')
            np.save(vertex_map,used)
            info.update(vertex_map='lods/'+vertex_map.name,vertex_map_sha256=sha256(vertex_map))
        record=dict(file='lods/'+path.name,vertices=len(selected['position']),triangles=len(selected['indices'])//3,
            sections=sections,source_file=mesh['lods'][chosen_lod]['file'],source_lod=chosen_lod,
            source_package_sha256=mesh.get('package_sha256'),
            source_sha256=sha256(scene_dir/mesh['lods'][chosen_lod]['file']),lod0_sha256=sha256(source_file),
            output_sha256=sha256(path),kind=kind,target_triangles=target,source_triangles=lod0['triangles'],
            world_diagonal_cm=world_diagonal,active_instances=counts[package],error_limit_relative_diagonal=error,
            attributes='Original positions/normals/all UV channels/colours reused byte-for-byte; material sections retained',**info)
        record['goal_met']=record['triangles']<=target
        record['target_miss_reason']=None if record['goal_met'] else (
            'independent_surface_limit' if any(not attempt['accepted'] for attempt in info.get('simplification_attempts',[]))
            else 'topology_uv_material_or_component_constraints')
        records[package]=record
        print(f"LOD {number+1}/{len(catalog['meshes'])}: {package.rsplit('/',1)[-1]} {lod0['triangles']} -> {record['triangles']} (goal {target}, {kind})",flush=True)
    report=dict(version=1,library='zeux/meshoptimizer',library_url='https://github.com/zeux/meshoptimizer',library_license='MIT',
        revision=simplifier.revision,dll_sha256=simplifier.dll_sha256,source_catalog_sha256=sha256(scene_dir/'scene-catalog.json'),
        error_limit_relative_diagonal=error,meshes=records,
        source_active_triangles=sum(r['source_triangles']*r['active_instances'] for r in records.values()),
        lod_active_triangles=sum(r['triangles']*r['active_instances'] for r in records.values()),
        source_unique_triangles=sum(r['source_triangles'] for r in records.values()),
        lod_unique_triangles=sum(r['triangles'] for r in records.values()),
        notes=['No pruning, random sampling, replacement shapes or source modifications.',
               'QEM error bounded by diagonal fraction; independently checked all vertices, face centres and edge midpoints in both directions.',
               'Surface check is sampled, not a formal continuous Hausdorff proof; candidate distances overestimate nearest distance for each sample.',
               'Topology/UV/material constraints can keep a mesh above its triangle goal; such misses remain explicit.'])
    filename='manifest.json' if mesh_filter is None else 'sample-manifest.json'
    (output/filename).write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print('Active triangles:',report['source_active_triangles'],'->',report['lod_active_triangles'],flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=ROOT/'.local/original-full')
    parser.add_argument('--error',type=float,default=.01)
    parser.add_argument('--mesh')
    args=parser.parse_args()
    if not 0<args.error<=.01:parser.error('--error must be >0 and <=0.01')
    convert(args.out,args.error,args.mesh)
