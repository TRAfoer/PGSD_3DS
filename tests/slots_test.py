"""Exercise sprite loading with synthetic, single-colour fixtures only."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from slots import load_tiles


class Tiles(unittest.TestCase):
    def setUp(self):
        temp = ROOT / "build/tmp"
        sandbox = TemporaryDirectory(prefix="slots-", dir=temp if temp.is_dir() else ROOT)
        self.addCleanup(sandbox.cleanup)
        self.folder = Path(sandbox.name) / "inputs"
        self.folder.mkdir()

    def test_defaults(self):
        expected = {
            "OPPONENT": "f49486", "FACE": "e8eef8", "HIDDEN": "344460", "ACTIVE": "ffd474",
            "OWN": "72e3cc", "OTHER": "ff9a89", "UNUSED": "4a5975", "ICON": "304267",
            "PORTRAIT_IDLE": "f49486", "PORTRAIT_ACTION": "f49486", "PORTRAIT_END": "f49486",
        }
        for folder in (None, self.folder):
            tiles = load_tiles(folder)
            self.assertEqual(list(tiles), list(expected))
            for name, tile in tiles.items():
                size = 48 if name == "ICON" else 16
                self.assertEqual(tile.mode, "RGBA")
                self.assertEqual(tile.size, (size, size))
                pixel = tuple(bytes.fromhex(expected[name] + "ff"))
                self.assertEqual(tile.getcolors(), [(size * size, pixel)])

    def test_portrait_fallback_and_override(self):
        warm = (255, 170, 91, 111)
        Image.new("RGBA", (88, 78), warm).save(self.folder / "OPPONENT.png")
        for state in ("IDLE", "ACTION", "END"):
            portrait = load_tiles(self.folder)["PORTRAIT_" + state]
            self.assertEqual(portrait.size, (88, 78))
            self.assertEqual(portrait.getpixel((0, 0)), warm)
        Image.new("RGB", (44, 39), "navy").save(self.folder / "PORTRAIT_ACTION.png")
        Image.new("RGB", (96, 96), "yellow").save(self.folder / "FACE.png")
        Image.new("RGB", (48, 48), "green").save(self.folder / "ICON.png")
        tiles = load_tiles(self.folder)
        self.assertEqual(tiles["PORTRAIT_ACTION"].size, (44, 39))
        self.assertEqual(tiles["PORTRAIT_ACTION"].getpixel((0, 0)), (0, 0, 128, 255))
        self.assertEqual(tiles["FACE"].getpixel((95, 95)), (255, 255, 0, 255))
        self.assertEqual(tiles["ICON"].getpixel((47, 47)), (0, 128, 0, 255))
        self.assertIsNot(tiles["OPPONENT"], tiles["PORTRAIT_IDLE"])
        self.assertIsNot(tiles["PORTRAIT_END"], tiles["PORTRAIT_IDLE"])
        self.assertEqual(tiles["PORTRAIT_END"].getpixel((0, 0)), warm)

    def test_dimensions(self):
        for name, size in (("OPPONENT", (89, 78)), ("PORTRAIT_IDLE", (88, 79)),
                           ("PORTRAIT_ACTION", (89, 78)), ("PORTRAIT_END", (88, 79)),
                           ("HIDDEN", (96, 97)), ("FACE", (97, 96)),
                           ("ICON", (47, 48)), ("ICON", (48, 49))):
            with self.subTest(name=name, size=size):
                path = self.folder / f"{name}.png"
                Image.new("RGB", size, "white").save(path)
                with self.assertRaisesRegex(ValueError, name):
                    load_tiles(self.folder)
                path.unlink()

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            load_tiles(self.folder / "missing")
        path = self.folder / "OTHER.png"
        tile = Image.new("RGB", (16, 16), "blue")
        tile.save(path, format="BMP")
        with self.assertRaisesRegex(ValueError, "OTHER"):
            load_tiles(self.folder)
        tile.save(path, save_all=True, append_images=[Image.new("RGB", (16, 16), "red")])
        with self.assertRaisesRegex(ValueError, "single frame"):
            load_tiles(self.folder)
        tile.save(path)
        path.write_bytes(path.read_bytes()[:36])
        with self.assertRaisesRegex(ValueError, "OTHER"):
            load_tiles(self.folder)
        tile.save(path)
        with path.open("ab") as file:
            file.truncate(1024 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, "1 MiB"):
            load_tiles(self.folder)

    def test_no_directory_traversal(self):
        (self.folder / "IGNORE.png").mkdir()
        nested = self.folder / "nested"
        nested.mkdir()
        Image.new("RGB", (80, 75), "red").save(nested / "OPPONENT.png")
        self.assertEqual(load_tiles(self.folder)["OPPONENT"].size, (16, 16))
        (self.folder / "OPPONENT.png").mkdir()
        with self.assertRaisesRegex(ValueError, "regular file"):
            load_tiles(self.folder)

    def test_symlink(self):
        outside = self.folder.parent / "outside.png"
        Image.new("RGB", (16, 16), "red").save(outside)
        try:
            (self.folder / "ACTIVE.png").symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Symlink creation unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "links"):
            load_tiles(self.folder)


if __name__ == "__main__":
    unittest.main()
