"""Check recovered shader integration and typed Niagara byte ranges."""
from pathlib import Path
import math
import struct
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/asset-converters"))
from original_environment import fog_transmittance,parameter_store


class OriginalEnvironment(unittest.TestCase):
    def test_horizontal_shader_limit_matches_integral(self):
        rho=2**(-2)
        expected=(1-math.log(2)*rho)**(300/830)
        self.assertAlmostEqual(fog_transmittance(300,200,0,0,100,830),expected)
        self.assertAlmostEqual(fog_transmittance(300,200,.0001,0,100,830),expected,places=4)

    def test_fog_depth_and_native_height_change_density(self):
        self.assertEqual(fog_transmittance(0,200,0,0,100,830),1)
        self.assertLess(fog_transmittance(400,200,0,0,100,830),fog_transmittance(200,200,0,0,100,830))
        self.assertGreater(fog_transmittance(400,300,0,0,100,830),fog_transmittance(400,200,0,0,100,830))

    def test_niagara_uses_typed_source_offsets(self):
        store={"ParameterData":list(struct.pack("<4ff",1,.5,.25,1,7)),"SortedParameterOffsets":[
            {"Name":"User.Color","Offset":0,"TypeDef":{"ClassStructOrEnum":{"ObjectName":"Class'LinearColor'"}}},
            {"Name":"User.Count","Offset":16,"TypeDef":{"ClassStructOrEnum":{"ObjectName":"Class'NiagaraFloat'"}}}]}
        result=parameter_store(store)
        self.assertEqual(result["User.Color"]["value"],[1,.5,.25,1])
        self.assertEqual(result["User.Count"]["value"],7)


if __name__=="__main__":unittest.main()
