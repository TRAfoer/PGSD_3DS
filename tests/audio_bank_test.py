"""Reject corrupt custom banks before embedding them in a playable build."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from create_audio import validate_bank


class BankValidation(unittest.TestCase):
    def bank(self, signature=b"LOUNGE01", rate=22050, count=10, lengths=None):
        lengths = lengths or [16] * 10
        return struct.pack("<8sII10I", signature, rate, count, *lengths) + bytes(2*sum(lengths))

    def test_runtime_format(self):
        validate_bank(self.bank())

    def test_wrong_format(self):
        for change in ({"signature": b"BADBANK0"}, {"rate": 48000}, {"count": 9}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_bank(self.bank(**change))

    def test_truncated_trailing_and_budget(self):
        for bank in (b"", self.bank()[:55], self.bank()[:-2], self.bank()+b"\0\0", bytes(2000001)):
            with self.subTest(size=len(bank)), self.assertRaises(ValueError):
                validate_bank(bank)

    def test_track_alignment_and_zero_length(self):
        for size in (0, 15, 17):
            with self.subTest(size=size), self.assertRaises(ValueError):
                validate_bank(self.bank(lengths=[size] + [16]*9))


if __name__ == "__main__":
    unittest.main()
