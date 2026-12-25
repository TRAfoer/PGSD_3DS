"""Validate the local world-space score widget and its tex3ds atlas."""
import json
from pathlib import Path
import struct
import unittest

import numpy as np
from PIL import Image, ImageFont

ASSETS = Path(__file__).resolve().parents[1] / ".local/original-full"
BOARD = ASSETS / "ui/board"


@unittest.skipUnless((BOARD / "board.bin").exists(), "Original BoardWidget assets are local only")
class BoardWidgetTest(unittest.TestCase):
    def setUp(self):
        raw = (BOARD / "board.bin").read_bytes()
        self.assertEqual((raw[:8], len(raw)), (b"PGBOARD1", 8 + 44*4))
        self.data = np.frombuffer(raw, "<f4", offset=8)
        self.assertTrue(np.isfinite(self.data).all())
        self.layout = json.loads((BOARD / "layout.json").read_bytes())

    def test_source_columns_and_font_metrics(self):
        np.testing.assert_equal(self.data[16:20], [512, 512, 146, 366])
        names = self.layout["columns"]
        self.assertEqual([names[k]["label"] for k in ("Score_Fam", "Score_Player")], ["FEMME", "YOU"])
        assets = json.loads((ASSETS / "catalog.json").read_bytes())["assets"]
        for row, name in enumerate(("TextBlock_Score", "TextBlock_MAX")):
            y, height, *widths = self.data[20+12*row:32+12*row]
            self.assertEqual(y, names["Score_Fam"][name])
            self.assertEqual(y, names["Score_Player"][name])
            style = self.layout["fonts"][name]
            self.assertTrue(style["source"].endswith("/Amarante-Regular"))
            path = next(p for p in assets[style["source"]]["files"] if p.endswith(".ttf"))
            face = ImageFont.truetype(str(ASSETS / path), style["pixels"])
            self.assertEqual(height, face.font.height)
            np.testing.assert_allclose(widths, [face.getlength(str(i)) for i in range(10)])

    def test_world_anchor_and_default_projection(self):
        scene = json.loads((ASSETS / "scene/runtime-report.json").read_bytes())
        parent = next(a for a in scene["instances"] if a["world"].endswith("_GamePlay") and
                      a["export"] == self.layout["parent"])
        model = self.data[:16].reshape(4, 4)
        local = np.linalg.solve(parent["matrix"], model)
        np.testing.assert_allclose(local @ [256, 256, 0, 1], [0, .05, .04, 1], atol=1e-6)
        np.testing.assert_allclose(local[:3, :2], [[.00075, 0], [0, -.00075], [0, 0]], atol=1e-8)
        camera = scene["main_camera"]
        eye = np.asarray(camera["eye"])[[0, 2, 1]] / 100
        focal = 200 / np.tan(np.deg2rad(camera["fov_horizontal"] / 2))
        rows = self.data[20:].reshape(2, 12)
        points = np.array([[cx, y+h/2, 0, 1] for cx in self.data[18:20] for y, h in rows[:, :2]])
        p = (points @ model.T)[:, :3] - eye
        x = 200 - focal*p[:, 0]/p[:, 2]
        y = 120.5 + focal*p[:, 1]/p[:, 2]
        self.assertTrue((p[:, 2] < 0).all())
        self.assertTrue(((x > 275) & (x < 317) & (y > 95) & (y < 134)).all())
        self.assertTrue(x[0] < x[2] and y[0] < y[1] and y[2] < y[3])

    @unittest.skipUnless((BOARD / "board.t3x").exists(), "tex3ds atlas has not been built")
    def test_atlas_order_and_dimensions(self):
        atlas = (BOARD / "board.t3x").read_bytes()
        images = (BOARD / "board.t3s").read_text().splitlines()[1:]
        self.assertEqual(struct.unpack_from("<H", atlas)[0], 21)
        self.assertEqual(images, ["static.png"] + [f"TextBlock_{key}_{d}.png"
                         for key in ("Score", "MAX") for d in range(10)])
        for i, path in enumerate(images):
            with Image.open(BOARD / path) as image:
                self.assertEqual(struct.unpack_from("<HH", atlas, 5+12*i), image.size)
                self.assertIsNotNone(image.getbbox())


if __name__ == "__main__":
    unittest.main()
