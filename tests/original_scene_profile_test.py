"""Conservative object-box culling under rotation, reflection and scaling."""
from itertools import product
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools/asset-converters'))
from original_scene_profile import box_visible,camera_planes


class ObjectBoxCulling(unittest.TestCase):
    def test_long_offscreen_prop_sphere_false_positive(self):
        view,sides=camera_planes(np.zeros(3),np.asarray([0,0,-1]),60)
        planes=sides@view;centre=np.asarray([2,0,-1]);extent=np.asarray([.1,10,.1])
        radius=float(np.linalg.norm(extent))
        self.assertTrue(np.all(planes@centre>=-radius*np.linalg.norm(planes,axis=1)))
        self.assertFalse(box_visible(centre,extent,planes,np.zeros(4)))

    def test_rejection_has_separating_plane_for_all_box_corners(self):
        rng=np.random.default_rng(19)
        view,sides=camera_planes(np.asarray([.3,1.7,.4]),np.asarray([0,1,-2]),43)
        eye=np.asarray([.3,1.7,.4]);corners=np.asarray(list(product((-1,1),repeat=3)))
        rejected=0
        for _ in range(300):
            matrix=rng.normal(size=(3,3));translation=rng.uniform(-8,8,size=3)
            centre=rng.uniform(-1,1,size=3);extent=rng.uniform(.01,3,size=3)
            planes=sides@view@matrix;offset=sides@view@(translation-eye)
            if not box_visible(centre,extent,planes,offset):
                rejected+=1
                world=(centre+corners*extent)@matrix.T+translation
                distances=(world-eye)@view.T@sides.T
                self.assertTrue(np.any(np.all(distances<0,axis=0)))
        self.assertGreater(rejected,30)


if __name__=='__main__':unittest.main()
