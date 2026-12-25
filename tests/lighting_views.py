"""Sample four lounge views on an isolated Old 3DS SD card, without rebuilding.

    python -B tests/lighting_views.py
    python -B tests/lighting_views.py --references left.png right.png corner.png
    python -B tests/lighting_views.py --existing build/full/checks/azahar_...

Ticks are relative to the first visible LCD. The camera moves with the guest
clock, so compare the landmarks before interpreting changes in brightness.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "build/full/checks/PGSD_Test.3dsx"
ASSETS = ROOT / ".local/original-full"
TICKS = {"center": 0, "left": 604, "right": 642, "corner": 233}
INPUTS = (
    # Jump to the right station, back up, then face the knight and portrait.
    "50:Y:40", "120:Y:40", "182:DOWN:12", "200:R:4", "220:LEFT:24",
    # Return to the table and back away diagonally. Sweep from the two doors
    # and gramophone to the fruit bowl, books and knight across the bar.
    "320:Y:42", "425:LEFT:41", "510:DOWN:32", "563:R:5", "597:RIGHT:57",
    "720:START:40", "800:X:40",
)
BLACK_LCD = hashlib.sha256(bytes(320 * 240 * 3)).hexdigest()


def capture():
    command = [sys.executable, "-B", str(ROOT / "tests/azahar.py"),
               "--app", str(APP), "--assets", str(ASSETS), "--no-dsp",
               "--shots", ",".join(map(str, sorted(TICKS.values()))),
               "--expect-change", "--expect-black-bottom", "--expect-exit"]
    for spec in INPUTS:
        command.extend(("--press", spec))
    proc = subprocess.run(command, cwd=ROOT, env=dict(os.environ, PGSD_FULL="1"),
                          stdout=subprocess.PIPE, text=True, timeout=210)
    print(proc.stdout, end="", flush=True)
    proc.check_returncode()
    return Path(next(line.removeprefix("Run folder ") for line in proc.stdout.splitlines()
                     if line.startswith("Run folder ")))


def verify(folder):
    run = json.loads((folder / "report.json").read_bytes())
    events = run["events"]
    if run["memory_faults"] or run["first_fault"] or not run["exited"] or "PGSD exit" not in events:
        raise RuntimeError(f"Emulator fault or missing guest exit in {folder}")
    if run["settings"]["citra_is_new_3ds"] != "Old 3DS" or run["audible_batch_samples"]:
        raise RuntimeError("Expected an Old 3DS run without DSP")
    if not any(e.startswith("PGSD original scene=1 ") for e in events):
        raise RuntimeError("Original scene did not load")
    if any(e.startswith("PGSD phase=") for e in events):
        raise RuntimeError("Entered a match during the camera sweep")
    for tick, frame in run["frames"].items():
        if frame["bottom"] != BLACK_LCD:
            raise RuntimeError(f"Bottom LCD was active at tick {tick}")
    if len({run["frames"][str(t)]["top"] for t in TICKS.values()}) != len(TICKS):
        raise RuntimeError("Repeated top LCD during the camera sweep")
    return run


def measure(path):
    """Compute display-referred BT.709 luma on the active picture including HUD."""
    with Image.open(path) as image:
        if image.size == (400, 240):
            box = (0, 7, 400, 232)  # 3DS letterbox
        elif image.size == (1602, 932):
            box = (1, 31, 1601, 931)  # 1600 x 900 reference with window frame
        elif image.width * 9 == image.height * 16:
            box = (0, 0, image.width, image.height)
        else:
            raise ValueError(f"Expected a top LCD or 16:9 scene, got {image.size} in {path}")
        pixels = np.asarray(image.convert("RGB").crop(box), dtype=np.float32)
    y = pixels @ np.array([.2126, .7152, .0722], dtype=np.float32)
    grid = [[round(float(tile.mean()), 2) for tile in np.array_split(row, 4, axis=1)]
            for row in np.array_split(y, 3, axis=0)]
    return {
        "crop_xyxy": box,
        "mean": round(float(y.mean()), 2),
        "p10_p50_p90_p99": np.percentile(y, [10, 50, 90, 99]).round(2).tolist(),
        "below_32_percent": round(float((y < 32).mean() * 100), 2),
        "at_least_192_percent": round(float((y >= 192).mean() * 100), 2),
        "mean_grid": grid,
    }


def describe(name, stats):
    print(f"{name:16s} mean {stats['mean']:6.2f}   p10/p50/p90/p99 {stats['p10_p50_p90_p99']}"
          f"   <32 {stats['below_32_percent']:.2f}%   >=192 {stats['at_least_192_percent']:.2f}%")
    for row in stats["mean_grid"]:
        print("    " + " ".join(f"{value:7.2f}" for value in row))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--existing", type=Path, help="Analyze an existing run without writing to it")
    parser.add_argument("--references", type=Path, nargs=3, metavar=("LEFT", "RIGHT", "CORNER"),
                        help="Also measure three local reference frames at native resolution")
    args = parser.parse_args()
    folder = args.existing.resolve(strict=True) if args.existing else capture()
    run = verify(folder)
    print("Run folder", folder)
    print("BT.709 luma, 0 to 255. Grid means run left to right, top to bottom.")
    report = {"app_sha256": run["sha256"], "ticks": TICKS, "views": {}, "references": {}}
    for name, tick in TICKS.items():
        path = folder / f"frame_{tick:05d}_top.png"
        stats = measure(path)
        report["views"][name] = stats
        describe(f"{name} #{tick}", stats)
    for name, path in zip(("left", "right", "corner"), args.references or ()):
        stats = measure(path)
        report["references"][name] = stats
        describe(f"reference {name}", stats)
    if not args.existing:
        with (folder / "lighting_views.json").open("x", encoding="utf8") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    print(f"PASS. {len(run['frames'])} black lower LCDs, no memory faults, guest exited.")


if __name__ == "__main__":
    main()
