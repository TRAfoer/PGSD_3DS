"""Exercise PCM/bank invariants without needing original game content."""
import importlib.util
from pathlib import Path
import struct
import unittest

import numpy as np

SCRIPT = Path(__file__).resolve().parents[1] / "tools/asset-converters/original_audio.py"
spec = importlib.util.spec_from_file_location("original_audio", SCRIPT)
audio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audio)


class OriginalAudioTest(unittest.TestCase):
    def test_effect_edges_alignment_and_peak(self):
        raw = np.full(1001, 20000, dtype="<i2").tobytes()
        pcm = audio.make_pcm(raw, 0.25)
        self.assertEqual(len(pcm) % 16, 0)
        self.assertEqual((int(pcm[0]), int(pcm[-1])), (0, 0))
        self.assertLessEqual(np.max(np.abs(pcm)), round(32767 * 0.25))
        self.assertGreater(np.count_nonzero(pcm), 950)

    def test_music_wrap_does_not_jump_back_to_source_start(self):
        length = round(audio.RATE * (audio.MUSIC_SECONDS + audio.CROSSFADE_SECONDS))
        ramp = np.linspace(-28000, 28000, length).astype("<i2")
        pcm = audio.make_pcm(ramp.tobytes(), 0.19, music=True)
        self.assertEqual(len(pcm), audio.RATE * audio.MUSIC_SECONDS)
        # A source ramp has a large endpoint discontinuity. Wrapping overlap
        # makes the loop boundary follow consecutive source samples instead.
        self.assertLess(abs(int(pcm[-1]) - int(pcm[0])), 8)
        self.assertGreater(np.max(np.abs(pcm)), 6000)

    def test_rejects_silence_short_music_and_malformed_pcm(self):
        for raw, music in ((bytes(2000), False), (b"\x01", False),
                           (np.ones(2000, dtype="<i2").tobytes(), True)):
            with self.subTest(music=music, size=len(raw)), self.assertRaises(ValueError):
                audio.make_pcm(raw, 0.2, music)

    def test_bank_matches_runtime_abi_and_budget(self):
        parts = [np.arange(16 + 16 * i, dtype="<i2") for i in range(10)]
        bank = audio.bank_bytes(parts)
        signature, rate, count, *lengths = struct.unpack_from("<8sII10I", bank)
        self.assertEqual((signature, rate, count), (b"LOUNGE01", 22050, 10))
        self.assertEqual(len(bank), 56 + 2 * sum(lengths))
        self.assertEqual(np.frombuffer(bank, dtype="<i2", offset=56).tolist(),
                         np.concatenate(parts).tolist())
        with self.assertRaises(ValueError):
            audio.bank_bytes(parts[:-1])
        with self.assertRaises(ValueError):
            audio.bank_bytes([np.ones(100016, dtype="<i2")] * 10)


if __name__ == "__main__":
    unittest.main()
