"""Validate the release 3DSX and create an SD-root archive."""
import hashlib
import json
import os
from pathlib import Path
import struct
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
CUSTOM = os.environ.get("PGSD_CUSTOM") == "1"
BUILD = ROOT / ("build/custom" if CUSTOM else "build")
APP = BUILD / "PGSD_3DS.3dsx"
ZIP = BUILD / "PGSD_3DS_SD.zip"
ENTRY = "3ds/PGSD_3DS/" + APP.name


def verify_app(data):
    if len(data) < 44 or data[:4] != b"3DSX":
        raise ValueError("Invalid 3DSX")
    icon, size, romfs = struct.unpack_from("<3I", data, 32)
    if not 44 <= icon < icon + size <= romfs < len(data):
        raise ValueError("Bad SMDH or RomFS offsets")
    smdh = data[icon:icon+size]
    if smdh[:4] != b"SMDH" or smdh != (BUILD / "arm/app.smdh").read_bytes():
        raise ValueError("Incorrect app metadata")
    ui = BUILD / "ui.t3x" if CUSTOM else ROOT / "romfs/ui.t3x"
    audio = BUILD / "audio/lounge.bin" if CUSTOM else ROOT / "romfs/audio/lounge.bin"
    for name in (ui, audio):
        content = name.read_bytes()
        if not content or data.find(content, romfs) < 0:
            raise ValueError(f"Missing or outdated embedded {name}")


def main():
    data = APP.read_bytes()
    verify_app(data)
    staging = ZIP.with_suffix(".zip.tmp")
    with ZipFile(staging, "w") as archive:
        archive.writestr(ZipInfo(ENTRY), data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(staging) as archive:
        if archive.namelist() != [ENTRY] or archive.read(ENTRY) != data:
            raise ValueError("SD archive did not round-trip")
    staging.replace(ZIP)
    manifest = {p.name: {"size": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                for p in (APP, ZIP)}
    (BUILD / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {ZIP.name} ({ZIP.stat().st_size} bytes) -> {ENTRY}")


if __name__ == "__main__":
    main()
