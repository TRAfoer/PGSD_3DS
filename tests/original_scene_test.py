"""Synthetic geometry corruption, section bounds and transform checks."""
from pathlib import Path
import struct
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/asset-converters"))
from original_scene import buffers, find_lods, transform_matrix, unversioned_header


def triangle():
    native = bytearray(b"\x05\x08" + struct.pack("<I10I", 1, 0, 0, 1, 0, 2, 1, 1, 0, 1, 1))
    native += struct.pack("<7dfIII", 0, 0, 0, 1, 1, 1, 2, 0, 0, 1, 0)
    native += b"\x05\x08"
    start = len(native)
    native += struct.pack("<4I9f", 12, 3, 12, 3, 0, 0, 0, 1, 0, 0, 0, 1, 0)
    native += b"\x05\x00" + struct.pack("<6I", 1, 3, 0, 0, 8, 3)
    native += bytes([127, 0, 0, 127, 0, 0, 127, 127]) * 3
    native += struct.pack("<II6e", 4, 3, 0, 0, 1, 0, 0, 1)
    native += b"\x05\x00" + struct.pack("<II", 0, 0)
    native += struct.pack("<III3H", 0, 1, 6, 0, 1, 2)
    return bytes(native), start


class NativeScene(unittest.TestCase):
    def test_checked_chain_and_sections(self):
        data, _ = triangle()
        lod, = find_lods(data)
        np.testing.assert_array_equal(lod["position"], [[0, 0, 0], [1, 0, 0], [0, 1, 0]])
        np.testing.assert_array_equal(lod["uv"][:, 0], [[0, 0], [1, 0], [0, 1]])
        np.testing.assert_array_equal(lod["indices"], [0, 1, 2])
        self.assertEqual(lod["sections"][0]["triangles"], 1)

    def test_rejects_out_of_range_index_and_truncation(self):
        data, start = triangle()
        for corrupt in (data[:-1], data[:-2]+struct.pack("<H", 3)):
            with self.assertRaises(ValueError):
                buffers(corrupt, start)
            self.assertEqual(find_lods(corrupt), [])

    def test_rejects_wrong_uv_and_section_counts(self):
        data, start = triangle()
        wrong = bytearray(data)
        wrong[2:6] = struct.pack("<I", 2)
        self.assertEqual(find_lods(bytes(wrong)), [])
        wrong = bytearray(data)
        uv = data.find(struct.pack("<II6e", 4, 3, 0, 0, 1, 0, 0, 1))
        wrong[uv+4:uv+8] = struct.pack("<I", 2)
        with self.assertRaises(ValueError):
            buffers(bytes(wrong), start)

    def test_unreal_yaw_scale_translation(self):
        matrix = transform_matrix([10, 20, 30], [0, 90, 0], [2, 3, 4])
        np.testing.assert_allclose(matrix @ [1, 0, 0, 1], [10, 22, 30, 1], atol=1e-12)
        np.testing.assert_allclose(matrix @ [0, 1, 0, 1], [7, 20, 30, 1], atol=1e-12)

    def test_zero_mask_and_fragment_property_order(self):
        data = struct.pack("<HHB", 4 | (2<<9) | 128, 3 | (1<<9) | 256, 1)
        properties, offset = unversioned_header(data)
        self.assertEqual(properties, [{"index": 4, "zero": True}, {"index": 5, "zero": False},
                                      {"index": 9, "zero": False}])
        self.assertEqual(offset, 5)


if __name__ == "__main__":
    unittest.main()
