"""Exercise native parameter inheritance and colour-space conversion with synthetic materials."""
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/asset-converters"))
from original_materials import lower_material,bake_material,srgb_to_linear,linear_to_srgb,resource_path


class Props:
    def __init__(self,objects):self.objects=objects
    def object(self,reference):
        path=reference.get("ObjectPath") if isinstance(reference,dict) else reference
        return self.objects.get(path)
    def inherited(self,obj):return obj.get("Properties",{}) if obj else {}


def base():
    return {"Type":"Material","Properties":{},"CachedExpressionData":{
        "RuntimeEntries[1]":{"ParameterInfoSet":[{"Name":"Color"},{"Name":"Base Color Tint"}]},
        "VectorValues":[{"R":0.5,"G":0.25,"B":0.125,"A":1},{"R":1,"G":1,"B":1,"A":1}],
        "RuntimeEntries[3]":{"ParameterInfoSet":[{"Name":"Base Texture"}]},
        "TextureValues":[{"AssetPathName":"/Game/Source.Source"}],
        "RuntimeEntries[8]":{"ParameterInfoSet":[{"Name":"Use Base Color Texture"}]},
        "StaticSwitchValues":[False]}}


class OriginalMaterials(unittest.TestCase):
    def test_parent_defaults_and_false_texture_switch(self):
        recipe=lower_material("/Game/Base",Props({"/Game/Base":base()}),{"/Game/Source":{}})
        self.assertIsNone(recipe["texture"])
        self.assertEqual(recipe["base_tint_linear"],[0.5,0.25,0.125,1])
        self.assertEqual(recipe["strategy"],"source_constant_colour")

    def test_child_override_replaces_same_parameter(self):
        root=base()
        root["CachedExpressionData"]["StaticSwitchValues"]=[True]
        child={"Type":"MaterialInstanceConstant","Properties":{"Parent":"/Game/Base",
            "VectorParameterValues":[{"ParameterInfo":{"Name":"Base Color Tint"},
                                      "ParameterValue":{"R":0.25,"G":0.5,"B":1,"A":1}}]}}
        recipe=lower_material("/Game/Child",Props({"/Game/Base":root,"/Game/Child":child}),{"/Game/Source":{}})
        self.assertEqual(recipe["texture"],"/Game/Source")
        self.assertEqual(recipe["base_tint_linear"],[0.25,0.5,1,1])

    def test_static_override_false_is_respected(self):
        root=base();root["CachedExpressionData"]["StaticSwitchValues"]=[True]
        child={"Properties":{"Parent":"/Game/Base","StaticParametersRuntime":{"StaticSwitchParameters":[
            {"ParameterInfo":{"Name":"Use Base Color Texture"},"bOverride":True,"Value":False}]}}}
        recipe=lower_material("/Game/Child",Props({"/Game/Base":root,"/Game/Child":child}),{"/Game/Source":{}})
        self.assertIsNone(recipe["texture"])

    def test_linear_tint_encoded_to_srgb(self):
        recipe={"base_tint_linear":[0.25,1,1,1],"opacity":1,"runtime_blend":"opaque"}
        result=bake_material(Image.new("RGBA",(1,1),(255,255,255,100)),recipe)
        self.assertEqual(result.getpixel((0,0)),(137,255,255,255))
        values=np.linspace(0,1,51)
        np.testing.assert_allclose(linear_to_srgb(srgb_to_linear(values)),values,atol=1e-6)

    def test_hdr_emissive_preserves_hue_and_source_blend(self):
        root={"Type":"Material","Properties":{"ShadingModel":"EMaterialShadingModel::MSM_Unlit"},
              "CachedExpressionData":{"RuntimeEntries[1]":{"ParameterInfoSet":[{"Name":"Param"}]},
                                      "VectorValues":[{"R":8,"G":2,"B":4,"A":0.5}]}}
        recipe=lower_material("/Game/bottlelight",Props({"/Game/bottlelight":root}))
        self.assertEqual(recipe["base_tint_linear"],[1,0.25,0.5,1])
        self.assertEqual((recipe["source_blend"],recipe["runtime_blend"]),("opaque","opaque"))
        self.assertTrue(recipe["unlowered_features"])

    def test_soft_path_and_missing_material_are_explicit(self):
        self.assertEqual(resource_path({"AssetPathName":"/Game/Foo.Foo"}),"/Game/Foo")
        recipe=lower_material("/Game/Missing",Props({}))
        self.assertEqual(recipe["status"],"unresolved")
        self.assertIn("missing_material_source",recipe["unlowered_features"])


if __name__ == "__main__":unittest.main()
