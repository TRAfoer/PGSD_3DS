"""Check simplification provenance, material/UV seams and surface validation."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/asset-converters'))
from original_lods import (LIB_SOURCE, Simplifier, attributes_and_locks,
    geometric_check, point_triangle_distances, sha256, simplify_mesh, source_arrays)


def split_grid():
    positions=[];uv=[];indices=[];sections=[]
    side=12
    for section in range(2):
        base=len(positions);first=len(indices)
        for y in range(side+1):
            for x in range(side+1):
                positions.append(((section+x/side)/2,y/side,0))
                uv.append(((x/side+section*3,y/side),(x/side*.4,y/side*.8)))
        for y in range(side):
            for x in range(side):
                a=base+y*(side+1)+x;b=a+1;c=a+side+1;d=c+1
                indices.extend((a,b,c,b,d,c))
        sections.append(dict(material=section,first_index=first,triangles=(len(indices)-first)//3))
    position=np.asarray(positions,np.float32)
    arrays=dict(position=position,uv=np.asarray(uv,np.float32),indices=np.asarray(indices,np.uint32),
                normal=np.tile(np.asarray((0,0,1),np.float32),(len(position),1)),
                color=np.tile(np.asarray((255,128,17,255),np.uint8),(len(position),1)))
    return arrays,sections


class SurfaceDistance(unittest.TestCase):
    def test_face_edge_and_degenerate_distance(self):
        tri=np.asarray([[[[0,0,0],[1,0,0],[0,1,0]]]],float)
        for point,distance in (([.2,.2,2],2),([2,0,0],1),([.5,.5,0],0)):
            self.assertAlmostEqual(point_triangle_distances(np.asarray([point]),tri)[0],distance)
        collapsed=np.zeros((1,1,3,3))
        self.assertAlmostEqual(point_triangle_distances(np.asarray([[0,3,4]]),collapsed)[0],5)

    def test_long_triangle_not_rejected_by_centroid_search(self):
        # The broad covering face has a distant centroid. Sixteen nearby small
        # faces must not hide it from the independent surface validator.
        broad=np.asarray([[-100,0,0],[100,0,0],[0,100,0]],np.float32)
        positions=[*broad]
        for index in range(18):
            x=index*.001
            positions.extend(((x,0,.2),(x+.001,0,.2),(x,.001,.2)))
        destination=dict(position=np.asarray(positions,np.float32),indices=np.arange(len(positions),dtype=np.uint32))
        source=dict(position=np.asarray([[0,.01,0],[.01,.01,0],[0,.02,0]],np.float32),indices=np.arange(3,dtype=np.uint32))
        from original_lods import sampled_distance
        error,_=sampled_distance(source,destination,.01)
        self.assertLess(error,1e-7)

    def test_displaced_surface_is_rejected(self):
        source,_=split_grid();moved={key:value.copy() for key,value in source.items()}
        moved['position'][:,2]+=.03
        self.assertFalse(geometric_check(source,moved,.01,np.sqrt(2))['accepted'])


@unittest.skipUnless((LIB_SOURCE/'src/meshoptimizer.h').is_file(),'Local meshoptimizer checkout required')
class AttributeSimplification(unittest.TestCase):
    def test_sections_uv_islands_and_original_attributes_survive(self):
        source,sections=split_grid()
        _,_,_,locks,diagonal=attributes_and_locks(source,sections)
        boundary=np.isclose(source['position'][:,0],.5)
        self.assertTrue(np.all((locks[boundary]&1)!=0))
        output,records,metrics=simplify_mesh(source,sections,80,.005,Simplifier())
        self.assertLess(len(output['indices']),len(source['indices'])//2)
        mapping=metrics['original_vertex_map']
        for key in ('position','normal','uv','color'):
            np.testing.assert_array_equal(output[key],source[key][mapping])
        # Every section boundary point, including both UV-island copies, stays.
        self.assertTrue(set(np.flatnonzero(boundary)).issubset(set(mapping)))
        for record in records:
            face_ids=output['indices'][record['first_index']:record['first_index']+record['triangles']*3]
            x=output['position'][face_ids,0]
            self.assertTrue(np.all(x<=.5) if record['material']==0 else np.all(x>=.5))
        faces=output['position'][output['indices'].reshape(-1,3)]
        self.assertTrue(np.all(np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0])[:,2]>=0))
        self.assertTrue(geometric_check(source,output,.01,diagonal)['accepted'])

    def test_remote_original_fragment_is_never_pruned(self):
        source,sections=split_grid();start=len(source['position'])
        source['position']=np.concatenate((source['position'],np.asarray([[50,50,0],[50.01,50,0],[50,50.01,0]],np.float32)))
        source['normal']=np.concatenate((source['normal'],np.tile(np.asarray([0,0,1],np.float32),(3,1))))
        source['uv']=np.concatenate((source['uv'],np.zeros((3,2,2),np.float32)))
        source['color']=np.concatenate((source['color'],np.full((3,4),255,np.uint8)))
        source['indices']=np.r_[source['indices'],np.arange(start,start+3,dtype=np.uint32)]
        sections[-1]['triangles']+=1
        output,_,metrics=simplify_mesh(source,sections,40,.01,Simplifier())
        original_faces=metrics['original_vertex_map'][output['indices']].reshape(-1,3)
        self.assertTrue(np.any(np.all(original_faces==np.arange(start,start+3),axis=1)))
        self.assertGreaterEqual(metrics['unchanged_small_components'],1)


MANIFEST=ROOT/'.local/original-full/scene/lods/manifest.json'
@unittest.skipUnless(MANIFEST.is_file(),'Full original LOD conversion not present')
class FullOriginalLods(unittest.TestCase):
    def test_all_meshes_hashes_sections_and_exact_vertex_provenance(self):
        report=json.loads(MANIFEST.read_bytes());scene=MANIFEST.parent.parent
        catalog=json.loads((scene/'scene-catalog.json').read_bytes())
        self.assertEqual(set(report['meshes']),set(catalog['meshes']))
        self.assertLess(report['lod_active_triangles'],report['source_active_triangles']*.35)
        for package,record in report['meshes'].items():
            with self.subTest(package=package):
                path=scene/record['file'];source_path=scene/record['source_file']
                self.assertEqual(sha256(path),record['output_sha256'])
                self.assertEqual(sha256(source_path),record['source_sha256'])
                self.assertEqual(sha256(scene/catalog['meshes'][package]['lods'][0]['file']),record['lod0_sha256'])
                data=source_arrays(path);self.assertEqual(len(data['indices'])//3,record['triangles'])
                expected=0
                for section in record['sections']:
                    self.assertEqual(section['first_index'],expected)
                    expected+=section['triangles']*3
                self.assertEqual(expected,len(data['indices']))
                if record['kind']=='meshoptimizer_attributes':
                    self.assertTrue(record['accepted'])
                    self.assertLessEqual(record['sampled_error_relative_diagonal'],.01001)
                    vertex_map=scene/record['vertex_map']
                    self.assertEqual(sha256(vertex_map),record['vertex_map_sha256'])
                    mapping=np.load(vertex_map);source=source_arrays(source_path)
                    for key in ('position','normal','uv','color'):
                        np.testing.assert_array_equal(data[key],source[key][mapping] if len(source[key]) else source[key])


if __name__=='__main__':unittest.main()
