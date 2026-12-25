"""Portable checks for the light baker. GPU probes exercise the full output."""
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/asset-converters"))
from scene_lighting import chart_samples,incident,shadow_mask,grille_visibility,gallery_light,SIZE
from scene_pack import tile_rgb565


class Distances:
    def __init__(self,values):
        self.values=values

    def run(self,origins,directions,query):
        assert query=="DISTANCE" and len(origins)==len(directions)==len(self.values)
        return np.asarray(self.values)


class Baking(unittest.TestCase):
    def test_gallery_rays_stop_between_rail_and_grille(self):
        class Cabinet:
            def run(self,p,d,query):
                # The first ray hits the grille. The second would reach the
                # lamp housing only if the ray were allowed to continue.
                np.testing.assert_allclose((p+d)[:,2],-4.12,atol=1.e-5)
                return (np.array([-4.09,-4.15])-p[:,2])/d[:,2]
        p=np.float32([[1.,2.,1.22],[2.,3.,1.18]])
        direction=np.float32([-.038,2.33,-4.39])-p
        np.testing.assert_array_equal(grille_visibility(Cabinet(),p,direction,.0035),[[0],[1]])

    def test_glass_reflects_room_without_diffuse_light(self):
        points=np.float32([[0,1.9,1.22],[0,3.2,1.22]])
        colour=np.zeros_like(points)
        glass=dict(gallery="glass",slice=slice(0,2),reflection=.33)
        gallery_light(None,dict(lights=[]),[glass],points,None,colour)
        self.assertTrue((colour[0]>colour[1]).all() and (colour[1]>0).all())
        self.assertTrue((colour[:,2]>colour[:,1]).all())

    def test_only_geometry_before_emitter_blocks_light(self):
        rays=np.ones((3,3))
        mask=shadow_mask(Distances([.8,1.2,1.e37]),rays,rays)
        np.testing.assert_array_equal(mask,[False,True,True])

    def test_spot_cone_distance_and_back_face(self):
        light=dict(kind="SpotLightComponent",xyz=[0,1,0],direction=[0,-1,0],
                   rgb=[1,.5,0],intensity=10,radius=4,shadows=False,
                   inverse_square=True,inner=10,outer=25)
        pos=np.float32([[0,0,0],[0,-1,0],[1,0,0],[0,0,0],[0,-4,0]])
        norm=np.tile(np.float32([0,1,0]),(5,1))
        norm[3]*=-1
        rgb=incident(None,dict(lights=[light]),pos,norm)
        self.assertGreater(rgb[0,0],4*rgb[1,0])
        np.testing.assert_allclose(rgb[0,1],rgb[0,0]/2)
        np.testing.assert_array_equal(rgb[2:],np.zeros((3,3)))

    def test_atlas_sample_uses_world_space_barycentrics(self):
        uv=np.float32([[0,0],[4,0],[0,4]])/SIZE
        pos=np.float32([[1,3,0],[5,3,0],[1,3,4]])
        n=np.tile([0,1,0],(3,1))
        ids,p,normal=chart_samples(uv,np.int32([[0,1,2]]),pos,n)
        np.testing.assert_allclose(p[ids==0],[[1.5,3,.5]])
        np.testing.assert_allclose(p[ids==SIZE+1],[[2.5,3,1.5]])
        np.testing.assert_allclose(normal,np.tile([0,1,0],(len(ids),1)))

    def test_opaque_texture_channels_and_storage_origin(self):
        pixels=np.zeros((8,8,4),np.uint8)
        pixels[-1,0:2,:3]=[[255,0,0],[0,255,0]]
        pixels[-2,0,:3]=[0,0,255]
        data=np.frombuffer(tile_rgb565(Image.fromarray(pixels)),"<u2")
        np.testing.assert_array_equal(data[:3],[0xf800,0x07e0,0x001f])


if __name__=="__main__":
    unittest.main()
