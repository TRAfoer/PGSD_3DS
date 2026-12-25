"""Bake the active first-room search overlays against the packed 3DS scene."""
import argparse
import json
from pathlib import Path
import struct
import zlib

import numpy as np

from original_outline_bindings import outline_bindings
from original_outline_geometry import build_outline_geometry

ROOT = Path(__file__).resolve().parents[2]
HEADER = struct.Struct("<8sIII5f")
RECORD = struct.Struct("<24s8I21f")
SHELL, PLANE, FRONT, WIN, FIXED, EXPLICIT = 0, 1, 2, 4, 8, 16


def surface_normals(folder, lods, report, index):
    """Keep the authored hard normals for shading, separate from the smooth hull.

    Atlas chart seams split vertices but preserve triangle order. Map back
    through each corner so the surface stream follows the actual P3M indices.
    """
    instance = report["instances"][index]
    batch = report["batches"][instance["mesh"]]
    mesh = (folder / "mesh" / (batch["id"] + ".p3m")).read_bytes()
    nv, ni = struct.unpack_from("<II", mesh)
    packed = np.frombuffer(mesh, "<u2", ni, 8 + nv*24)
    with np.load(folder / lods["meshes"][batch["source"]]["file"]) as src:
        start = batch["first_index"]
        original = src["indices"][start:start + ni]
        remap = np.full(nv, -1, np.int32)
        remap[packed] = original
        if (remap < 0).any() or not np.array_equal(remap[packed], original):
            raise ValueError("Lost corner mapping for " + batch["source"])
        normal = src["normal"][remap, :3][:, [0, 2, 1]]
    world = normal @ np.linalg.inv(np.asarray(instance["matrix"])[:3, :3])
    length = np.linalg.norm(world, axis=1, keepdims=True)
    if (length < 1.e-9).any() or not np.isfinite(world).all():
        raise ValueError("Invalid overlay normals")
    result = np.zeros((nv, 4), np.int8)
    result[:, :3] = np.rint(127 * world / length)
    return result.tobytes()


def pack(folder, only=None):
    """only limits a test snapshot to named objects without changing its scene."""
    folder = Path(folder)
    scene = (folder / "scene.bin").read_bytes()
    magic, meshes, count = struct.unpack_from("<8sII", scene)
    if magic != b"PGSCN006":
        raise ValueError("Expected the baked full scene")
    start = struct.calcsize("<8s4I20f") + meshes * struct.calcsize("<24s3I4f")
    placements = scene[start:start + count * struct.calcsize("<3I16f")]
    report = json.loads((folder / "runtime-report.json").read_bytes())
    lods = json.loads((folder / "lods/manifest.json").read_bytes())
    bindings = outline_bindings(folder, instances=report["instances"])
    rules, trace = bindings["rules"], bindings["trace"]
    # Main-game level 1 in art_context. The distant toilet is a separate
    # search on loss, outside the current walkable room.
    fixed = {}
    for soul in rules["fixed"]:
        cond = soul["condition"]
        if soul["guaranteed"] and 1 in cond.get("AllowedGameLevels", []):
            for spot in soul["spots"]:
                fixed[spot] = cond["RequiredLevelWinCount"]
    points = [p for p in bindings["points"] if p["enabled"] and
              (p["aura"] or p["hint_without_aura"]) and not p["can_lose"] and
              (only is None or p["name"] in only)]
    if not points or (only is not None and {p["name"] for p in points} != set(only)):
        raise ValueError("Unknown or unavailable search hint")
    geometry = build_outline_geometry(folder, dict(bindings, points=points),
                                      report["instances"], report["batches"], report["textures"])
    data = bytearray()
    for p, (verts, indices, mask) in zip(points, geometry, strict=True):
        indices = np.asarray(indices, dtype="<u2").ravel()
        verts = np.asarray(verts, dtype="<f4")
        slots = p["instances"]
        if not (0 < len(verts) <= 65535 and verts.shape == (len(verts), 6) and
                np.isfinite(verts).all() and 0 < indices.size <= 196605 and
                indices.size % 3 == 0 and indices.max() < len(verts) and
                0 < len(slots) <= 16 and all(0 <= i < count for i in slots)):
            raise ValueError("Invalid outline geometry " + p["name"])
        flags = PLANE if mask is not None else SHELL
        if mask is not None and len(mask) != 128 * 128:
            raise ValueError("Invalid outline mask")
        if p["front_only"]:
            flags |= FRONT
        if p["appear_on"] == "Win":
            flags |= WIN
        if p["name"] in fixed:
            flags |= FIXED
        # An OutlineActor on a background cutout is not a spawn assignment.
        # Exclude it from the local stand-in draw. A test can explicitly
        # supply its assignment using an isolated, single-object scene.
        if p["name"] == "CounterShelf" and only is None:
            flags |= EXPLICIT
        normals = [surface_normals(folder, lods, report, i) for i in slots]
        sizes = [len(n)//4 for n in normals]
        data.extend(RECORD.pack(p["name"].encode("ascii"), p["id"], flags, p["variant"],
                                fixed.get(p["name"], 0), len(slots), len(verts), len(indices), sum(sizes),
                                *p["center"], *p["extent"], *np.ravel(p["axes"]),
                                *p["front"], *p["origin"]))
        data.extend(struct.pack(f"<{len(slots)}I", *slots))
        data.extend(struct.pack(f"<{len(slots)}I", *sizes))
        data.extend(b"".join(normals))
        data.extend(verts.tobytes())
        data.extend(indices.tobytes())
        if mask is not None:
            data.extend(mask)
    return HEADER.pack(b"PGOUT002", len(points), zlib.crc32(placements), zlib.crc32(data),
                       trace["length"], trace["radius"], *trace["eye_offset"]) + data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=ROOT / ".local/original-full")
    folder = parser.parse_args().assets / "scene"
    blob = pack(folder)
    (folder / "outlines.bin").write_bytes(blob)
    print(f"Search outlines: {HEADER.unpack_from(blob)[1]} objects, {len(blob):,} bytes")
