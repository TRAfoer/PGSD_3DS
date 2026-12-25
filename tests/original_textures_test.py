"""Check cooked mip decoding and launcher resizing without original content."""
from pathlib import Path
import struct
import sys
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from original_textures import decode_texture, launcher_icon


def texture_chunk(fmt, width, height, pixels, inline=True):
    """Make the smallest valid name/bulk-table/body layout for this adapter."""
    format_name = fmt.encode() + b"\0"
    prefix = struct.pack("<4I", width, height, 1, len(format_name))
    prefix += format_name + struct.pack("<3I", 0, 1, 0)
    body = prefix + (pixels if inline else b"") + struct.pack("<3I", width, height, 1)
    chunk = bytearray(112)
    struct.pack_into("<I", chunk, 24, 112)
    # No name strings; zero skip; one 32-byte bulk record.
    struct.pack_into("<Q", chunk, 72, 32)
    struct.pack_into("<Q8xQI4x", chunk, 80, len(prefix) if inline else 0,
                     len(pixels), 0x40 if inline else 0)
    chunk += body
    return bytes(chunk), b"" if inline else pixels, {
        "header": 112, "name": "SyntheticTexture", "names": [fmt]}


class TextureTests(unittest.TestCase):
    def test_bc1_channel_order(self):
        # RGB565 red first endpoint; all selectors choose it.
        args = texture_chunk("PF_DXT1", 4, 4, struct.pack("<HHI", 0xf800, 0x07e0, 0))
        image, info = decode_texture(*args)
        self.assertEqual(image.tobytes(), bytes((255, 0, 0, 255)) * 16)
        self.assertEqual(info["top_mip"], "inline")

    def test_external_bgra_preserves_alpha_and_shape(self):
        pixels = bytes((10, 20, 30, 40, 200, 150, 100, 50))
        image, info = decode_texture(*texture_chunk("PF_B8G8R8A8", 2, 1, pixels, False))
        self.assertEqual(image.tobytes(), bytes((30, 20, 10, 40, 100, 150, 200, 50)))
        self.assertEqual(info["top_mip"], "bulk")

    def test_bad_mip_byte_count_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Raw length mismatch"):
            decode_texture(*texture_chunk("PF_B8G8R8A8", 2, 1, b"short"))

    def test_visible_art_is_centered_without_stretching(self):
        image = Image.new("RGBA", (100, 100))
        image.paste((255, 100, 10, 128), (10, 20, 90, 60))
        icon, bounds = launcher_icon(image)
        self.assertEqual(bounds, [10, 20, 90, 60])
        self.assertEqual(icon.size, (48, 48))
        self.assertEqual(icon.getchannel("A").getbbox(), (0, 12, 48, 36))
        self.assertEqual(icon.getpixel((24, 24))[3], 128)
        self.assertEqual(icon.getpixel((24, 0))[3], 0)

    def test_empty_art_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Empty launcher art"):
            launcher_icon(Image.new("RGBA", (48, 48)))


if __name__ == "__main__":
    unittest.main()
