"""Validate the real source drink packet when the locally licensed assets exist."""
from pathlib import Path
import json
import struct
import sys
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/asset-converters'))
from original_drinks import HEADER,DRINK,GEOMETRY,VERTEX


@unittest.skipUnless((ROOT/'.local/original-full/drinks/drinks.bin').exists(),'Original source drink packet is local only')
class OriginalDrinkPacket(unittest.TestCase):
    def test_source_identity_geometry_and_placement(self):
        folder=ROOT/'.local/original-full'
        data=(folder/'drinks/drinks.bin').read_bytes()
        magic,drinks,geometries,vertices,planes,templates=HEADER.unpack_from(data)
        self.assertEqual((magic,drinks,geometries,vertices,planes,templates),(b'PGDRK001',12,2,102,54,2))
        catalog=json.loads((folder/'drinks/drink-catalog.json').read_bytes())
        offset=HEADER.size
        for source in catalog['drinks']:
            id,alcohol,tp,flags,texture=DRINK.unpack_from(data,offset);offset+=DRINK.size
            self.assertEqual((id,alcohol,tp),(source['id'],source['properties'].get('Alcohol',0),source['properties'].get('TP',0)))
            self.assertEqual(texture.rstrip(b'\0').decode(),source['texture_id'])
        first,count=GEOMETRY.unpack_from(data,offset)
        self.assertEqual((first,count),(0,6))
        first,count=GEOMETRY.unpack_from(data,offset+GEOMETRY.size)
        self.assertEqual((first,count),(6,96))
        offset+=2*GEOMETRY.size
        matrices=np.frombuffer(data,'<f4',54*16,offset).reshape(54,4,4)
        self.assertTrue(np.isfinite(matrices).all())
        np.testing.assert_allclose(matrices[:6,0,3],[-.5,-.3,-.1,.1,.3,.5],atol=1e-6)
        np.testing.assert_allclose(matrices[:6,1,3],[1.2014152]*6,atol=1e-6)
        np.testing.assert_allclose(matrices[:6,2,3],[-1.4]*6,atol=1e-6)
        offset+=54*64
        self.assertEqual(struct.unpack_from('<6I',data,offset),(60,3,3,40,4,2))
        offset+=templates*12+24+24+28
        self.assertEqual(len(data)-offset,vertices*VERTEX.itemsize)
        mesh=np.frombuffer(data,VERTEX,vertices,offset)
        self.assertTrue(np.isfinite(mesh['position']).all())
        self.assertTrue(np.isfinite(mesh['uv']).all())
        # Bottle mesh retains its shipped bottom pivot and100cm local height.
        np.testing.assert_allclose(mesh['position'][:6,2].min(),-1,atol=1e-6)
        np.testing.assert_allclose(mesh['position'][:6,2].max(),0,atol=1e-6)


if __name__=='__main__':unittest.main()
