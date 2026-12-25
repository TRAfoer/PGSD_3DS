"""Convert selected audio from the local Steam build to a 3DS bank.

Uses the build-specific, checksum-verifying IoStore and UEBA readers in
tools/inspection. Original bytes and decoded audio stay in the selected local
output directory; this tool does not download or publish any content. Source
packages are located and parsed directly, without requiring cached reports.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from zen_inventory import IoStore, package as parse_package, require, script_map
from audio_probe import ARCHIVE, streams

RATE = 22050
MAX_BYTES = 2_000_000
MUSIC_SECONDS = 32
CROSSFADE_SECONDS = 0.25
# Order is part of the LOUNGE01 ABI; see SoundCue in source/audio.h.
SOURCES = (
    ("SFX_MOVE", "/Game/Bacchus/Audio/SE/FocusButton", 0.20),
    ("SFX_CONFIRM", "/Game/Bacchus/Audio/SE/ClickButton", 0.26),
    ("SFX_DEAL", "/Game/Bacchus/Audio/SE/BottleChange", 0.25),
    ("SFX_PEEK", "/Game/Bacchus/Audio/SE/TrickCardServe", 0.25),
    ("SFX_REVEAL", "/Game/Bacchus/Audio/SE/CheersReaction", 0.28),
    ("SFX_WIN", "/Game/Bacchus/Audio/SE/GainCoins", 0.28),
    ("SFX_LOSS", "/Game/Bacchus/Audio/SE/LoseCoins", 0.28),
    ("SFX_CANCEL", "/Game/Bacchus/Audio/SE/CancelSelected", 0.24),
    ("SFX_DENY", "/Game/Bacchus/Audio/SE/Error", 0.24),
    ("MUSIC", "/Game/Bacchus/Audio/BGM/bgm020-1", 0.19),
)


def make_pcm(raw: bytes, peak: float, music: bool = False) -> np.ndarray:
    """Level-limit PCM, crossfade the loop or fade/pad each one-shot."""
    require(raw and len(raw) % 2 == 0, "Invalid resampled PCM16")
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float64)
    if music:
        size = RATE * MUSIC_SECONDS
        overlap = round(RATE * CROSSFADE_SECONDS)
        require(len(samples) >= size + overlap, "Music source is too short")
        # The final overlap moves from the end of the excerpt back to its
        # beginning. The next iteration continues at samples[overlap].
        weight = np.linspace(0, 1, overlap)
        seam = samples[size:size + overlap] * (1 - weight) + samples[:overlap] * weight
        samples = np.concatenate((samples[overlap:size], seam))
    else:
        ramp = min(round(RATE * 0.005), len(samples) // 2)
        require(ramp >= 2, "Effect source is too short")
        fade = np.linspace(0, 1, ramp)
        samples[:ramp] *= fade
        samples[-ramp:] *= fade[::-1]
    magnitude = float(np.max(np.abs(samples)))
    require(magnitude > 0, "Silent source audio")
    require(0 < peak < 1, "Peak gain must be between zero and one")
    samples = np.rint(samples * (32767 * peak / magnitude)).astype("<i2")
    return np.pad(samples, (0, (-len(samples)) % 16))


def bank_bytes(parts: list[np.ndarray]) -> bytes:
    require(len(parts) == len(SOURCES), "Expected nine effects and one music track")
    require(all(p.dtype == np.dtype("<i2") and p.ndim == 1 and len(p) > 0 and
                len(p) % 16 == 0 for p in parts), "Invalid bank tracks")
    content = struct.pack("<8sII10I", b"LOUNGE01", RATE, len(parts), *map(len, parts))
    content += b"".join(p.tobytes() for p in parts)
    require(len(content) <= MAX_BYTES, "Audio bank exceeds the linear memory budget")
    return content


def resample(exe: Path, ffmpeg: str, source: bytes, work: Path, music: bool) -> bytes:
    source_path, decoded_path = work / "source.ueba", work / "decoded.wav"
    source_path.write_bytes(source)
    try:
        subprocess.run([str(exe), "-i", "-o", str(decoded_path), str(source_path)],
                       cwd=work, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, timeout=60)
        command = [ffmpeg, "-v", "error", "-i", str(decoded_path)]
        if music:
            command += ["-t", str(MUSIC_SECONDS + CROSSFADE_SECONDS)]
        result = subprocess.run(command + ["-ac", "1", "-ar", str(RATE),
                                "-f", "s16le", "pipe:1"], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        return result.stdout
    finally:
        source_path.unlink(missing_ok=True)
        decoded_path.unlink(missing_ok=True)


def convert(game: Path, out: Path, survey: Path | None, archive: Path, ffmpeg: str) -> dict:
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    info = json.loads(survey.read_bytes()) if survey else None
    toc = game / game.name / "Content/Paks" / (game.name + "-Windows.utoc")
    store = IoStore(toc)
    shared = IoStore(toc.with_name("global.utoc"))
    with shared.ucas.open("rb") as handle:
        scripts = script_map(shared.read(handle, 0))
    packages = {p: i for i, p in store.paths.items() if store.chunks[i][2][-1] == 1}
    bulk = {p.rsplit(".", 1)[0]: i for i, p in store.paths.items()
            if store.chunks[i][2][-1] == 2}
    parts, mappings = [], []
    with TemporaryDirectory(prefix="audio-", dir=out) as folder, store.ucas.open("rb") as handle:
        work = Path(folder)
        with ZipFile(archive) as packed:
            for name in packed.namelist():
                if Path(name).name == name and name.endswith((".exe", ".dll")):
                    packed.extract(name, work)
        exe = work / "vgmstream-cli.exe"
        require(exe.is_file(), "vgmstream archive does not contain vgmstream-cli.exe")
        for cue, package, peak in SOURCES:
            source_path = game.name + "/Content/" + package.removeprefix("/Game/")
            require(source_path + ".uasset" in packages, f"Audio package not found: {package}")
            index = packages[source_path + ".uasset"]
            checksum = store.chunks[index][3].hex()
            if info is not None:
                cached = info[package]
                require(cached["index"] == index and cached["hash"] == checksum, "Stale survey")
            chunk = store.read(handle, index)
            entry = parse_package(chunk, scripts)
            require(entry["name"] == package, f"Unexpected package name: {package}")
            require(entry["class"] == "SoundWave", f"Not a SoundWave: {package}")
            require(source_path in bulk, f"Audio bulk payload not found: {package}")
            payload = store.read(handle, bulk[source_path])
            source_streams = list(streams(chunk, payload, entry))
            require(len(source_streams) == 1, f"Expected one stream in {package}")
            source = bytes(source_streams[0])
            music = cue == "MUSIC"
            pcm = make_pcm(resample(exe, ffmpeg, source, work, music), peak, music)
            parts.append(pcm)
            rate, frames = struct.unpack_from("<II", source, 8)
            mappings.append(dict(cue=cue, package=package, ordinal=0,
                package_blake3_160=checksum,
                package_sha256=hashlib.sha256(chunk).hexdigest(),
                bulk_sha256=hashlib.sha256(payload).hexdigest(),
                ueba_sha256=hashlib.sha256(source).hexdigest(),
                source_rate=rate, source_channels=source[5], source_frames=frames,
                output_frames=len(pcm), output_seconds=len(pcm) / RATE,
                output_pcm_sha256=hashlib.sha256(pcm.tobytes()).hexdigest(), peak_limit=peak,
                transform="32s excerpt with 0.25s wrap crossfade" if music else "5ms edge fade"))
            print(f"{cue}: {package.rsplit('/', 1)[-1]}, {len(pcm) / RATE:.3f}s", flush=True)
    bank = bank_bytes(parts)
    target = out / "audio/lounge.bin"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(bank)
    report = dict(format="LOUNGE01", rate=RATE, channels=1, bits=16,
                  bank_file="audio/lounge.bin", bank_bytes=len(bank),
                  bank_sha256=hashlib.sha256(bank).hexdigest(),
                  source_utoc=str(toc), source_utoc_sha256=hashlib.sha256(toc.read_bytes()).hexdigest(),
                  mappings=mappings,
                  notes=["Prototype cue mapping follows source asset names, not verified original trigger timing.",
                         "Music is a 32-second loop excerpt, not the complete original track."])
    (out / "audio-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(f"{target}: {len(bank):,} bytes", flush=True)
    return report


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("game", type=Path, help="Local Steam installation directory")
    cli.add_argument("--out", type=Path, default=ROOT / ".local/original-assets")
    cli.add_argument("--survey", type=Path,
                     help="Optional cached packages.json to additionally check source identity")
    cli.add_argument("--vgmstream", type=Path, default=ARCHIVE)
    cli.add_argument("--ffmpeg", default="ffmpeg")
    cli.add_argument("--all", action="store_true", help="Convert every full-length original sound instead of the small prototype bank")
    cli.add_argument("--workers", type=int, default=4)
    cli.add_argument("--movie-audio-only", action="store_true", help="Append the three logo AAC tracks to an existing full catalog")
    args = cli.parse_args()
    ffmpeg = shutil.which(args.ffmpeg)
    require(ffmpeg, "FFmpeg was not found")
    if args.movie_audio_only:
        from original_audio_full import append_movie_audio
        append_movie_audio(args.game.resolve(), args.out, ffmpeg)
    elif args.all:
        from original_audio_full import convert_all
        convert_all(args.game.resolve(), args.out, args.vgmstream.resolve(), ffmpeg, args.workers)
    else:
        convert(args.game.resolve(), args.out, args.survey, args.vgmstream.resolve(), ffmpeg)


if __name__ == "__main__":
    main()
