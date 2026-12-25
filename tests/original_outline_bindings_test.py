"""Check the reward-to-scene bindings against the locally exported game."""
import json
import struct
import zlib
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from original_outline_bindings import outline_bindings
from original_outlines import EXPLICIT, HEADER, PLANE, RECORD, pack
from original_media import morton_order


ASSETS = ROOT / ".local/original-full"
SCENE = ASSETS / "scene"


@unittest.skipUnless((SCENE / "runtime-report.json").is_file(), "Original scene is local only")
class OutlineBindingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = outline_bindings(SCENE)
        cls.points = {p["name"]: p for p in cls.data["points"]}
        cls.instances = json.loads((SCENE / "runtime-report.json").read_bytes())["instances"]

    def test_outline_actors_resolve_every_section_in_the_same_world(self):
        expected = {"DoorToToilet": 244, "Stool": 229, "CounterShelf": 223,
                    "ToiletMirror": 241, "DoorToBar": 227, "Gramophone": 240,
                    "BarPainting": 230, "ToiletPainting": 232, "FamRoomPainting": 234,
                    "GramophoneBox": 242, "BookPile": 243, "WallMirror": 237,
                    "PaintingRight": 228, "PaintingLeft": 236, "Armor": 239}
        self.assertEqual(self.points.keys(), expected.keys())
        for name, export in expected.items():
            point = self.points[name]
            self.assertEqual(point["mesh_exports"], [export])
            indices = [i for i, item in enumerate(self.instances)
                       if item["world"] == point["world"] and item["export"] == export]
            self.assertEqual(point["instances"], indices)
            self.assertTrue(indices)
        self.assertGreater(len(self.points["Armor"]["instances"]), 1)
        self.assertGreater(len(self.points["WallMirror"]["instances"]), 1)
        json.dumps(self.data, allow_nan=False)

    def test_no_assumption_about_batch_order_or_world_local_export_numbers(self):
        scene = json.loads((SCENE / "scene-catalog.json").read_bytes())
        moved = [{"world": "other", "export": 237}] + list(reversed(self.instances))
        data = outline_bindings(ASSETS, scene, moved)
        for point in data["points"]:
            original = self.points[point["name"]]["instances"]
            self.assertEqual(point["instances"], sorted(len(self.instances) - i for i in original))
        missing = [x for x in moved if x["world"] == "other" or x["export"] != 237]
        with self.assertRaisesRegex(ValueError, "WallMirror"):
            outline_bindings(ASSETS, scene, missing)

    def test_trace_and_box_geometry_are_in_scene_space(self):
        trace = self.data["trace"]
        self.assertEqual((trace["length"], trace["radius"]), (1., .05))
        self.assertEqual(trace["source_offset"], [0., .8, 0.])
        np.testing.assert_allclose(trace["eye_offset"], [0., -.1, 0.])
        np.testing.assert_allclose(trace["occlusion_eye_offset"], trace["eye_offset"])
        for point in self.points.values():
            axes = np.asarray(point["axes"])
            np.testing.assert_allclose(axes @ axes.T, np.eye(3), atol=1e-6)
            self.assertAlmostEqual(point["radius"], np.linalg.norm(point["extent"]))
        right, left = self.points["PaintingRight"], self.points["PaintingLeft"]
        np.testing.assert_allclose(right["center"], [-2.6, 2.16, 1.68])
        np.testing.assert_allclose(left["center"], [3.47, 1.636, 1.38])
        np.testing.assert_allclose(np.abs(np.array(right["axes"])).T @ right["extent"], [.48, .56, .64])
        np.testing.assert_allclose(self.points["GramophoneBox"]["extent"], [.56, .56, .48])
        book = self.points["BookPile"]
        self.assertTrue(book["front_only"])
        np.testing.assert_allclose(book["front"], [-np.sqrt(.75), 0., .5])

    def test_material_defaults_overrides_and_enabled_points(self):
        normal = self.points["PaintingRight"]
        self.assertEqual(normal["hint"]["color"], [.45, .75, 2., 1.])
        self.assertEqual(normal["focus"]["color"], [2., .2, 1.8, 1.])
        self.assertEqual(normal["focus"]["scalars"]["ExitDuration"], .3)
        for name, gray, variant in (("BookPile", True, 1), ("DoorToBar", True, 1),
                                    ("WallMirror", False, 2), ("Armor", False, 0)):
            point = self.points[name]
            self.assertEqual((point["gray"], point["variant"]), (gray, variant))
            self.assertEqual(point["hint_without_aura"], gray)
            self.assertEqual(point["hint"]["period"], 2.8)
            self.assertEqual(point["focus"]["period"], .9)
            self.assertEqual(point["hint"]["srgb"], "E5E5E5" if gray else "B3E1FF")
            self.assertEqual(point["focus"]["intensity"], 50. if variant == 2 else 4.5)
        self.assertFalse(self.points["DoorToToilet"]["enabled"])
        self.assertEqual(self.points["BookPile"]["appear_on"], "Win")
        self.assertEqual({p["id"] for p in self.points.values() if p["aura"]}, {3, 4, 6, 7, 8, 9, 10, 12})

    def test_level_defaults_remain_unassigned(self):
        rules = self.data["rules"]
        self.assertEqual([len(level["rounds"]) for level in rules["levels"]], [3, 3, 3, 3, 99])
        self.assertFalse(any(level["overrides"] for level in rules["levels"]))
        self.assertEqual(len(rules["fixed"]), 5)
        for rule in rules["fixed"]:
            self.assertTrue(rule["guaranteed"])
            if rule["appear_on"] == "Lose":
                self.assertEqual(rule["spots"], ["ToiletMirror"])
            else:
                self.assertEqual(rule["spots"], ["WallMirror"])
                self.assertEqual(rule["condition"]["RequiredLevelWinCount"], 3)

    def test_runtime_geometry_and_alpha(self):
        data = pack(SCENE)
        magic, count, placements, checksum, *_ = HEADER.unpack_from(data)
        self.assertEqual((magic, count), (b"PGOUT002", 8))
        scene = (SCENE / "scene.bin").read_bytes()
        meshes, instances = struct.unpack_from("<II", scene, 8)
        start = 104 + 52 * meshes
        self.assertEqual(placements, zlib.crc32(scene[start:start+76*instances]))
        at = HEADER.size
        self.assertEqual(checksum, zlib.crc32(data[at:]))
        for _ in range(count):
            raw, _, flags, _, _, slots, nv, ni, nn, *_ = RECORD.unpack_from(data, at)
            name = raw.rstrip(b"\0").decode()
            self.assertEqual(bool(flags & EXPLICIT), name == "CounterShelf")
            at += RECORD.size
            self.assertEqual(list(struct.unpack_from(f"<{slots}I", data, at)), self.points[name]["instances"])
            at += slots*4
            counts = struct.unpack_from(f"<{slots}I", data, at)
            self.assertEqual(sum(counts), nn)
            at += slots*4
            normals = np.frombuffer(data, "i1", 4*nn, at).reshape(nn, 4)
            np.testing.assert_allclose(np.linalg.norm(normals[:, :3], axis=1), 127., atol=1.)
            at += nn*4
            vertices = np.frombuffer(data, "<f4", 6*nv, at).reshape(nv, 6)
            at += 24*nv
            indices = np.frombuffer(data, "<u2", ni, at)
            self.assertLess(indices.max(), nv)
            at += ni*2
            if flags & PLANE:
                self.assertEqual((nv, ni), (4, 6))
                mask = np.frombuffer(data, "u1", 128**2, at)
                self.assertGreater(mask.max(), 128)
                pixels = mask[morton_order(128, 128)].reshape(128, 128)
                self.assertFalse(pixels[[0, -1], :].any() or pixels[:, [0, -1]].any())
                if name.startswith("Painting"):
                    self.assertFalse(pixels[32:96, 32:96].any())
                at += mask.size
            else:
                np.testing.assert_allclose(np.linalg.norm(vertices[:, 3:], axis=1), 1., atol=2e-6)
        self.assertEqual(at, len(data))


if __name__ == "__main__":
    unittest.main()
