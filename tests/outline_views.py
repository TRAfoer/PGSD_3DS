"""Compare search outlines on a private Old 3DS SD against matching bare views.

    python -B tests/outline_views.py
    python -B tests/outline_views.py --counter
    python -B tests/outline_views.py --views near gramophone
    python -B tests/outline_views.py --existing build/full/checks/outlines_...

The original scene geometry, lighting and camera height are retained. Each
pair uses two fixed cameras at exactly the same pose. Only one SD contains
scene/outlines.bin, restricted to the reward under test.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image

from gallery_views import APP, ASSETS, ROOT, camera_scene, capture, snapshot, verify

sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from original_outlines import pack


# Reward, camera (x,z,yaw,pitch), and region around the projected source mesh.
# The red dress is SM_Picture08. Its interaction box starts at z=1.04 m.
# The 5 cm sweep hits it at 0.89 m in the near view and misses in the far one.
# The shelf's interaction box is higher than the bottle cutout it outlines.
VIEWS = {
    "far": ("PaintingRight", (-2.625, -1., math.pi, .175), (129, 60, 271, 181)),
    "near": ("PaintingRight", (-2.625, .145, math.pi, .322), (51, 10, 349, 231)),
    "gramophone": ("Gramophone", (-2.90, -.025, 0., .064), (130, 24, 274, 223)),
    "counter": ("CounterShelf", (0., -2.89, 0., .047), (129, 115, 271, 196)),
}
LEGACY_SAMPLES = (85, 151, 213, 267, 315)
# A 0.9 s focus pulse repeats every 54 ticks. Sampling approximately once
# per second can miss every peak after changes in load time. Cover a full
# cycle in addition to the wider-spaced samples for the 2.8 s hint.
SAMPLES = tuple(sorted(set(LEGACY_SAMPLES).union(range(85, 140, 6))))
# Interiors are clear of the glow band. These rectangles catch a missing
# surface even when the frame or the horn is correctly outlined.
INTERIORS = {"far": (170, 95, 225, 140), "near": (142, 83, 252, 155),
             "gramophone": (190, 78, 215, 99)}
AFTER_A = 501
PERF = re.compile(r"PGSD perf samples=(\d+) draws=(\d+) triangles=(\d+) cpu_ms=([\d.]+) gpu_ms=([\d.]+)")


def top(folder, tick):
    return folder / f"frame_{tick:05d}_top.png"


def take_pair(folder, view):
    name, pose, _ = VIEWS[view]
    pair = folder / view
    pair.mkdir()
    app, digest = snapshot(pair)
    # gallery_views.snapshot copies the scene into two distinct private
    # directories. Mesh and texture payloads are read-only in both copies.
    off, on = pair / "mirror_left", pair / "mirror_right"
    scene = camera_scene((off / "scene/scene.bin").read_bytes(), pose)
    payload = pack(ASSETS / "scene", only={name})
    if hashlib.sha256((ASSETS / "scene/scene.bin").read_bytes()).hexdigest() != digest:
        raise RuntimeError("Scene changed while packing the outline")
    for sd in (off, on):
        (sd / "scene/scene.bin").write_bytes(scene)
    if (off / "scene/outlines.bin").exists():
        raise RuntimeError("Unexpected outlines in the private bare scene")
    (on / "scene/outlines.bin").write_bytes(payload)
    record = dict(source_scene_sha256=digest, pose=pose, reward=name,
                  outline_sha256=hashlib.sha256(payload).hexdigest())
    for mode, sd in (("off", off), ("on", on)):
        inspect = mode == "on" and view == "near"
        shots, inputs = list(SAMPLES), []
        if inspect:
            inputs.append("345:A:42")
            shots.append(AFTER_A)
        # The menu supplies a changed LCD even when the bare scene is static.
        pause = shots[-1] + 36
        shots.append(pause + 67)
        inputs.extend((f"{pause}:START:45", f"{pause+98}:X:60"))
        print(f"{view} {mode}: {name}", flush=True)
        run = capture(app, sd, shots, inputs)
        record[mode] = run.name
    return record


def check_log(run, view, enabled):
    name = VIEWS[view][0]
    events = run["events"]
    counts = [int(m[1]) for e in events if (m := re.match(r"PGSD outlines count=(\d+)", e))]
    if counts != [int(enabled)]:
        raise RuntimeError(f"{view}: unexpected outline counts {counts}")
    focused = enabled and view != "far"
    inspected = enabled and view == "near"
    focus = [e.split()[2] for e in events if e.startswith("PGSD focus ")]
    inspect = [e.split()[2] for e in events if e.startswith("PGSD inspect ")]
    if (name in focus) != focused or inspect != ([name] if inspected else []):
        raise RuntimeError(f"{view}: unexpected focus/inspect events {focus}, {inspect}")
    # Exclude measurements after A or pause. Processing and drawing overlap.
    stats = []
    for event in events:
        if event.startswith(("PGSD inspect ", "PGSD pause=1")):
            break
        m = PERF.match(event)
        if m:
            stats.append(dict(samples=int(m[1]), draws=int(m[2]), triangles=int(m[3]),
                              cpu_ms=float(m[4]), gpu_ms=float(m[5])))
    if not stats:
        raise RuntimeError(f"{view}: no rendering measurements before input")
    if enabled:
        if not any(r["draws"] and r["triangles"] for r in stats):
            raise RuntimeError(f"{view}: no outline geometry submitted")
    elif any(r["draws"] or r["triangles"] for r in stats):
        raise RuntimeError(f"{view}: draw submitted with no outline file")
    return stats


def difference(bare, lit, box):
    with Image.open(bare) as a, Image.open(lit) as b:
        if a.size != (400, 240) or b.size != a.size:
            raise ValueError("Expected upper LCD captures")
        delta = np.asarray(b.convert("RGB"), np.int16) - np.asarray(a.convert("RGB"), np.int16)
    x0, y0, x1, y1 = box
    region = delta[y0:y1, x0:x1]
    changed = np.abs(region).max(axis=2) >= 6
    gain = np.maximum(region[changed], 0).sum(axis=0)
    return dict(pixels=int(changed.sum()), gain_rgb=gain.tolist())


def surface_delta(bare, lit, view):
    with Image.open(bare) as a, Image.open(lit) as b:
        delta = np.asarray(b.convert("RGB"), np.int16) - np.asarray(a.convert("RGB"), np.int16)
    if delta[:, :45].any() or delta[:, 346:].any() or delta[:7].any() or delta[232:].any():
        raise RuntimeError(f"{view}: tint escaped the target onto the wall, HUD or letterbox")
    x0, y0, x1, y1 = INTERIORS[view]
    return delta[y0:y1, x0:x1].mean(axis=(0, 1))


def compare(folder, view, record, save):
    bare, lit = (folder.parent / record[key] for key in ("off", "on"))
    off, on = verify(bare), verify(lit)
    if off["sha256"] != on["sha256"]:
        raise RuntimeError(f"{view}: app changed between runs")
    timings = {key: check_log(run, view, key == "on") for key, run in (("off", off), ("on", on))}
    region = VIEWS[view][2]
    ticks = SAMPLES if save or top(lit,91).exists() else LEGACY_SAMPLES
    changes = {tick: difference(top(bare, tick), top(lit, tick), region) for tick in ticks}
    peak = max(ticks, key=lambda t: sum(changes[t]["gain_rgb"]))
    delta = changes[peak]
    if save:
        for key, run in (("off", bare), ("on", lit)):
            shutil.copyfile(top(run, peak), folder / f"{view}_{key}.png")
        if view == "near":
            shutil.copyfile(top(lit, AFTER_A), folder / "near_after_a.png")
    red, green, blue = delta["gain_rgb"]
    if delta["pixels"] < 32 or not (blue > red if view == "far" else min(red, blue) > green):
        raise RuntimeError(f"{view}: missing blue hint or pink focus in outlined region {changes}")
    body = None
    if view in INTERIORS:
        samples = np.stack([surface_delta(top(bare,t), top(lit,t), view) for t in ticks])
        body = samples.round(3).tolist()
        r, g, b = samples.mean(axis=0)
        if not (1 < b < 60 and (b > r if view == "far" else min(r, b) > g)):
            raise RuntimeError(f"{view}: missing surface colour or excessive opacity {body}")
        if np.ptp(samples[:, 2]) < .5:
            raise RuntimeError(f"{view}: surface is not pulsing {body}")
    after = None
    if view == "near":
        after = difference(top(bare, peak), top(lit, AFTER_A), region)
        if after["pixels"] > max(8, delta["pixels"] * .05):
            raise RuntimeError(f"Painting still differs from bare view after A: {after}")
    print(f"{view} #{peak}: {delta['pixels']} changed pixels, RGB gain {delta['gain_rgb']}"
          + (f", {after['pixels']} after A" if after else ""))
    for key, rows in timings.items():
        cpu, gpu = np.mean([[row["cpu_ms"], row["gpu_ms"]] for row in rows], axis=0)
        print(f"  {key:3s} {len(rows)} windows, {max(r['draws'] for r in rows)} draws,"
              f" {max(r['triangles'] for r in rows)} triangles, CPU {cpu:.3f} ms, GPU {gpu:.3f} ms")
    return dict(peak=peak, changes=changes, body_rgb=body, after_a=after,
                perf=timings, app_sha256=on["sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--views", nargs="+", choices=VIEWS, help="Choose one or more fixed views")
    mode.add_argument("--counter", action="store_true", help="Include the masked bottle shelf")
    mode.add_argument("--existing", type=Path, help="Recheck a recorded set without starting the emulator")
    args = parser.parse_args()
    if args.existing:
        folder = args.existing.resolve(strict=True)
        runs = json.loads((folder / "runs.json").read_bytes())
    else:
        folder = Path(tempfile.mkdtemp(prefix="outlines_", dir=APP.parent))
        runs = {}
    print("Outline folder", folder, flush=True)
    views = list(runs) if args.existing else args.views or list(VIEWS)[:4 if args.counter else 3]
    results = {}
    for view in dict.fromkeys(views):
        if not args.existing:
            runs[view] = take_pair(folder, view)
            (folder / "runs.json").write_text(json.dumps(runs, indent=2) + "\n", encoding="utf8")
        results[view] = compare(folder, view, runs[view], save=not args.existing)
        if not args.existing:
            (folder / "measurements.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print(f"PASS. {len(results)} paired outline views, silent Old 3DS, black lower LCD.")


if __name__ == "__main__":
    main()
