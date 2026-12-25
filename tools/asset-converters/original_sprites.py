"""Pack every original Paper2D asset and texture-array slice for bounded playback."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image

from original_media import tile_rgba4
from original_properties import Properties, package_path
from original_scene import transform_matrix

ROOT = Path(__file__).resolve().parents[2]
PAGE = 128
CACHE_PAGES = 32
# Fixed-size pools mirror source/original_sprites.c. The extra pools use 4 MiB
# at most and never take slots from the regular sprite and drink cache.
REGULAR = (PAGE, PAGE)
CACHE_SLOTS = {REGULAR: CACHE_PAGES, (256, 256): 16, (512, 256): 2, (512, 512): 3}
NONE = 0xffffffff
HEADER = struct.Struct("<8s7I")
SPRITE = struct.Struct("<4I4f")
CLIP = struct.Struct("<24s5I")
FRAME = struct.Struct("<2I")
COMPONENT = struct.Struct("<24s4I20f")
VERTEX = np.dtype([("position", "<f4", 3), ("uv", "<f4", 2)])
AXES = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
CUPS = struct.Struct("<8s72s96s3I16f")


def identity(path):
    return hashlib.sha1(path.encode("utf8")).hexdigest()[:16]


def world_mask(path):
    name = path.rsplit("/", 1)[-1]
    if name in ("LV_Sandbox_MainGame", "LV_Sandbox_MainGame_Env", "LV_Sandbox_MainGame_Prop",
                "LV_Sandbox_MainGame_GamePlay", "LV_Sandbox_MainGame_InteractObject"):
        return 6
    if name == "LV_Sandbox_MainGame_Light_MainGame":
        return 2
    if name in ("LV_Sandbox_MainGame_Light_Search", "LV_Sandbox_SearchMode_Fam"):
        return 4
    return 0


def character_page_size(package, size):
    if "/Art/Character/Ghost/" in package:
        return 256, 256
    if "/Art/Character/Fam/" in package:
        w, h = size
        if max(w, h) <= 252:
            return 256, 256
        # Use a half-height page when it can hold the entire 508-wide crop.
        return (512, 256) if h * min(w, 508) <= 252 * w else (512, 512)
    return REGULAR


def page_image(image, dimensions=REGULAR):
    image = image.convert("RGBA")
    size = image.size
    width, height = dimensions
    image.thumbnail((width-4, height-4), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", dimensions)
    canvas.paste(image, (2, 2))
    # Native 3D sampler UVs follow the source UE top-to-bottom V convention.
    # Citro2D's SubTexture convention differs; do not apply its top/bottom flip
    # to the direct vertex shader (verified against upright original Fam frames).
    uv = [image.width / width, image.height / height, 2 / width, 2 / height]
    return tile_rgba4(canvas, width, height), uv, size


def add_spawned_cups(scene, props, clips, clip_index, components, coverage, out):
    """Instantiate the shipped glass component at its original handler transform.

    Native ArrangeGlassesSymmetric uses (index-(count-1)*.5)*offset*multiplier.
    These display indices bridge framework input; native placement scheduling is
    recorded separately because it is not executed by this renderer.
    """
    handlers = [(world, a) for world, level in scene["worlds"].items()
                for a in level.get("actors", []) if a.get("type") == "BP_GrassPlacementHandler_C"]
    if not handlers:
        return None
    world, handler = next((w, a) for w, a in handlers if w.endswith("_GamePlay"))
    package = package_path(handler["properties"]["GlassClass"])
    objects = props.package(package)
    default = props.inherited(next(o for o in objects if o["Name"].startswith("Default__")))
    template = next(o for o in objects if o["Name"] == "PaperFlipbook_Glass_GEN_VARIABLE")
    values = props.inherited(template)
    vector = lambda v, keys, fallback: [float(v.get(k, fallback)) for k in keys]
    local = transform_matrix(vector(values.get("RelativeLocation", {}), "XYZ", 0),
                             vector(values.get("RelativeRotation", {}), ("Pitch", "Yaw", "Roll"), 0),
                             vector(values.get("RelativeScale3D", {}), "XYZ", 1))
    offset = vector(handler["properties"]["SpawnLocationOffset"], "XYZ", 0)
    animation = [package_path(default["Flipbook "+name]) for name in ("Start", "Loop", "Selected", "Pick")]
    for source in animation:
        if source not in clip_index:
            raise ValueError(f"Missing source glass animation: {source}")
    colours = [vector(default[name], "RGBA", 1) for name in
               ("Default Color", "Focus Color", " Minus Color", "Minus Focus Color")]
    ids, matrices = [], []
    for index in range(3):
        key = f"{world}.{handler['export']}.SpawnedGlass.{index}"
        translate = np.eye(4)
        translate[:3, 3] = np.asarray(offset)*(index-1)
        ue = np.asarray(handler["matrix"]) @ translate @ local
        matrix = AXES @ ue @ AXES
        matrix[:3, 3] *= .01
        record = {"id": identity(key), "clip": clip_index[animation[1]], "flags": 1|2|8|16,
                  "initial_ms": 0, "cached_frame": 0, "matrix": matrix.ravel().tolist(), "colour": colours[0]}
        ids.append(record["id"])
        matrices.append(ue.tolist())
        components.append(record)
        coverage["components"][key] = {"index": len(components)-1, "id": record["id"], "name": f"SpawnedGlass{index}",
                                        "source": animation[1], "flags": record["flags"], "spawned": True}
    durations = [int(np.ceil(clips[clip_index[animation[i]]]["units"]*1000/clips[clip_index[animation[i]]]["fps"]))
                 for i in (0, 2, 3)]
    padded = lambda values: b"".join(v.encode().ljust(24, b"\0") for v in values)
    (out/"cups.bin").write_bytes(CUPS.pack(b"PGCUP001", padded(ids), padded([identity(x) for x in animation]),
                                         *durations, *(c for colour in colours for c in colour)))
    return {"source_handler": f"{world}.{handler['export']}", "source_template": package+"."+str(objects.index(template)),
            "component_ids": ids, "animations": animation, "duration_ms": durations, "colours": colours,
            "matrix_ue_cm": matrices, "source_offset": offset,
            "placement_rule": "ArrangeGlassesSymmetric: (index-(count-1)*0.5)*SpawnLocationOffset*distanceMultiplier; rendered display indices are left-to-right, count=3, multiplier=1.",
            "native_evidence": {"body_rva": "0x4dc5e30", "exec_rva": "0x4d1c880",
                                "constant_one_va": "0x146926338", "constant_half_va": "0x14692631c",
                                "add_glass_body_rva": "0x4dc5830",
                                "initial_spawn_order": "AddGlassToBoard initially alternates 0,+offset,-offset for first three entries; ArrangeGlassesSymmetric establishes the ordered layout.",
                                "file": "cup-native-evidence.json"},
            "placement_assumption": "Framework chooses three glasses and distanceMultiplier=1; native gameplay scheduling of ArrangeGlassesSymmetric is not replayed.",
            "state_bridge": "Framework round states drive original start/loop/focus/pick clips; native game rule execution is not claimed."}


def convert(folder, out):
    folder, out = Path(folder), Path(out)
    art = json.loads((folder / "catalog.json").read_bytes())["assets"]
    scene = json.loads((folder / "scene/scene-catalog.json").read_bytes())
    props = Properties(folder / "properties")
    (out / "pages").mkdir(parents=True, exist_ok=True)
    sprites, clips, frames, components, vertices = [], [], [], [], []
    sprite_index, clip_index, pages, page_lookup = {}, {}, [], {}
    coverage = {"sprites": {}, "flipbooks": {}, "arrays": {}, "images": {}, "components": {}}

    # Preserve the original deduplication order for all non-character assets.
    # A few character frames share a 128px thumbnail with another frame or
    # even an effect. Give each its own page and append collisions at the end.
    character_owner, overflow = {}, []

    def write_page(index, dimensions, data):
        relative = f"pages/{index:08d}.pgt"
        (out / relative).write_bytes(struct.pack("<II", *dimensions)+data)
        pages[index] = {"file": relative, "sha256": hashlib.sha256(data).hexdigest(),
                        "bytes": len(data), "size": list(dimensions)}

    def add_page(image, dimensions=REGULAR):
        data, bounds, original_size = page_image(image)
        digest = hashlib.sha256(data).hexdigest()
        if digest not in page_lookup:
            page_lookup[digest] = len(pages)
            pages.append(None)
        index = page_lookup[digest]
        if dimensions != REGULAR:
            data, bounds, _ = page_image(image, dimensions)
            if pages[index] is None:
                character_owner[index] = len(sprites)
                write_page(index, dimensions, data)
            else:
                overflow.append((len(sprites), dimensions, data))
        elif index in character_owner:
            previous = pages[index]
            overflow.append((character_owner.pop(index), previous["size"],
                             (out / previous["file"]).read_bytes()[8:]))
            write_page(index, REGULAR, data)
        elif pages[index] is None:
            write_page(index, REGULAR, data)
        return index, bounds, original_size

    def add_clip(package, kind, sequence, fps):
        first = len(frames)
        frames.extend(sequence)
        clip_index[package] = len(clips)
        clips.append({"id": identity(package), "type": kind, "first": first, "count": len(sequence),
                      "units": sum(run for _, run in sequence), "fps": fps, "source": package})
        return len(clips)-1

    for package, entry in sorted(art.items()):
        if entry["class"] != "PaperSprite":
            continue
        native, = json.loads((folder / entry["files"][0]).read_bytes())["decoded"]
        texture = native["texture"]["package"]
        source = art[texture]
        with Image.open(folder / next(f for f in source["files"] if f.endswith(".png"))) as image:
            image = image.convert("RGBA")
            u0, v0, u1, v1 = native["uv_bounds"]
            rect = (max(0, int(np.floor(u0*image.width))), max(0, int(np.floor(v0*image.height))),
                    min(image.width, int(np.ceil(u1*image.width))), min(image.height, int(np.ceil(v1*image.height))))
            if rect[2] <= rect[0] or rect[3] <= rect[1]:
                raise ValueError(f"Degenerate sprite texture crop: {package}")
            crop = image.crop(rect)
            dimensions = character_page_size(package, crop.size)
            page, uv, _ = add_page(crop, dimensions)
            crop_uv = [rect[0]/image.width, rect[1]/image.height,
                       (rect[2]-rect[0])/image.width, (rect[3]-rect[1])/image.height]
        points = np.asarray(native["vertices_xyuv"], np.float64)
        packed = np.zeros(len(points), VERTEX)
        # Paper2D uses local Unreal X and Z for its baked two-dimensional axes.
        packed["position"] = np.column_stack((points[:, 0], points[:, 1], np.zeros(len(points))))*.01
        packed["uv"][:, 0] = uv[2]+((points[:, 2]-crop_uv[0])/crop_uv[2])*uv[0]
        packed["uv"][:, 1] = uv[3]+((points[:, 3]-crop_uv[1])/crop_uv[3])*uv[1]
        start = sum(len(v) for v in vertices)
        vertices.append(packed)
        sprite_index[package] = len(sprites)
        sprites.append((start, len(points), page, 0, *uv))
        add_clip(package, 0, [(len(sprites)-1, 1)], 0)
        coverage["sprites"][package] = {"sprite": len(sprites)-1, "clip": clip_index[package],
                                         "texture": texture, "source_uv": native["uv_bounds"],
                                         "pivot": native["pivot_from_geometry"], "vertices": len(points)}
        if dimensions != REGULAR:
            coverage["sprites"][package].update(source_crop=list(rect),
                packed_size=[round(uv[i]*dimensions[i]) for i in range(2)])

    for package, entry in sorted(art.items()):
        if entry["class"] != "PaperFlipbook":
            continue
        native, = json.loads((folder / entry["files"][0]).read_bytes())["decoded"]
        obj = props.object(package)
        values = props.inherited(obj)
        # UE PaperFlipbook's native class default is 15 fps (also retained by CUE4Parse).
        fps = float(values.get("FramesPerSecond", native.get("fps") or 15))
        if not fps.is_integer() or not 1 <= fps <= 120:
            raise ValueError(f"Unsupported original flipbook rate {fps}: {package}")
        sequence = []
        for frame in native["frames"]:
            sprite = frame["sprite"]["package"]
            if sprite not in sprite_index:
                raise ValueError(f"Missing original sprite {sprite}")
            sequence.append((sprite_index[sprite], frame["run"]))
        index = add_clip(package, 1, sequence, int(fps))
        coverage["flipbooks"][package] = {"clip": index, "id": identity(package), "fps": fps,
                                           "default_fps": "FramesPerSecond" not in values and not native.get("fps"),
                                           "keyframes": len(sequence), "duration": sum(r for _, r in sequence)/fps}

    for package, entry in sorted(art.items()):
        if entry["class"] != "Texture2DArray":
            continue
        sequence = []
        for filename in entry["files"]:
            if not filename.endswith(".png"):
                continue
            with Image.open(folder / filename) as image:
                page, uv, _ = add_page(image)
            sprite = len(sprites)
            sprites.append((0, 0, page, 1, *uv))
            sequence.append((sprite, 1))
        index = add_clip(package, 2, sequence, 0)
        coverage["arrays"][package] = {"clip": index, "id": identity(package), "slices": len(sequence),
                                        "timing": "No intrinsic array frame duration; caller uses source material/event frame index."}

    # Dynamic BP_Drink binds these original Texture2D icons at construction.
    # Reuse the bounded sprite page cache rather than creating another cache.
    drink_images = set()
    for package in props.packages:
        if "/MainGame/Drink/DA_Drink_" in package:
            drink_images.add(package_path(props.inherited(props.object(package)).get("Icon")))
    aura = "/Game/Bacchus/Art/Prop/Drink/Texture/T_BOTTLE_Aura"
    if aura in art:
        drink_images.add(aura)
    for package in sorted(drink_images - {""}):
        entry = art[package]
        with Image.open(folder / next(f for f in entry["files"] if f.endswith(".png"))) as image:
            page, uv, _ = add_page(image)
        sprite = len(sprites)
        sprites.append((0, 0, page, 1, *uv))
        index = add_clip(package, 2, [(sprite, 1)], 0)
        coverage["images"][package] = {"clip": index, "id": identity(package), "slices": 1,
                                        "use": "BP_Drink Icon texture parameter"}

    for sprite, dimensions, data in overflow:
        item = sprites[sprite]
        sprites[sprite] = (*item[:2], len(pages), *item[3:])
        pages.append(None)
        write_page(len(pages)-1, dimensions, data)
    for entry in coverage["sprites"].values():
        if "packed_size" in entry:
            entry["page"] = sprites[entry["sprite"]][2]

    for world, level in scene["worlds"].items():
        for item in level.get("sprite_components", []):
            values = item["properties"]
            source = package_path(values.get("SourceFlipbook") or values.get("SourceSprite"))
            flags = world_mask(world)
            owner = props.inherited(props.object(item.get("outer")))
            if item.get("visible", True) and not owner.get("bHidden", False): flags |= 1
            if values.get("bLooping", True): flags |= 8
            if values.get("bPlaying", True): flags |= 16
            if values.get("bReversePlayback", False): flags |= 32
            if item["name"] == "PaperFlipbook_Front" and "BP_BT0000" in str(item.get("outer")): flags |= 64
            if item["name"] == "PaperFlipbook_Back" and "BP_BT0000" in str(item.get("outer")): flags |= 128
            matrix = AXES @ np.asarray(item["matrix"]) @ AXES
            matrix[:3, 3] *= .01
            colour = values.get("SpriteColor", {})
            rgba = [float(colour.get(channel, 1.)) for channel in ("R", "G", "B", "A")]
            key = world+"."+str(item["export"])
            record = {"id": identity(key), "clip": clip_index.get(source, NONE), "flags": flags,
                      "initial_ms": max(0, round(values.get("AccumulatedTime", 0)*1000)),
                      "cached_frame": max(0, values.get("CachedFrameIndex", 0)),
                      "matrix": matrix.ravel().tolist(), "colour": rgba}
            components.append(record)
            coverage["components"][key] = {"index": len(components)-1, "id": record["id"], "name": item["name"],
                                            "source": source or None, "flags": flags}
    native_components = len(components)
    cups = add_spawned_cups(scene, props, clips, clip_index, components, coverage, out)
    vertex = np.concatenate(vertices) if vertices else np.empty(0, VERTEX)
    with (out / "sprites.bin").open("wb") as stream:
        stream.write(HEADER.pack(b"PGSPR001", len(sprites), len(clips), len(frames), len(components), len(pages), len(vertex), CACHE_PAGES))
        for item in sprites: stream.write(SPRITE.pack(*item))
        for item in clips: stream.write(CLIP.pack(item["id"].encode(), item["type"], item["first"], item["count"], item["units"], item["fps"]))
        for item in frames: stream.write(FRAME.pack(*item))
        for item in components:
            stream.write(COMPONENT.pack(item["id"].encode(), item["clip"], item["flags"], item["initial_ms"], item["cached_frame"],
                                        *item["matrix"], *item["colour"]))
        stream.write(vertex.tobytes())
    tables = len(sprites)*SPRITE.size+len(clips)*CLIP.size+len(frames)*FRAME.size+len(components)*COMPONENT.size+len(vertex)*VERTEX.itemsize
    pools = [{"size": [w, h], "slots": count,
              "pages": sum(p["size"] == [w, h] for p in pages)}
             for (w, h), count in CACHE_SLOTS.items()]
    cache_bytes = sum(2 * w * h * count for (w, h), count in CACHE_SLOTS.items())
    report = {"version": 1, "counts": {"paper_sprites": len(sprite_index), "flipbooks": len(coverage["flipbooks"]),
              "texture_arrays": len(coverage["arrays"]), "array_slices": sum(x["slices"] for x in coverage["arrays"].values()),
              "world_components": native_components, "spawned_cups": 3 if cups else 0,
              "total_components": len(components), "gpu_pages": len(pages), "vertices": len(vertex)},
              "resident_table_bytes": tables, "texture_cache_bytes": cache_bytes,
              "resident_data_upper_bound": tables+cache_bytes+32_768,
              "cache_pools": pools, "pages": pages, "coverage": coverage, "cups": cups,
              "notes": ["Actual baked sprite triangle geometry and pivots are preserved.",
                        "Fam uses up to 512px pages, Ghost uses 256px and other assets use 128px. Crops never upscale.",
                        "All nine arrays are indexed, including the intentionally empty source array."]}
    if report["resident_data_upper_bound"] > 1_500_000 + 4*1024*1024:
        raise ValueError("Sprite resident data exceeds the ordinary and character cache budget")
    (out / "sprite-catalog.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    print("Original sprites:", report["counts"], "resident budget", report["resident_data_upper_bound"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=ROOT / ".local/original-full")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    convert(args.assets, args.out or args.assets / "sprites")
