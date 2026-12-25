"""Synthesize the lounge's original jazz waltz and interface sounds using NumPy."""

from pathlib import Path
import argparse
import struct

import numpy as np


RATE = 22050
BEAT = 60 / 90
OUTPUT = Path(__file__).resolve().parents[1] / "romfs/audio/lounge.bin"


def silence(seconds):
    return np.zeros((round(seconds * RATE) + 15) & ~15)


def envelope(t, attack, decay):
    start = np.sin(np.minimum(t / attack, 1) * np.pi / 2) ** 2
    end = np.sin(np.minimum((t[-1] - t) / min(0.055, t[-1] * 0.32), 1) * np.pi / 2) ** 2
    return start * end * np.exp(-t / decay)


def play(track, when, duration, note, gain, timbre):
    t = np.arange(round(duration * RATE)) / RATE
    freq = 440 * 2 ** ((note - 69) / 12)
    phase = 2 * np.pi * freq * t
    if timbre == "keys":
        tine = np.sin(2.002 * phase) * np.exp(-t / 0.14)
        wave = (np.sin(phase + 0.4 * tine) + 0.13 * np.sin(phase * 1.0016))
        wave *= envelope(t, 0.010, duration * 0.36)
    elif timbre == "bass":
        phase += 0.23 * np.sin(phase) * np.exp(-t / 0.095)
        wave = np.sin(phase) + 0.42 * np.sin(2 * phase) + 0.14 * np.sin(3 * phase)
        wave *= envelope(t, 0.007, duration * 0.42)
    elif timbre == "glass":
        wave = np.sin(phase) + 0.22 * np.sin(2.71 * phase) * np.exp(-t / 0.08)
        wave += 0.09 * np.sin(4.13 * phase) * np.exp(-t / 0.04)
        wave *= envelope(t, 0.003, duration * 0.24)
    else:
        raise ValueError(timbre)
    offset = round(when * RATE)
    track[offset:offset + len(t)] += gain * wave


def waltz():
    # Sixteen bars in C, with the last G13 resolving to bar one.
    # Bass, upper voicing, and sparse melody on swung eighth notes.
    score = [
        (36, (52, 59, 62, 67), ((0.62, 76), (1.0, 79), (2.0, 74))),
        (40, (55, 59, 62, 66), ((0, 71), (1.62, 74))),
        (38, (53, 57, 60, 64), ((0, 72), (1.62, 69), (2.0, 72))),
        (43, (53, 59, 64, 69), ((0, 71),)),
        (40, (55, 59, 62, 64), ((0.62, 76), (1, 79), (2, 83))),
        (45, (55, 58, 61, 64), ((0, 82), (1.62, 76))),
        (38, (53, 57, 60, 64), ((0, 77), (1, 76), (1.62, 74))),
        (43, (53, 60, 62, 69), ((0, 72), (2.0, 67))),
        (41, (52, 57, 60, 67), ((0, 69), (1.62, 72))),
        (41, (50, 56, 60, 67), ((0, 68), (1.62, 72))),
        (40, (55, 59, 62, 66), ((0, 67), (1.62, 71), (2, 74))),
        (45, (55, 61, 66, 71), ((0, 73), (2, 76))),
        (38, (53, 57, 60, 64), ((0, 77), (1.62, 81), (2, 79))),
        (43, (53, 59, 64, 69), ((0, 76), (1, 74), (1.62, 71))),
        (36, (52, 57, 62, 67), ((0, 72),)),
        (43, (53, 59, 64, 69), ((1.62, 69), (2, 71))),
    ]
    track = silence(len(score) * 3 * BEAT)
    rng = np.random.default_rng(4017)
    for bar, (root, chord, melody) in enumerate(score):
        start = bar * 3 * BEAT
        play(track, start, 1.01, root, 0.65, "bass")
        if bar % 4 != 3:
            play(track, start + BEAT * 2, 0.50, root + 7, 0.32, "bass")
        for i, note in enumerate(chord):
            play(track, start + 0.035 + 0.019 * i, 1.48, note, 0.21, "keys")
        if bar % 2 == 0:
            for note in chord[1:]:
                play(track, start + 1.64 * BEAT, 0.49, note, 0.095, "keys")
        for beat, note in melody:
            length = min(0.91, (3 - beat) * BEAT - 0.035)
            play(track, start + beat * BEAT + 0.008, length, note, 0.31, "glass")
        # Filtered noise from a soft circular brush stroke, one per bar.
        brush = rng.normal(size=RATE // 3)
        brush = np.convolve(brush, [0.25, 0.5, 0, -0.5, -0.25], "same")
        brush *= envelope(np.arange(len(brush)) / RATE, 0.033, 0.091)
        at = round((start + BEAT) * RATE)
        track[at:at + len(brush)] += 0.027 * brush
    # Reflections wrap across the final bar. Fade the last few milliseconds at the seam.
    dry = track.copy()
    for delay, gain in ((0.039, 0.09), (0.117, 0.068), (0.315, 0.046)):
        track += gain * np.roll(dry, round(delay * RATE))
    edge = np.sin(np.linspace(0, np.pi / 2, 110)) ** 2
    track[:len(edge)] *= edge
    track[-len(edge):] *= edge[::-1]
    return track


def cue(notes, gap, duration, timbre="glass"):
    track = silence((len(notes) - 1) * gap + duration + 0.005)
    for i, note in enumerate(notes):
        play(track, i * gap, duration, note, 0.83 if i == 0 else 1, timbre)
    return track


def pcm(track, peak):
    samples = np.rint(track * (32767 * peak / np.max(np.abs(track)))).astype("<i2")
    if samples[0] or samples[-1] or len(samples) % 16:
        raise ValueError("Invalid sample boundaries")
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path)
    args = parser.parse_args()
    if args.assets:
        source = args.assets / "audio/lounge.bin"
        if source.exists() and (not source.is_file() or source.stat().st_size > 2_000_000):
            raise ValueError("Custom audio bank must be a file of at most 2 MB")
        bank = source.read_bytes() if source.is_file() else None
        if bank is None:
            # Optional custom audio uses the same independent synthesis as default.
            bank = make_bank()
        validate_bank(bank)
        target = Path(__file__).resolve().parents[1] / "build/custom/audio/lounge.bin"
    else:
        bank = make_bank()
        target = OUTPUT
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_bytes(bank)
    print(f"{target}: {len(bank)} bytes")


def validate_bank(bank):
    if len(bank) < 56 or len(bank) > 2_000_000:
        raise ValueError("Audio bank exceeds its size bounds")
    signature, rate, count, *lengths = struct.unpack_from("<8sII10I", bank)
    if signature != b"LOUNGE01" or rate != RATE or count != 10:
        raise ValueError("Invalid audio bank format")
    if any(not n or n % 16 for n in lengths) or 56 + 2*sum(lengths) != len(bank):
        raise ValueError("Invalid audio bank track lengths")


def make_bank():
    # Order must match SoundCue in source/audio.h. The music goes last.
    parts = [
        pcm(cue([81], 0, 0.084), 0.105),                     # move
        pcm(cue([76, 83], 0.063, 0.20), 0.174),             # confirm
        pcm(cue([60, 64, 67], 0.104, 0.23, "keys"), 0.17),   # deal
        pcm(cue([81, 86], 0.054, 0.29), 0.16),              # peek
        pcm(cue([67, 74, 79], 0.064, 0.35), 0.18),          # reveal
        pcm(cue([72, 76, 79, 83, 86], 0.093, 0.68), 0.18),  # win
        pcm(cue([69, 65, 62], 0.169, 0.56, "keys"), 0.18),   # loss
        pcm(cue([74, 69], 0.047, 0.14, "keys"), 0.153),      # cancel
        pcm(cue([59, 58], 0.062, 0.105, "keys"), 0.16),      # deny
        pcm(waltz(), 0.19),
    ]
    header = struct.pack("<8sII10I", b"LOUNGE01", RATE, len(parts), *map(len, parts))
    bank = header + b"".join(p.tobytes() for p in parts)
    if len(bank) > 2_000_000:
        raise ValueError("Audio bank exceeds the linear memory budget")
    return bank


if __name__ == "__main__":
    main()
