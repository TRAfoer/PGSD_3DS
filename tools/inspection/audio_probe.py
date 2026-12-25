"""Local inspection only. Decode UEBA to a discard pipe and check PCM frame counts.

Run after zen_inventory.py. One temporary container per stream is removed on exit.
Only metadata is retained. No gameplay, video or sound playback.
"""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from zen_inventory import ROOT, IoStore, require
from content_checks import bulk_table, check_audio


OUT = ROOT / ".local/audio-test"
ARCHIVE = Path("C:/devkitPro/3ds/cia-tools/audio/vgmstream-win64.zip")


def streams(chunk, payload, info):
    # check_audio validates each SEEK table, packet marker, size and duration.
    check_audio(chunk, payload, info, Counter())
    body = chunk[info["header"]:]
    headers = iter(re.finditer(b"ABEU", body))
    stream = bytearray()
    for start, length, flags in bulk_table(chunk):
        if flags & 0x40:
            if stream:
                yield stream
            pos = next(headers).start()  # Offsets are relative to each export.
            stream = bytearray(body[pos:pos + length])
        else:
            data = payload[start:start + length]
            count, = struct.unpack_from("<I", data, 11)
            stream.extend(data[15 + 2 * count:])
    if stream:
        yield stream


def probe(exe, stream):
    rate, frames = struct.unpack_from("<II", stream, 8)
    channels = stream[5]
    path = exe.parent / "probe.ueba"
    try:
        path.write_bytes(stream)
        with subprocess.Popen([exe, "-i", "-p", path.name], cwd=path.parent,
                              stdout=subprocess.PIPE) as decoder:
            wav = decoder.stdout.read(44)
            require(wav[:4] == b"RIFF" and wav[8:12] == b"WAVE" and
                    wav[36:40] == b"data", "Expected a PCM WAV stream")
            require(struct.unpack_from("<HHI", wav, 20) == (1, channels, rate)
                    and struct.unpack_from("<H", wav, 34)[0] == 16, "PCM format mismatch")
            size = 0
            nonzero = False
            while data := decoder.stdout.read(65536):
                size += len(data)
                nonzero = nonzero or data.count(0) < len(data)
            require(decoder.wait() == 0 and size == frames * channels * 2,
                    "Decoded PCM length mismatch")
    finally:
        path.unlink(missing_ok=True)
    return dict(rate=rate, channels=channels, frames=frames, nonzero=nonzero)


def main(game, archive):
    info = json.loads((ROOT / ".local/zen/packages.json").read_bytes())
    store = IoStore(game / game.name / "Content/Paks" / (game.name + "-Windows.utoc"))
    bulk = {path.rsplit(".", 1)[0]: i for i, path in store.paths.items() if store.chunks[i][2][-1] == 2}
    rows = []
    OUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUT) as work, store.ucas.open("rb") as f:
        with ZipFile(archive) as z:
            for name in z.namelist():
                if Path(name).name == name and name.endswith((".exe", ".dll")):
                    z.extract(name, work)
        exe = Path(work) / "vgmstream-cli.exe"
        # This release prints help with exit code 1, even when installed correctly.
        version = subprocess.run([exe, "-h"], cwd=work, stdout=subprocess.PIPE,
                                 text=True).stdout.splitlines()[0]
        for pkg, v in sorted(info.items()):
            if not pkg.startswith("/Game/Bacchus/") or v["class"] != "SoundWave":
                continue
            require(store.chunks[v["index"]][3].hex() == v["hash"], "Stale survey")
            chunk = store.read(f, v["index"])
            payload = store.read(f, bulk[v["file"].rsplit(".", 1)[0]])
            for i, stream in enumerate(streams(chunk, payload, v)):
                rows.append(dict(package=pkg, ordinal=i, **probe(exe, stream)))
    require(rows, "No audio streams found")
    summary = dict(decoder=version, packages=len({r["package"] for r in rows}),
                   pcm16_frame_count_matches=len(rows), nonzero=sum(r["nonzero"] for r in rows),
                   rates=Counter(r["rate"] for r in rows), channels=Counter(r["channels"] for r in rows),
                   frames=sum(r["frames"] for r in rows),
                   seconds=round(sum(r["frames"] / r["rate"] for r in rows), 6))
    with (OUT / "streams.tsv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report = json.dumps(summary, indent=2)
    (OUT / "summary.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("game", type=Path, help="Steam installation directory")
    cli.add_argument("--vgmstream", type=Path, default=ARCHIVE, help="Trusted vgmstream CLI zip")
    args = cli.parse_args()
    main(args.game.resolve(), args.vgmstream)
