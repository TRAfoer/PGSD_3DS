"""Check full catalog ABI and optionally every converted PCM/source duration."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from original_audio_full import catalog_bytes, ENTRY, HEADER, STREAM_RATE


class FullAudioCatalog(unittest.TestCase):
    def records(self):
        return [dict(id=0, package="/Game/Bacchus/Audio/BGM/bgm020-1", resource="/Game/Bacchus/Audio/BGM/bgm020-1",
                     rate=STREAM_RATE, channels=2, frames=STREAM_RATE*96, loop=True, category="BGM"),
                dict(id=1, package="/Game/Bacchus/Audio/Voice/line", resource="/Game/Bacchus/Audio/Voice/line",
                     rate=STREAM_RATE, channels=1, frames=STREAM_RATE*4, loop=False, category="Voice")]

    def test_full_duration_stereo_and_loop_abi(self):
        data = catalog_bytes(self.records())
        self.assertEqual(HEADER.unpack_from(data), (b"PGSDAUD2", 2, 2, 0, 192))
        music = ENTRY.unpack_from(data, HEADER.size)
        voice = ENTRY.unpack_from(data, HEADER.size+ENTRY.size)
        self.assertEqual(music[:8], (0, 24000, 2, 2304000, 0, 2304000, 1, 0))
        self.assertEqual(voice[:8], (1, 24000, 1, 96000, 0, 96000, 0, 1))
        self.assertEqual(voice[8].rstrip(b"\0"), b"/Game/Bacchus/Audio/Voice/line")

    def test_invalid_identity_and_channels_rejected(self):
        for change in ({"id": 4}, {"channels": 3}, {"rate": 48000}, {"frames": 0}, {"resource": "x"*160}):
            records = self.records()
            records[0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                catalog_bytes(records)

    def test_empty_catalog_rejected(self):
        with self.assertRaises(ValueError):
            catalog_bytes([])


def verify(folder):
    folder = Path(folder)
    report = json.loads((folder / "index.json").read_bytes())
    records = report["records"]
    assert len(records) == report["total_objects"] == 894
    waves=[r for r in records if r.get('source_type','SoundWave')=='SoundWave']
    movies=[r for r in records if r.get('source_type')=='MovieAAC']
    assert len(waves)==891 and len(movies)==3
    assert len({r["package"] for r in waves}) == 890
    assert dict(Counter(r["category"] for r in records)) == {"BGM": 31, "ME": 6, "SE": 145, "Voice": 709, "Movie": 3}
    assert dict(Counter(r["category"] for r in records if r["loop"])) == {"BGM": 31, "SE": 6}
    assert (folder / "catalog.bin").read_bytes() == catalog_bytes(records)
    total = 0
    for record in records:
        target = folder / record["file"]
        assert target.stat().st_size == record["frames"] * record["channels"] * 2 == record["bytes"]
        assert record["channels"] == record["source_channels"]
        assert abs(record["seconds"] - record["source_seconds"]) <= (0.03 if record.get('source_type')=='MovieAAC' else 2 / STREAM_RATE)
        assert hashlib.sha256(target.read_bytes()).hexdigest() == record["pcm_sha256"]
        total += record["bytes"]
    assert total == report["pcm_bytes"]
    print(f"PASS: all {len(records)} full audio objects, durations, channels, loops and PCM hashes ({total:,} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", type=Path)
    args, remaining = parser.parse_known_args()
    suite = unittest.main(argv=[sys.argv[0]] + remaining, exit=False)
    if not suite.result.wasSuccessful():
        raise SystemExit(1)
    if args.verify:
        verify(args.verify)
