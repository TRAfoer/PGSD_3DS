"""Check the actual compact512 CIA's resource profiles, including its descriptor."""
from pathlib import Path
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "build/full/checks/dual-touch/cia/compact512"


def check(cia):
    with cia.open("rb") as f:
        header = f.read(32)
        size = lambda off: int.from_bytes(header[off:off+4], "little")
        assert size(0) == 0x2020
        f.seek(sum((size(i)+63) & ~63 for i in (0, 8, 12, 16)))
        ncch, ex = f.read(512), f.read(2048)
    assert ncch[256:260] == b"NCCH"
    assert int.from_bytes(ncch[0x118:0x120], "little") == 0x000400000D7A5100
    assert hashlib.sha256(ex[:1024]).digest() == ncch[0x160:0x180]
    for base in (0x200, 0x600):
        # New 3DS 804 MHz + L2, 124 MB. Old 3DS continues using 64 MB.
        assert ex[base+12:base+14] == b"\x03\x01", "New 3DS launch mode"
        assert ex[base+14] >> 4 == 0, "Old 3DS launch mode"
        assert ex[base+16] == 0x9e, "CPU time descriptor"
    print("PASS: 64 MB Old 3DS, 124 MB + 804 MHz + L2 New 3DS, matching access descriptor")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        check(Path(sys.argv[1]))
    else:
        cia = BASE / "PGSD_3DS_Compact512.cia"
        with cia.open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == json.loads((BASE/"verified.json").read_bytes())["sha256"]
        check(cia)
