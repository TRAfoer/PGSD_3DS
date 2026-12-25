"""Capture two fixed gallery views on private Old 3DS SDs, without rebuilding.

    python -B tests/gallery_views.py
    python -B tests/gallery_views.py --references mirror-left.png mirror-right.png
    python -B tests/gallery_views.py --existing build/full/checks/gallery_...
    python -B tests/gallery_views.py --sweep
    python -B tests/gallery_views.py --existing build/full/checks/azahar_...

Left/right denotes the mirror's screen position. The default runs use original
geometry and PICA projection with a replacement Search eye and target in each
test copy only. The optional button sweep depends on guest clock timing.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

from lighting_views import APP, ASSETS, BLACK_LCD, ROOT, describe, measure
from story_fixture import write_story


# (eye X, eye Z, yaw, pitch), metres and radians. Least-squares fits of
# front corners of 7/9 original picture frames to the respective 1600x900
# reference crops. Search height/FOV are unchanged. RMS per coordinate
# at 400x225 is approximately 0.30/0.34 px. These are estimated poses.
POSES = {
    "mirror_left": (0.100922, -0.843697, 3.932080, 0.287043),
    "mirror_right": (0.013315, -0.878718, 2.678638, 0.327612),
}
FIXED_TICK = 120
SWEEP_TICKS = {"mirror_left": 352, "mirror_right": 315}
INPUTS = (
    # Let startup settle before these short, clock-sensitive movements.
    # Step away from the mirror at a slight angle, then look up and turn.
    "165:RIGHT:3", "177:UP:19", "205:R:20", "237:RIGHT:145",
    # Lower the camera a little between the two sets of paintings.
    "330:L:2", "425:START:35", "510:X:40",
)
# Rectangles in upper LCD coordinates. Sample the gold rim separately.
REGIONS = {
    "mirror_left": {
        "mirror": (14, 66, 52, 123), "wall": (114, 112, 135, 149),
        "mirror_rim": (83, 86, 91, 102),
        "wine_glass": (176, 113, 186, 134), "portrait": (223, 147, 241, 176),
        "landscape": (147, 44, 168, 59),
    },
    "mirror_right": {
        "mirror": (301, 73, 355, 151), "wall": (194, 117, 211, 151),
        "mirror_rim": (260, 109, 267, 121),
        "wine_glass": (192, 178, 206, 206), "portrait": (163, 51, 203, 82),
        "landscape": (110, 177, 138, 205),
    },
}


def capture(app, assets, shots, inputs, story=None):
    command = [sys.executable, "-B", str(ROOT / "tests/azahar.py"),
               "--app", str(app), "--assets", str(assets), "--no-dsp",
               "--shots", ",".join(map(str, shots)), "--expect-change",
               "--expect-black-bottom", "--expect-exit"]
    if story is not None:
        command.extend(("--import-story", str(story)))
    for spec in inputs:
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
    return run


def camera_scene(source, pose):
    # SceneHeader in original_scene.c. Search follows the seven match floats.
    offset = struct.calcsize("<8s4I7f")
    _, y, _, _, _, _, fov = struct.unpack_from("<7f", source, offset)
    if abs(y - 1.840011) > .001 or abs(fov - 50.534016) > .001:
        raise RuntimeError("Search height or FOV changed, recalibrate gallery poses")
    # SPOT_TABLE starts at x=0, z=2.70, yaw=0, pitch=-0.13. Its offsets
    # cancel the -2.70 and +0.13 in original_scene_draw at rest.
    x, z, yaw, pitch = pose
    cp = math.cos(pitch)
    eye = (x, y, z)
    target = (x + math.sin(yaw) * cp, y + math.sin(pitch), z - math.cos(yaw) * cp)
    data = bytearray(source)
    struct.pack_into("<6f", data, offset, *eye, *target)
    return data


def scene_files(data):
    """List exactly the external mesh/texture payloads referenced by scene.bin."""
    magic, meshes, instances, textures, _ = struct.unpack_from("<8s4I", data)
    if magic not in (b"PGSCN004", b"PGSCN005", b"PGSCN006"):
        raise RuntimeError(f"Unsupported scene header {magic!r}")
    mesh_start = struct.calcsize("<8s4I20f")
    mesh_stride = struct.calcsize("<24s3I4f")
    texture_start = mesh_start + meshes * mesh_stride + instances * struct.calcsize("<3I16f")
    paths = set()
    for folder, suffix, start, count, stride in (
        ("mesh", ".p3m", mesh_start, meshes, mesh_stride),
        ("texture", ".pgt", texture_start, textures, struct.calcsize("<24s2I")),
    ):
        for pos in range(start, start + count * stride, stride):
            code = data[pos:pos+16].decode("ascii")
            if len(code) != 16 or not all(c in "0123456789abcdef" for c in code):
                raise ValueError(f"Invalid {folder} ID in scene.bin")
            paths.add(Path(folder) / (code + suffix))
    return sorted(paths)


def snapshot(folder):
    """Freeze the app and referenced scene files once, before starting either run."""
    scene = ASSETS / "scene"
    source = (scene / "scene.bin").read_bytes()
    files = scene_files(source)
    app = folder / APP.name
    shutil.copyfile(APP, app)
    # Hard links are only between the two private copies, never to the source.
    left, right = (folder / view / "scene" for view in POSES)
    for dest in (left, right):
        (dest / "mesh").mkdir(parents=True)
        (dest / "texture").mkdir()
    for path in files:
        shutil.copyfile(scene / path, left / path)
        os.link(left / path, right / path)
    for view, pose in POSES.items():
        (folder / view / "scene/scene.bin").write_bytes(camera_scene(source, pose))
    if (app.read_bytes() != APP.read_bytes() or source != (scene / "scene.bin").read_bytes()
            or any((scene / p).read_bytes() != (left / p).read_bytes() for p in files)):
        raise RuntimeError("App or scene changed during snapshot, retry after the bake")
    # The game reads other asset categories via junctions as in azahar.py.
    # In particular the full video and audio trees are not cloned.
    env = dict(os.environ, PGSD_SOURCE=str(ASSETS), PGSD_SNAPSHOT=str(folder))
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", """
        $ErrorActionPreference = 'Stop'
        foreach ($view in 'mirror_left','mirror_right') {
            $dest = Join-Path $env:PGSD_SNAPSHOT $view
            foreach ($name in 'audio','drinks','events','media','player','sprites','ui') {
                New-Item -ItemType Junction -Path (Join-Path $dest $name) -Target (Join-Path $env:PGSD_SOURCE $name) | Out-Null
            }
        }
    """], check=True, env=env)
    return app, hashlib.sha256(source).hexdigest()


def fixed_pair():
    folder = Path(tempfile.mkdtemp(prefix="gallery_", dir=APP.parent))
    print("Gallery folder", folder, flush=True)
    app, digest = snapshot(folder)
    manifest = {"source_scene_sha256": digest, "estimated_poses": POSES, "runs": {}}
    for view in POSES:
        # Only use buttons after capturing the wall. The final shot records the
        # pause menu for azahar.py's --expect-change check.
        run = capture(app, folder / view, [0, FIXED_TICK, 300], ("175:START:55", "350:X:60"))
        manifest["runs"][view] = run.name
        shutil.copyfile(run / f"frame_{FIXED_TICK:05d}_top.png", folder / f"{view}.png")
    (folder / "pair.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
    return folder


def gallery_stats(path, view):
    stats = measure(path)
    x0, y0, x1, y1 = stats["crop_xyxy"]
    sx, sy = (x1 - x0) / 400, (y1 - y0) / 225
    means = {}
    with Image.open(path) as source:
        rgb = source.convert("RGB")
        for name, (l, t, r, b) in REGIONS[view].items():
            box = (x0 + l * sx, y0 + (t - 7) * sy, x0 + r * sx, y0 + (b - 7) * sy)
            region = np.asarray(rgb.crop(box), dtype=np.float32)
            means[name] = round(float(region.mean(axis=(0, 1)) @ [.2126, .7152, .0722]), 2)
    stats["region_means"] = means
    return stats


def wall_grain(path,view):
    """High-frequency residual in flat plaster, away from shadows and frames."""
    box=(114,122,135,149) if view=="mirror_left" else (194,117,211,151)
    with Image.open(path) as source:
        rgb=np.asarray(source.convert("RGB").crop(box),dtype=float)
    neighbours=(rgb[1:-1,:-2]+rgb[1:-1,2:]+rgb[2:,1:-1]+rgb[:-2,1:-1])*.25
    return (rgb[1:-1,1:-1]-neighbours).std(axis=(0,1)).round(3).tolist()


def check_wall(path,view):
    grain=wall_grain(path,view)
    luma=gallery_stats(path,view)["region_means"]["wall"]
    if not 27 < luma < 35:
        raise RuntimeError(f"{view}: wall lost its baked lighting ({luma})")
    # RGB565 on this nearly flat wall produced 0.72-0.98 in red and blue.
    if max(grain[0],grain[2])>.60:
        raise RuntimeError(f"{view}: excessive wall grain {grain}")
    return grain


def check_hold_r_wall(folder):
    # Continue a search checkpoint to reach these same poses in the release build.
    story=folder/"checkpoint"
    write_story(story)
    for view in POSES:
        run=capture(APP.parents[1]/'PGSD_3DS.3dsx',folder/view,[80,750,840],
                    ["30:A:25","110:DOWN:28","180:R:90","200:A:32","285:A:28",
                     "930:START:36","1020:X:40"],story=story)
        verify(run)
        trace=(run/"Azahar/sdmc/3ds/PGSD_3DS/entry.log").read_text()
        if "mode=full slot=1" not in trace or "stable" not in trace or " bloom " not in trace:
            raise RuntimeError(f"Full renderer missing on R+A in {run}")
        print(view,"R+A wall grain RGB",check_wall(run/"frame_00840_top.png",view))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--existing", type=Path, help="Read an existing pair or sweep without writing to it")
    mode.add_argument("--sweep", action="store_true", help="Use the original D-pad and shoulder button sweep")
    parser.add_argument("--references", type=Path, nargs=2, metavar=("MIRROR_LEFT", "MIRROR_RIGHT"),
                        help="Measure two local reference frames at native resolution")
    args = parser.parse_args()
    if args.existing:
        folder = args.existing.resolve(strict=True)
    elif args.sweep:
        shots = [0] + sorted(t + dt for t in SWEEP_TICKS.values() for dt in (-3, -1, 0, 1, 3))
        folder = capture(APP, ASSETS, shots, INPUTS)
    else:
        folder = fixed_pair()
    pair = folder / "pair.json"
    if pair.exists():
        metadata = json.loads(pair.read_bytes())
        paths = {view: folder.parent / metadata["runs"][view] for view in POSES}
        ticks = dict.fromkeys(POSES, FIXED_TICK)
    else:
        metadata = {}
        paths = dict.fromkeys(POSES, folder)
        ticks = SWEEP_TICKS
    runs = {path: verify(path) for path in set(paths.values())}
    if len({run["sha256"] for run in runs.values()}) != 1:
        raise RuntimeError("Different programs used for the two views")
    if len({runs[paths[v]]["frames"][str(t)]["top"] for v, t in ticks.items()}) != len(ticks):
        raise RuntimeError("Both views had identical top LCDs, check Search camera selection")
    if metadata:
        for view, path in paths.items():
            frames = runs[path]["frames"]
            if frames["0"]["top"] != frames[str(ticks[view])]["top"]:
                raise RuntimeError(f"Fixed view {view} changed before pause in {path}")
    print("Gallery folder", folder)
    print("BT.709 luma, 0 to 255. Grid means run left to right, top to bottom.")
    report = {"app_sha256": next(iter(runs.values()))["sha256"], "ticks": ticks,
              "regions_xyxy": REGIONS, "views": {}, "references": {}, **metadata}
    for i, (view, tick) in enumerate(ticks.items()):
        files = {"views": paths[view] / f"frame_{tick:05d}_top.png"}
        if args.references:
            files["references"] = args.references[i]
        for group, path in files.items():
            stats = gallery_stats(path, view)
            if group=="views" and metadata:
                stats["wall_grain_rgb"]=wall_grain(path,view) if args.existing else check_wall(path,view)
                print("   wall grain RGB",stats["wall_grain_rgb"])
            report[group][view] = stats
            describe(f"{view} #{tick}" if group == "views" else f"reference {view}", stats)
            print("   ", stats["region_means"])
    if not args.existing:
        if metadata:
            check_hold_r_wall(folder)
        with (folder / "gallery_views.json").open("x", encoding="utf8") as out:
            json.dump(report, out, indent=2)
            out.write("\n")
    count = sum(len(run["frames"]) for run in runs.values())
    print(f"PASS. {count} black lower LCDs, no memory faults, guest exited.")


if __name__ == "__main__":
    main()
