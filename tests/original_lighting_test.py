"""A source build-data GUID must link to a lightmap; nearby engine data is insufficient."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/asset-converters"))
from original_lighting import source_links,renderer_config


class OriginalLighting(unittest.TestCase):
    def test_component_build_guid_has_to_match_registry(self):
        docs={"/Game/Maps/Room":[{"Type":"StaticMeshComponent","Name":"Chair","LODData":[{"MapBuildDataId":"ABCD-1234"}]}],
            "/Game/Maps/Room_BuiltData":[{"Type":"MapBuildDataRegistry","MeshBuildData":{"ABCD1234":{"LightMap":{"Textures":["/Game/Lamp"]}}}}]}
        registries,components=source_links(docs)
        self.assertEqual(registries[0]["mesh_build_records"],1)
        self.assertEqual(components[0]["lods"][0]["status"],"source_lightmap_mapping")
        docs["/Game/Maps/Room"][0]["LODData"][0]["MapBuildDataId"]="FFFF"
        self.assertEqual(source_links(docs)[1][0]["lods"][0]["status"],"no_source_lightmap_mapping")

    def test_engine_volumetric_volume_is_not_game_lightmap(self):
        docs={"/Game/Maps/Room":[{"Type":"StaticMeshComponent","Name":"Chair"}],
            "/Engine/Maps/Entry_BuiltData":[{"Type":"MapBuildDataRegistry","LevelPrecomputedVolumetricLightmapBuildData":{"AAA":{}}}]}
        registries,components=source_links(docs)
        self.assertFalse(registries[0]["project"])
        self.assertEqual(registries[0]["mesh_build_records"],0)
        self.assertEqual(components[0]["status"],"no_native_lod_lighting_records")

    def test_explicit_project_setting_is_scoped_to_renderer_section(self):
        result=renderer_config(b"[Other]\nr.AllowStaticLighting=True\n[/Script/Engine.RendererSettings]\nr.AllowStaticLighting = False\n")
        self.assertEqual(result,{"r.AllowStaticLighting":"False"})


if __name__=="__main__":unittest.main()
