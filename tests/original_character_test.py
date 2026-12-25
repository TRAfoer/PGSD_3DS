"""Check character matting and animation inputs with synthetic fixtures only."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from animations import load_animations
from original import key_green


class GreenMatte(unittest.TestCase):
    def test_screen_is_transparent_and_character_colours_remain_opaque(self):
        # The foreground includes light hair, a dark outfit, and saturated pink.
        rgb = np.array([[(18, 255, 8), (250, 250, 250), (12, 12, 12),
                         (210, 110, 150)]], dtype=np.uint8)
        before = rgb.copy()
        image = key_green(rgb)
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(image.size, (4, 1))
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 0, 0))
        for x in range(1, 4):
            self.assertEqual(image.getpixel((x, 0)), (*rgb[0, x], 255))
        np.testing.assert_array_equal(rgb, before)

    def test_soft_edge_retains_coverage_and_removes_green_spill(self):
        edge = np.array([[(120, 180, 120)]], dtype=np.uint8)
        red, green, blue, alpha = key_green(edge).getpixel((0, 0))
        self.assertGreater(alpha, 0)
        self.assertLess(alpha, 255)
        self.assertLess(green, int(edge[0, 0, 1]))
        self.assertLessEqual(green, max(red, blue) + 20)
        self.assertEqual((red, blue), (120, 120))


class CharacterAnimations(unittest.TestCase):
    STATES = ("IDLE", "CHEERS", "WIN", "LOSE")
    SIZE = (120, 108)

    def setUp(self):
        temp = ROOT / "build/tmp"
        sandbox = TemporaryDirectory(prefix="character-", dir=temp if temp.is_dir() else ROOT)
        self.addCleanup(sandbox.cleanup)
        self.folder = Path(sandbox.name)

    def fixtures(self):
        clips = {}
        for state_index, state in enumerate(reversed(self.STATES)):
            files = []
            for frame_index in (1, 0):
                name = f"ANIM_{state}_{frame_index:03d}.png"
                image = Image.new("RGBA", self.SIZE, (state_index * 40, frame_index * 60, 90, 123))
                image.putpixel((0, 0), (0, 0, 0, 0))
                image.putpixel((119, 107), (225, 120, 180, 255))
                image.save(self.folder / name)
                files.append(name)
            clips[state] = {"frame_ms": (40, 83, 120, 1000)[state_index],
                            "loop": state == "IDLE", "frames": files}
        return {"version": 1, "clips": clips}

    def write_manifest(self, data):
        (self.folder / "animations.json").write_text(json.dumps(data), encoding="utf8")

    def test_default_and_missing_manifest_keep_static_path(self):
        self.assertEqual(load_animations(), [])
        self.assertEqual(load_animations(self.folder), [])
        Image.new("RGBA", self.SIZE, "pink").save(self.folder / "ANIM_IDLE_000.png")
        self.assertEqual(load_animations(self.folder), [])

    def test_four_states_preserve_frame_order_timing_and_alpha(self):
        data = self.fixtures()
        self.write_manifest(data)
        clips = load_animations(self.folder)
        self.assertEqual([clip[0] for clip in clips], list(self.STATES))
        for state, frame_ms, loop, images in clips:
            spec = data["clips"][state]
            self.assertEqual(frame_ms, spec["frame_ms"])
            self.assertIs(loop, spec["loop"])
            self.assertEqual(len(images), 2)
            for filename, image in zip(spec["frames"], images):
                with Image.open(self.folder / filename) as expected:
                    self.assertEqual(image.mode, "RGBA")
                    self.assertEqual(image.size, self.SIZE)
                    self.assertEqual(image.tobytes(), expected.tobytes())
                self.assertEqual(image.getchannel("A").getextrema(), (0, 255))
                self.assertEqual(image.getpixel((60, 54))[3], 123)

    def test_missing_frame_is_reported(self):
        data = self.fixtures()
        missing = data["clips"]["CHEERS"]["frames"][0]
        (self.folder / missing).unlink()
        self.write_manifest(data)
        with self.assertRaisesRegex(ValueError, missing):
            load_animations(self.folder)

    def test_frame_names_cannot_escape_input_directory(self):
        data = self.fixtures()
        for name in ("../ANIM_IDLE_000.png", "nested/ANIM_IDLE_000.png",
                     "C:\\ANIM_IDLE_000.png", "/ANIM_IDLE_000.png", ""):
            with self.subTest(name=name):
                data["clips"]["IDLE"]["frames"] = [name]
                self.write_manifest(data)
                with self.assertRaisesRegex(ValueError, "filename"):
                    load_animations(self.folder)

    def test_frame_dimensions_are_exact(self):
        data = self.fixtures()
        name = data["clips"]["IDLE"]["frames"][0]
        self.write_manifest(data)
        for size in ((119, 108), (120, 107), (121, 108), (120, 109)):
            with self.subTest(size=size):
                Image.new("RGBA", size, "pink").save(self.folder / name)
                with self.assertRaisesRegex(ValueError, "exactly"):
                    load_animations(self.folder)

    def test_invalid_timing_and_loop_types_are_rejected(self):
        data = self.fixtures()
        for ms in (True, 39, 1001, 83.5, "83", None):
            with self.subTest(frame_ms=ms):
                data["clips"]["IDLE"]["frame_ms"] = ms
                self.write_manifest(data)
                with self.assertRaisesRegex(ValueError, "timing"):
                    load_animations(self.folder)
        data["clips"]["IDLE"]["frame_ms"] = 83
        for loop in (1, "true", None):
            with self.subTest(loop=loop):
                data["clips"]["IDLE"]["loop"] = loop
                self.write_manifest(data)
                with self.assertRaisesRegex(ValueError, "timing"):
                    load_animations(self.folder)

    def test_empty_and_oversized_clips_are_rejected(self):
        data = self.fixtures()
        filename = data["clips"]["IDLE"]["frames"][0]
        for count in (0, 33):
            with self.subTest(count=count):
                data["clips"]["IDLE"]["frames"] = [filename] * count
                self.write_manifest(data)
                with self.assertRaisesRegex(ValueError, "1..32"):
                    load_animations(self.folder)

    def test_total_atlas_frame_limit(self):
        data = self.fixtures()
        for state in self.STATES:
            filename = data["clips"][state]["frames"][0]
            data["clips"][state]["frames"] = [filename] * 16
        self.write_manifest(data)
        self.assertEqual(sum(len(clip[3]) for clip in load_animations(self.folder)), 64)
        data["clips"]["LOSE"]["frames"].append(data["clips"]["LOSE"]["frames"][0])
        self.write_manifest(data)
        with self.assertRaisesRegex(ValueError, "64 frames"):
            load_animations(self.folder)

    def test_manifest_requires_all_four_states_and_supported_version(self):
        data = self.fixtures()
        data["version"] = 2
        self.write_manifest(data)
        with self.assertRaisesRegex(ValueError, "version 1"):
            load_animations(self.folder)
        data["version"] = 1
        del data["clips"]["WIN"]
        self.write_manifest(data)
        with self.assertRaisesRegex(ValueError, "IDLE/CHEERS/WIN/LOSE"):
            load_animations(self.folder)


if __name__ == "__main__":
    unittest.main()
