"""Check original sprite timing/geometry and the GPU page ABI with synthetic art."""
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from original_sprites import convert, HEADER, SPRITE, CLIP, FRAME, COMPONENT, VERTEX, world_mask, add_spawned_cups, CUPS


class SpritePack(unittest.TestCase):
    def fixture(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        for name in ("textures", "metadata", "scene", "properties"):
            (folder/name).mkdir()
        texture, sprite, flipbook, array = ("/Game/Texture", "/Game/Sprite", "/Game/Flipbook", "/Game/Array")
        image = Image.new("RGBA", (2, 2))
        image.putdata([(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 255, 255, 255)])
        image.save(folder/"textures/image.png")
        native = {"texture": {"package": texture}, "uv_bounds": [0, 0, 1, 1], "pivot_from_geometry": [1, 1],
                  "vertices_xyuv": [[-1,1,0,0],[-1,-1,0,1],[1,-1,1,1],[-1,1,0,0],[1,-1,1,1],[1,1,1,0]]}
        (folder/"metadata/sprite.json").write_text(json.dumps({"decoded": [native]}))
        animation = {"fps": None, "frames": [{"sprite": {"package": sprite}, "run": 2},
                                               {"sprite": {"package": sprite}, "run": 1}]}
        (folder/"metadata/flipbook.json").write_text(json.dumps({"decoded": [animation]}))
        assets = {texture: {"class": "Texture2D", "files": ["textures/image.png"]},
                  sprite: {"class": "PaperSprite", "files": ["metadata/sprite.json"]},
                  flipbook: {"class": "PaperFlipbook", "files": ["metadata/flipbook.json"]},
                  array: {"class": "Texture2DArray", "files": ["textures/image.png"]}}
        (folder/"catalog.json").write_text(json.dumps({"assets": assets}))
        index = {"Fixture/Content/Flipbook.uasset": {"file": "flipbook.json", "status": "exported"}}
        (folder/"properties/index.json").write_text(json.dumps(index))
        (folder/"properties/flipbook.json").write_text(json.dumps([{"Type": "PaperFlipbook", "Name": "Flipbook", "Properties": {}}]))
        world = "/Game/Bacchus/Maps/Sandbox/MainGame/LV_Sandbox_MainGame_Prop"
        component = {"export": 7, "name": "Flame", "matrix": np.eye(4).tolist(), "visible": True,
                     "properties": {"SourceFlipbook": {"ObjectPath": flipbook+".0"}, "AccumulatedTime": .1}}
        (folder/"scene/scene-catalog.json").write_text(json.dumps({"worlds": {world: {"sprite_components": [component]}}}))
        return folder

    def test_native_geometry_runs_and_abi(self):
        folder = self.fixture()
        report = convert(folder, folder/"sprites")
        self.assertEqual(report["counts"]["vertices"], 6)
        self.assertEqual(report["counts"]["gpu_pages"], 1)  # Identical RGBA page is shared by sprite and array.
        clip = report["coverage"]["flipbooks"]["/Game/Flipbook"]
        self.assertEqual(clip["fps"], 15)
        self.assertEqual(clip["duration"], .2)
        data = (folder/"sprites/sprites.bin").read_bytes()
        magic, sprites, clips, frames, components, pages, vertices, cache = HEADER.unpack_from(data)
        self.assertEqual((magic, sprites, clips, frames, components, pages, vertices, cache),
                         (b"PGSPR001", 2, 3, 4, 1, 1, 6, 32))
        offset = HEADER.size+sprites*SPRITE.size+clips*CLIP.size+frames*FRAME.size+components*COMPONENT.size
        geometry = np.frombuffer(data, VERTEX, vertices, offset)
        np.testing.assert_allclose(geometry["position"][0], [-.01, .01, 0])
        self.assertLess(geometry["uv"][0, 1], geometry["uv"][1, 1])
        self.assertEqual(len(data), offset+vertices*VERTEX.itemsize)
        self.assertEqual(report["texture_cache_bytes"], 5*1024*1024)
        self.assertLessEqual(report["resident_data_upper_bound"], 1500000+4*1024*1024)

    def test_high_resolution_crops_preserve_geometry_and_normal_page_collisions(self):
        folder = self.fixture()
        # Identical inputs deliberately collide at 128px. The ordinary sprite
        # and array still share that page while each character gets its own.
        Image.new("RGBA", (1200, 800), (210, 0, 70, 255)).save(folder/"textures/image.png")
        metadata = json.loads((folder/"metadata/sprite.json").read_bytes())
        native = metadata["decoded"][0]
        native["uv_bounds"] = [.125, .25, .875, .75]
        for point in native["vertices_xyuv"]:
            point[2] = .125 + point[2]*.75
            point[3] = .25 + point[3]*.5
        (folder/"metadata/sprite.json").write_text(json.dumps(metadata))
        original = convert(folder, folder/"baseline")
        catalog = json.loads((folder/"catalog.json").read_bytes())
        names = ["/Game/Art/Character/Fam/First", "/Game/Art/Character/Fam/Second",
                 "/Game/Art/Character/Ghost/Frame"]
        for name in names:
            catalog["assets"][name] = catalog["assets"]["/Game/Sprite"]
        (folder/"catalog.json").write_text(json.dumps(catalog))
        directory = folder/"sprites"
        report = convert(folder, directory)
        self.assertEqual(report["pages"][:len(original["pages"])], original["pages"])
        self.assertEqual(report["counts"]["gpu_pages"], len(original["pages"])+3)
        self.assertEqual(report["coverage"]["arrays"]["/Game/Array"]["id"],
                         original["coverage"]["arrays"]["/Game/Array"]["id"])
        data = (directory/"sprites.bin").read_bytes()
        _, count, clips, frames, components, _, vertices, _ = HEADER.unpack_from(data)
        offset = HEADER.size + count*SPRITE.size + clips*CLIP.size + frames*FRAME.size + components*COMPONENT.size
        geometry = np.frombuffer(data, VERTEX, vertices, offset)
        source = np.asarray(native["vertices_xyuv"])
        seen = set()
        for name in names:
            entry = report["coverage"]["sprites"][name]
            start, n, page, _, su, sv, du, dv = SPRITE.unpack_from(data, HEADER.size+entry["sprite"]*SPRITE.size)
            self.assertNotIn(page, seen)
            seen.add(page)
            self.assertEqual(page, entry["page"])
            self.assertEqual(entry["source_crop"], [150, 200, 1050, 600])
            record = report["pages"][page]
            raw = (directory/record["file"]).read_bytes()
            width, height = struct.unpack_from("<II", raw)
            self.assertEqual((width, height), (512, 256) if "/Fam/" in name else (256, 256))
            self.assertEqual(record["size"], [width, height])
            self.assertEqual(len(raw), 8+2*width*height)
            self.assertEqual(record["sha256"], hashlib.sha256(raw[8:]).hexdigest())
            self.assertEqual((du*width, dv*height), (2, 2))
            self.assertEqual(su*width, width-4)
            self.assertLessEqual(sv*height, height-4)
            quad = geometry[start:start+n]
            np.testing.assert_allclose(quad["position"][:, :2], source[:, :2]*.01)
            recovered = (quad["uv"]-[du,dv])/[su,sv]*[.75,.5]+[.125,.25]
            np.testing.assert_allclose(recovered, source[:, 2:], atol=1e-6)

    def test_full_and_small_portraits_do_not_stretch(self):
        folder = self.fixture()
        catalog = json.loads((folder/"catalog.json").read_bytes())
        name = "/Game/Art/Character/Fam/Frame"
        catalog["assets"][name] = catalog["assets"]["/Game/Sprite"]
        (folder/"catalog.json").write_text(json.dumps(catalog))
        for size, expected_page, expected_crop in [((640, 1280), 512, [254, 508]), ((16, 24), 256, [16, 24])]:
            with self.subTest(size=size):
                Image.new("RGBA", size, (36, 158, 78, 255)).save(folder/"textures/image.png")
                report = convert(folder, folder/"sprites")
                entry = report["coverage"]["sprites"][name]
                self.assertEqual(report["pages"][entry["page"]]["size"], [expected_page,expected_page])
                self.assertEqual(entry["packed_size"], expected_crop)

    def test_explicit_original_fps_wins(self):
        folder = self.fixture()
        (folder/"properties/flipbook.json").write_text(json.dumps([{"Type": "PaperFlipbook", "Name": "Flipbook",
                                                                 "Properties": {"FramesPerSecond": 60}}]))
        report = convert(folder, folder/"sprites")
        self.assertEqual(report["coverage"]["flipbooks"]["/Game/Flipbook"]["duration"], .05)

    def test_missing_sprite_is_rejected(self):
        folder = self.fixture()
        metadata = json.loads((folder/"metadata/flipbook.json").read_bytes())
        metadata["decoded"][0]["frames"][0]["sprite"]["package"] = "/Game/Missing"
        (folder/"metadata/flipbook.json").write_text(json.dumps(metadata))
        with self.assertRaisesRegex(ValueError, "Missing original sprite"):
            convert(folder, folder/"sprites")

    def test_streaming_world_variants(self):
        self.assertEqual(world_mask("/Game/LV_Sandbox_MainGame_Prop"), 6)
        self.assertEqual(world_mask("/Game/LV_Sandbox_MainGame_Light_MainGame"), 2)
        self.assertEqual(world_mask("/Game/LV_Sandbox_MainGame_Light_Search"), 4)
        self.assertEqual(world_mask("/Game/LV_Sandbox_MainGame_Light_MainGame_Backup"), 0)

    def test_spawned_glasses_use_handler_and_component_template(self):
        folder = self.fixture()
        colours = dict(zip(("Default Color", "Focus Color", " Minus Color", "Minus Focus Color"),
                           ({"R": 1, "G": 1, "B": 1, "A": 1},)*4))
        animations = {"Flipbook "+name: {"ObjectPath": "/Game/Glass"+name+".0"}
                      for name in ("Start", "Loop", "Selected", "Pick")}
        objects = [{"Name": "Default__Glass", "Properties": {**colours, **animations}},
                   {"Name": "PaperFlipbook_Glass_GEN_VARIABLE", "Properties": {
                       "RelativeLocation": {"Z": -10}, "RelativeScale3D": dict(X=.025,Y=.025,Z=.025)}}]
        class Props:
            def package(self, _): return objects
            def inherited(self, obj): return obj["Properties"]
        matrix = np.eye(4)
        matrix[:3,3] = [0,-140,141]
        actor = {"export": 18, "type": "BP_GrassPlacementHandler_C", "matrix": matrix.tolist(),
                 "properties": {"GlassClass": {"ObjectPath": "/Game/Glass.0"}, "SpawnLocationOffset": {"X": 26}}}
        scene = {"worlds": {"/Game/LV_GamePlay": {"actors": [actor]}}}
        clips = [{"units": 28,"fps":24}, {"units":24,"fps":24}, {"units":24,"fps":24}, {"units":9,"fps":24}]
        lookup = {"/Game/Glass"+name:i for i,name in enumerate(("Start","Loop","Selected","Pick"))}
        components, coverage = [], {"components": {}}
        result = add_spawned_cups(scene, Props(), clips, lookup, components, coverage, folder)
        self.assertEqual(len(components),3)
        np.testing.assert_allclose(np.asarray(components[0]["matrix"]).reshape(4,4)[:3,3],[-.26,1.31,-1.4])
        np.testing.assert_allclose(np.asarray(components[2]["matrix"]).reshape(4,4)[:3,3],[.26,1.31,-1.4])
        self.assertEqual(result["duration_ms"],[1167,1000,375])
        self.assertIn("not replayed",result["placement_assumption"])
        self.assertIn("index-(count-1)*0.5",result["placement_rule"])
        binary=(folder/"cups.bin").read_bytes()
        self.assertEqual(len(binary),252)
        self.assertEqual(CUPS.unpack(binary)[0],b"PGCUP001")


if __name__ == "__main__":
    unittest.main()
