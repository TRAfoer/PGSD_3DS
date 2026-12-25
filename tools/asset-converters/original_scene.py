"""Extract checked cooked UE5.8 static geometry and level component data.

This adapter deliberately validates the complete position/tangent/UV/index chain
and section ranges. Unsupported data is reported, never replaced with geometry.
Coordinates remain in the original Unreal centimetre coordinate system.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from zen_inventory import IoStore, require, indexed, names
from content_checks import bulk_table


class Reader:
    def __init__(self, data, position=0):
        self.data, self.pos = data, position

    def read(self, fmt):
        size = struct.calcsize("<" + fmt)
        require(self.pos + size <= len(self.data), "Truncated mesh buffer")
        value = struct.unpack_from("<" + fmt, self.data, self.pos)
        self.pos += size
        return value[0] if len(value) == 1 else value

    def array(self, dtype, count):
        dtype = np.dtype(dtype)
        size = dtype.itemsize * count
        require(0 <= count <= 8_000_000 and self.pos + size <= len(self.data), "Bad mesh array")
        result = np.frombuffer(self.data, dtype=dtype, count=count, offset=self.pos).copy()
        self.pos += size
        return result

    def bulk(self, dtype, count):
        require(self.read("II") == (np.dtype(dtype).itemsize, count), "Bulk count/stride mismatch")
        return self.array(dtype, count)


def buffers(data, position):
    """Parse the standard FPositionVertexBuffer + the following render buffers."""
    ar = Reader(data, position)
    stride, count = ar.read("II")
    require(stride == 12 and 2 <= count <= 1_000_000, "Position metadata")
    require(ar.read("II") == (12, count), "Position bulk metadata")
    vertices = ar.array("<f4", count * 3).reshape(count, 3)
    require(np.isfinite(vertices).all() and np.max(np.abs(vertices)) <= 1e8, "Invalid vertex positions")
    strip = ar.read("BB")
    texcoords, vertex_count, full_uv, high_tangent = ar.read("IIII")
    require(vertex_count == count and 1 <= texcoords <= 8 and full_uv in (0, 1) and
            high_tangent in (0, 1) and not strip[0] & 2, "Vertex metadata")
    tangent_stride, tangent_count = ar.read("II")
    require(tangent_stride == (16 if high_tangent else 8) and tangent_count == count, "Tangent metadata")
    tangent_data = ar.array("<i2" if high_tangent else "i1", count * 8).reshape(count, 8)
    normals = tangent_data[:, 4:7].astype(np.float32) / (32767 if high_tangent else 127)
    uv_stride, uv_count = ar.read("II")
    padded = count if uv_count == count * texcoords else count + texcoords % 2
    require(uv_stride == (8 if full_uv else 4) and uv_count == padded * texcoords, "UV metadata")
    uv = ar.array("<f4" if full_uv else "<f2", padded * texcoords * 2)
    uv = uv.reshape(padded, texcoords, 2)[:count].astype(np.float32)
    require(np.isfinite(uv).all(), "Invalid UV coordinates")
    color_strip = ar.read("BB")
    color_stride, color_count = ar.read("II")
    require(color_stride in (0, 4) and color_count in (0, count), "Color metadata")
    colors = None
    if color_count and not color_strip[0] & 2:
        require(ar.read("II") == (4, count), "Color bulk metadata")
        colors = ar.array("u1", count * 4).reshape(count, 4)[:, [2, 1, 0, 3]]
    is32, byte_stride, byte_count = ar.read("III")
    require(is32 in (0, 1) and byte_stride == 1 and 0 < byte_count <= 24_000_000,
            "Index buffer metadata")
    index_size = 4 if is32 else 2
    require(byte_count % (3 * index_size) == 0, "Index triangle alignment")
    indices = ar.array("<u4" if is32 else "<u2", byte_count // index_size).astype(np.uint32)
    require(indices.max() < count, "Index exceeds vertex count")
    return {"position": vertices, "normal": normals, "uv": uv, "color": colors,
            "indices": indices, "start": position, "end": ar.pos}


def inline_sections(data, position, mesh):
    # UE5.6+ LOD: section table; 7 doubles source bounds; max deviation;
    # cooked-out/inlined/RT booleans; render-buffer strip flags.
    end = position - (56 + 4 + 4 + 4 + 4 + 2)
    for count in range(1, 65):
        at = end - 40 * count - 4
        if at < 2 or struct.unpack_from("<I", data, at)[0] != count:
            continue
        if data[at-2] & 2:
            continue
        values = list(struct.iter_unpack("<10I", data[at+4:end]))
        if all(0 <= row[0] < 64 and row[1] % 3 == 0 and row[2] > 0 and
               row[1] + row[2]*3 <= len(mesh["indices"]) and
               row[3] <= row[4] < len(mesh["position"]) and all(v in (0, 1) for v in row[5:])
               for row in values):
            covered = sum(row[2] * 3 for row in values)
            if covered == len(mesh["indices"]):
                return [{"material": r[0], "first_index": r[1], "triangles": r[2],
                         "min_vertex": r[3], "max_vertex": r[4]} for r in values]
    raise ValueError("No matching inline LOD sections")


def find_lods(data, inline=True):
    result = []
    marker = struct.pack("<I", 12)
    at = 0
    while True:
        at = data.find(marker, at)
        if at < 0:
            break
        try:
            if struct.unpack_from("<I", data, at+8)[0] != 12:
                raise ValueError("Not a position chain")
            mesh = buffers(data, at)
            mesh["sections"] = inline_sections(data, at, mesh) if inline else []
            result.append(mesh)
            at = mesh["end"]
        except (ValueError, struct.error):
            at += 1
    return result


def section_tables(data):
    """Locate bounded standard UE5.8 section metadata, including streamed LODs."""
    result = []
    for at in range(len(data)-118):
        if data[at] != 5 or data[at+1] > 15:
            continue
        count, = struct.unpack_from("<I", data, at+2)
        end = at + 6 + 40*count
        if not 1 <= count <= 64 or end+72 > len(data):
            continue
        rows = list(struct.iter_unpack("<10I", data[at+6:end]))
        if not all(r[0] < 64 and r[1] % 3 == 0 and r[2] > 0 and r[3] <= r[4] < 1_000_000
                   and all(x in (0, 1) for x in r[5:]) for r in rows):
            continue
        bounds = struct.unpack_from("<7d", data, end)
        cooked, inline, rt = struct.unpack_from("<III", data, end+60)
        if not np.isfinite(bounds).all() or max(map(abs, bounds)) > 1e8 or (cooked, inline, rt) not in ((0, 0, 0), (0, 1, 0)):
            continue
        result.append([{"material": r[0], "first_index": r[1], "triangles": r[2],
                        "min_vertex": r[3], "max_vertex": r[4]} for r in rows])
    return result


def package_exports(chunk, info):
    header = struct.unpack_from("<15I", chunk)
    result = []
    for i, entry in enumerate(struct.iter_unpack("<QQIIQQQQQIB3x", chunk[header[8]:header[9]])):
        offset, size, idx, num, outer, cls, super_, template, public_hash, flags, filter_flags = entry
        result.append({"index": i, "name": indexed(info["names"], idx, num),
                       "class": info["exports"][i][1], "outer": outer,
                       "template_key": template, "public_hash": public_hash,
                       "data": chunk[info["header"]+offset:info["header"]+offset+size]})
    return result


def resolve_ref(chunk, info, value):
    if value == 0:
        return None
    if value > 0:
        i = value - 1
        return {"export": i, "name": info["exports"][i][0]} if i < len(info["exports"]) else None
    header = struct.unpack_from("<15I", chunk)
    offset = header[7] + (-value-1)*8
    if offset + 8 > header[8]:
        return None
    key, = struct.unpack_from("<Q", chunk, offset)
    if key >> 62 == 2:
        imported = (key >> 32) & 0x3fffffff
        if imported < len(info["imports"]):
            return {"package": info["imports"][imported]}
    return {"object_key": hex(key)}


def resolve_key(chunk, info, key):
    if key == 0xffffffffffffffff:
        return None
    if key >> 62 == 0:
        return {"package": info["name"], "export": key & 0xffffffff}
    if key >> 62 == 2:
        header = struct.unpack_from("<15I", chunk)
        imported, hash_index = (key >> 32) & 0x3fffffff, key & 0xffffffff
        if imported < len(info["imports"]) and header[6]+8*(hash_index+1) <= header[7]:
            public_hash, = struct.unpack_from("<Q", chunk, header[6]+8*hash_index)
            return {"package": info["imports"][imported], "public_hash": public_hash}
    return {"object_key": hex(key)}


def component_transform(export, chunk, info):
    props, offset = unversioned_header(export["data"])
    prop_map = {p["index"]: p["zero"] for p in props}
    data = export["data"]
    result = {"location": [0., 0., 0.], "rotation": [0., 0., 0.], "scale": [1., 1., 1.]}
    result["template"] = resolve_key(chunk, info, export["template_key"])
    kind = export["class"]
    if kind == "StaticMeshComponent":
        if 4 in prop_map:
            result["mesh"] = resolve_ref(chunk, info, 0 if prop_map[4] else struct.unpack_from("<i", data, offset)[0])
        if 46 in prop_map and not prop_map[46] and all(p["index"] in (4, 22, 46) for p in props if p["index"] <= 46):
            start = offset + (4 if 4 in prop_map and not prop_map[4] else 0) + (1 if 22 in prop_map and not prop_map[22] else 0)
            count, = struct.unpack_from("<I", data, start)
            if count <= 64:
                result["overrides"] = [resolve_ref(chunk, info, struct.unpack_from("<i", data, start+4+4*i)[0]) for i in range(count)]
        transform_fields = [(171, "location"), (172, "rotation"), (173, "scale")]
        if any(p["index"] > 173 and not p["zero"] for p in props):
            result["status"] = "pending_actor_component_schema"
            return result
        size = 24 * sum(index in prop_map and not prop_map[index] for index, _ in transform_fields)
        start = len(data) - 20 - size
        require(start >= offset and data[-20:] == bytes.fromhex("0000000000000000000000000100000000000000"), "Static component native suffix")
        for index, field in transform_fields:
            if index in prop_map:
                if prop_map[index]:
                    result[field] = [0., 0., 0.]
                else:
                    result[field] = list(struct.unpack_from("<3d", data, start))
                    start += 24
        result["status"] = "transform"
    elif kind in ("SceneComponent", "CameraComponent"):
        shift = 26 if kind == "CameraComponent" else 0
        cursor = offset
        for p in props:
            index = p["index"]-shift
            if index > 7:
                break
            if p["zero"]:
                continue
            if index == 1:
                result["attach_parent"] = resolve_ref(chunk, info, struct.unpack_from("<i", data, cursor)[0])
                cursor += 4
            elif index in (5, 6, 7):
                result[{5: "location", 6: "rotation", 7: "scale"}[index]] = list(struct.unpack_from("<3d", data, cursor))
                cursor += 24
            else:
                result["status"] = "pending_scene_component_schema"
                return result
        result["status"] = "transform"
    return result


def transform_matrix(location, rotation, scale):
    pitch, yaw, roll = np.radians(rotation)
    sp, sy, sr, cp, cy, cr = np.sin(pitch), np.sin(yaw), np.sin(roll), np.cos(pitch), np.cos(yaw), np.cos(roll)
    # Unreal FRotationMatrix column-vector equivalent, before changing axes.
    matrix = np.eye(4)
    matrix[:3, :3] = np.array([[cp*cy, sr*sp*cy-cr*sy, -(cr*sp*cy+sr*sy)],
                              [cp*sy, sr*sp*sy+cr*cy, cy*sr-cr*sp*sy],
                              [sp, -sr*cp, cr*cp]]) @ np.diag(scale)
    matrix[:3, 3] = location
    return matrix


class PropertyCatalog:
    """Read CUE4Parse objects, retaining template defaults and local overrides."""
    def __init__(self, metadata, folder):
        self.metadata, self.folder, self.cache = metadata, Path(folder), {}
        self.index = json.loads((self.folder / "index.json").read_bytes())
        self.by_file = {v["file"]: k for k, v in metadata.items()}

    def objects(self, package):
        if package not in self.cache:
            record = self.index.get(self.metadata.get(package, {}).get("file", ""), {})
            self.cache[package] = json.loads((self.folder / record["file"]).read_bytes()) if "file" in record else []
        return self.cache[package]

    def object(self, reference):
        if not isinstance(reference, dict) or "ObjectPath" not in reference:
            return None, None, None
        path, ordinal = reference["ObjectPath"].rsplit(".", 1)
        if not ordinal.isdecimal():
            return path, None, None
        objects = self.objects(path)
        i = int(ordinal)
        return path, i, objects[i] if i < len(objects) else None

    def properties(self, package, index, seen=None):
        seen = set() if seen is None else seen
        key = (package, index)
        if key in seen:
            raise ValueError("Cyclic object template")
        seen.add(key)
        objects = self.objects(package)
        if index >= len(objects):
            return {}
        obj = objects[index]
        defaults = {}
        parent, ordinal, template = self.object(obj.get("Template"))
        if template and ordinal is not None:
            defaults.update(self.properties(parent, ordinal, seen))
        defaults.update(obj.get("Properties", {}))
        return defaults


def vector(value, rotation=False, default=None):
    keys = ("Pitch", "Yaw", "Roll") if rotation else ("X", "Y", "Z")
    return [float(value[k]) for k in keys] if isinstance(value, dict) and all(k in value for k in keys) else (default or [0., 0., 0.])


def property_scene(metadata, folder):
    catalog = PropertyCatalog(metadata, folder)
    worlds, material_objects, referenced_meshes = {}, {}, set()
    for package, entry in metadata.items():
        if not package.startswith("/Game/Bacchus/") or entry["class"] != "World":
            continue
        objects = catalog.objects(package)
        instances, cameras, actors, sprites, transform_cache = [], [], [], [], {}

        def absolute(index, seen=None):
            if index in transform_cache:
                return transform_cache[index]
            seen = set() if seen is None else seen
            require(index not in seen, "Cyclic component attachment")
            seen.add(index)
            props = catalog.properties(package, index)
            location = vector(props.get("RelativeLocation"))
            rotation = vector(props.get("RelativeRotation"), rotation=True)
            scale = vector(props.get("RelativeScale3D"), default=[1., 1., 1.])
            matrix = transform_matrix(location, rotation, scale)
            parent_package, parent_index, parent = catalog.object(props.get("AttachParent"))
            if parent_package == package and parent is not None and parent_index is not None:
                matrix = absolute(parent_index, seen) @ matrix
                if props.get("bAbsoluteLocation"):
                    matrix[:3, 3] = location
            transform_cache[index] = matrix
            return matrix

        for index, obj in enumerate(objects):
            if obj.get("Type") == "ParseError":
                continue
            props = catalog.properties(package, index)
            if "RootComponent" in props:
                root_package, root_index, root_component = catalog.object(props["RootComponent"])
                actor = {"export": index, "type": obj.get("Type"), "name": obj.get("ActorLabel", obj.get("Name")),
                         "properties": props}
                if root_package == package and root_component is not None and root_index is not None:
                    actor["matrix"] = absolute(root_index).tolist()
                actors.append(actor)
            if "StaticMesh" in props:
                mesh, _, _ = catalog.object(props["StaticMesh"])
                if mesh is None:
                    continue
                referenced_meshes.add(mesh)
                material_refs = []
                for ref in props.get("OverrideMaterials", []):
                    p, ordinal, material = catalog.object(ref)
                    if material is not None and ordinal is not None:
                        identity = f"{p}.{ordinal}"
                        material_objects[identity] = {"type": material.get("Type"), "name": material.get("Name"),
                                                       "properties": catalog.properties(p, ordinal)}
                        material_refs.append(identity)
                    else:
                        material_refs.append(None)
                instances.append({"export": index, "name": obj.get("Name"), "outer": obj.get("Outer"),
                                  "mesh": mesh, "source_world": package,
                                  "matrix": absolute(index).tolist(), "materials": material_refs,
                                  "location": vector(props.get("RelativeLocation")),
                                  "rotation": vector(props.get("RelativeRotation"), rotation=True),
                                  "scale": vector(props.get("RelativeScale3D"), default=[1., 1., 1.]),
                                  "visible": props.get("bVisible", True) and not props.get("bHiddenInGame", False) and props.get("bRenderInMainPass", True),
                                  "render_in_main_pass": props.get("bRenderInMainPass", True),
                                  "attach_parent": props.get("AttachParent")})
                actor_package, actor_index, actor = catalog.object(obj.get("Outer"))
                if actor is not None and actor_index is not None:
                    actor_props = catalog.properties(actor_package, actor_index)
                    instances[-1]["actor_name"] = actor.get("ActorLabel", actor.get("Name"))
                    instances[-1]["actor_type"] = actor.get("Type")
                    instances[-1]["actor_properties"] = actor_props
                    texture_package, _, _ = catalog.object(actor_props.get("Texture"))
                    if texture_package:
                        instances[-1]["texture_override"] = texture_package
            if obj.get("Type") in ("CameraComponent", "CineCameraComponent", "GameplayCameraComponent"):
                cameras.append({"export": index, "name": obj.get("Name"), "outer": obj.get("Outer"),
                                "type": obj.get("Type"), "matrix": absolute(index).tolist(), "properties": props})
            if obj.get("Type") in ("PaperFlipbookComponent", "PaperSpriteComponent"):
                sprites.append({"export": index, "name": obj.get("Name"), "type": obj.get("Type"),
                                "matrix": absolute(index).tolist(), "properties": props,
                                "visible": props.get("bVisible", True) and not props.get("bHiddenInGame", False),
                                "source_world": package, "outer": obj.get("Outer")})
        worlds[package] = {"instances": instances, "cameras": cameras, "actors": actors, "sprite_components": sprites}
    # Include persistent and base material objects referenced by the original meshes.
    for package, entry in metadata.items():
        if entry["class"].startswith("Material"):
            for index, obj in enumerate(catalog.objects(package)):
                if obj.get("Type", "").startswith("Material"):
                    material_objects[f"{package}.{index}"] = {"type": obj.get("Type"), "name": obj.get("Name"),
                                                               "properties": catalog.properties(package, index)}
    return worlds, material_objects, referenced_meshes


def camera_profiles(metadata, folder, worlds):
    catalog = PropertyCatalog(metadata, folder)
    base = "/Game/Bacchus/Gameplay/Camera/"
    rig = catalog.objects(base+"CR_FirstPerson_MainGame")

    def parameter(value, rotation=False):
        variable = value.get("Variable") if isinstance(value, dict) else None
        if variable:
            p, i, obj = catalog.object(variable)
            default = catalog.properties(p, i).get("DefaultValue") if obj is not None else None
            return vector(default, rotation=rotation) if isinstance(default, dict) else default
        return vector(value.get("Value"), rotation=rotation) if isinstance(value, dict) else [0., 0., 0.]

    fov_node = next(o for o in rig if o["Type"] == "FieldOfViewCameraNode")
    fov_ref = fov_node["Properties"]["FieldOfView"]["Variable"]
    fov_package, fov_index, _ = catalog.object(fov_ref)
    fov = float(catalog.properties(fov_package, fov_index)["DefaultValue"])
    literal_offsets = [vector(o.get("Properties", {}).get("TranslationOffset", {}).get("Value"))
                       for o in rig if o["Type"] == "OffsetCameraNode" and
                       o.get("Properties", {}).get("OffsetSpace") == "ECameraNodeSpace::World"]
    gameplay = worlds["/Game/Bacchus/Maps/Sandbox/MainGame/LV_Sandbox_MainGame_GamePlay"]
    pawn = next(a for a in gameplay["actors"] if a["type"] == "BP_Drinker_Player_C")
    pawn_matrix = np.asarray(pawn["matrix"])
    forward = pawn_matrix[:3, 0]
    profiles = {}
    for mode, name in (("match", "CR_FirstPerson_MainGame_Far"), ("match_near", "CR_FirstPerson_MainGame_Near")):
        objects = catalog.objects(base+name)
        node = next(o for o in objects if o["Type"] == "CameraRigCameraNode")
        params = node["Properties"]["CameraRigReference"]["Parameters"]
        values = params.get("Values")
        require(values is not None and not params.get("ValueDecodeError"), "Camera property-bag values need CueDump patch")
        translation = parameter(values.get("TranslationOffset", {}))
        rotation = parameter(values.get("RotationOffset", {}), rotation=True)
        require(np.allclose(rotation, 0), "Nonzero default camera rotation needs composition")
        eye = pawn_matrix[:3, 3] + np.sum(literal_offsets, axis=0) + translation
        profiles[mode] = {"eye": eye.tolist(), "target": (eye+forward*200).tolist(),
                          "fov_horizontal": fov, "source_refs": [base+name, base+"CR_FirstPerson_MainGame", fov_ref,
                           pawn["properties"]["RootComponent"], values["TranslationOffset"].get("Variable")],
                          "note": "Rest pose from shipped pawn, world-space rig offsets and default camera variables."}
    search_rig = catalog.objects(base+"CR_FirstPerson_Search")
    search_fov = next(o for o in search_rig if o["Type"] == "FieldOfViewCameraNode")["Properties"]["FieldOfView"]
    fov_p, fov_i, _ = catalog.object(search_fov["Variable"])
    search_actor = next(a for a in gameplay["actors"] if a["type"] == "BP_Player_Search_C")
    camera_ref = search_actor["properties"]["GameplayCamera"]
    cam_p, cam_i, cam_obj = catalog.object(camera_ref)
    camera = next(c for c in gameplay["cameras"] if c["export"] == cam_i)
    boom = next(o for o in search_rig if o["Type"] == "BoomArmCameraNode")["Properties"]["BoomOffset"]
    rotation_param = next(o for o in search_rig if o["Type"] == "SetRotationCameraNode")["Properties"]["Rotation"]
    rotation = parameter(rotation_param, rotation=True)
    # The default boom offset lies on +Z, so it is unchanged by pawn yaw.
    eye = np.asarray(camera["matrix"])[:3, 3] + parameter(boom)
    direction = transform_matrix([0., 0., 0.], rotation, [1., 1., 1.])[:3, 0]
    profiles["search"] = {"eye": eye.tolist(), "target": (eye+direction*200).tolist(),
                          "fov_horizontal": float(catalog.properties(fov_p, fov_i)["DefaultValue"]),
                          "source_refs": [base+"CR_FirstPerson_Search", camera_ref, boom.get("Variable"), rotation_param.get("Variable")],
                          "note": "Rest pose from shipped search camera component, default boom and world-space rotation."}
    return profiles


def material_slots(data, chunk, info, needed):
    # Standard cooked FStaticMaterial: package index, FName, UV channel data
    # (2 bools + 4 floats), overlay material index = 40 bytes in this build.
    candidates = []
    for at in range(max(0, len(data)-8192), len(data)-4):
        count, = struct.unpack_from("<I", data, at)
        if not needed <= count <= 64 or at + 4 + 40*count != len(data):
            continue
        slots = []
        for i in range(count):
            row = at+4+i*40
            ref, idx, num = struct.unpack_from("<iII", data, row)
            resolved = resolve_ref(chunk, info, ref)
            if (ref != 0 and (not resolved or "package" not in resolved)) or idx >= len(info["names"]):
                break
            slots.append({"slot": indexed(info["names"], idx, num), **(resolved or {"package": None})})
        if len(slots) == count:
            candidates.append(slots)
    return candidates[0] if len(candidates) == 1 else []


def unversioned_header(data):
    ar = Reader(data)
    fragments = []
    while True:
        word = ar.read("H")
        fragments.append((word & 127, word >> 9, bool(word & 128)))
        require(len(fragments) <= 256, "Unterminated unversioned header")
        if word & 256:
            break
    bits = sum(count for _, count, zeros in fragments if zeros)
    byte_count = 1 if bits <= 8 else 2 if bits <= 16 else ((bits+31)//32)*4
    zero = int.from_bytes(data[ar.pos:ar.pos+byte_count], "little") if bits else 0
    ar.pos += byte_count if bits else 0
    properties, index, mask_index = [], 0, 0
    for skip, count, zeros in fragments:
        index += skip
        for i in range(count):
            is_zero = bool((zero >> mask_index) & 1) if zeros else False
            properties.append({"index": index+i, "zero": is_zero})
            mask_index += int(zeros)
        index += count
    return properties, ar.pos


def convert(game, out):
    game, out = Path(game).resolve(), Path(out).resolve()
    info = json.loads((ROOT / ".local/zen/packages.json").read_bytes())
    toc = game / game.name / "Content/Paks" / (game.name + "-Windows.utoc")
    store = IoStore(toc)
    bulk = {p.rsplit(".", 1)[0]: i for i, p in store.paths.items() if store.chunks[i][2][-1] == 2}
    meshes = {k: v for k, v in info.items() if k.startswith("/Game/Bacchus/") and v["class"] == "StaticMesh"}
    worlds = {k: v for k, v in info.items() if k.startswith("/Game/Bacchus/") and v["class"] == "World"}
    out.mkdir(parents=True, exist_ok=True)
    report = {"adapter": "UE5.8-checked-render-buffer-chain-1", "meshes": {}, "worlds": {},
              "coordinate_system": "Unreal centimetres, X forward, Y right, Z up"}
    properties = ROOT / ".local/original-full/properties"
    registry_file = ROOT / ".local/pak/registry.tsv"
    registry = {}
    if registry_file.is_file():
        with registry_file.open(encoding="utf8", newline="") as table:
            registry = {r["package"]: json.loads(r["tags"]) for r in csv.DictReader(table, delimiter="\t") if r["cls"] == "StaticMesh"}
    if (properties / "index.json").is_file():
        decoded_worlds, materials, dependencies = property_scene(info, properties)
        report["materials"] = materials
        report["camera_profiles"] = camera_profiles(info, properties, decoded_worlds)
        for path in dependencies:
            if path in info and info[path]["class"] == "StaticMesh":
                meshes[path] = info[path]
    else:
        decoded_worlds = {}
    with store.ucas.open("rb") as stream:
        for path, entry in meshes.items():
            require(store.chunks[entry["index"]][3].hex() == entry["hash"], "Stale scene survey")
            chunk = store.read(stream, entry["index"])
            native, = (x for x in package_exports(chunk, entry) if x["class"] == "StaticMesh")
            lods = find_lods(native["data"])
            if entry["bulk"]:
                payload = store.read(stream, bulk[entry["file"].rsplit(".", 1)[0]])
                tables = section_tables(native["data"])
                for external in find_lods(payload, inline=False):
                    matching = [t for t in tables if sum(s["triangles"]*3 for s in t) == len(external["indices"])
                                and max(s["max_vertex"] for s in t) < len(external["position"])]
                    if len(matching) == 1:
                        external["sections"] = matching[0]
                        external["external"] = True
                        lods.append(external)
            lods.sort(key=lambda x: len(x["indices"]), reverse=True)
            item = {"package_sha256": hashlib.sha256(chunk).hexdigest(), "lods": []}
            if path in registry:
                item["registry"] = {k: registry[path].get(k) for k in ("LODs", "MinLOD", "Triangles", "Vertices", "NaniteEnabled")}
            for i, lod in enumerate(lods):
                identity = hashlib.sha1(path.encode()).hexdigest()[:16]
                filename = f"{identity}_lod{i}.npz"
                np.savez(out / filename, position=lod["position"], normal=lod["normal"], uv=lod["uv"],
                         indices=lod["indices"], color=lod["color"] if lod["color"] is not None else np.empty((0, 4), np.uint8))
                item["lods"].append({"file": filename, "vertices": len(lod["position"]),
                                     "triangles": len(lod["indices"])//3, "sections": lod["sections"]})
            needed = max((s["material"]+1 for lod in lods for s in lod["sections"]), default=1)
            item["materials"] = material_slots(native["data"], chunk, entry, needed)
            item["status"] = "geometry" if lods else "unsupported_render_layout"
            item["material_status"] = "resolved" if item["materials"] else "unresolved"
            item["material_candidates"] = [p for p in entry["imports"] if info.get(p, {}).get("class", "").startswith("Material")]
            report["meshes"][path] = item
            print(path.rsplit("/", 1)[-1], [(l["vertices"], l["triangles"]) for l in item["lods"]], item["material_status"], flush=True)
        for path, entry in worlds.items():
            chunk = store.read(stream, entry["index"])
            exports = package_exports(chunk, entry)
            components = []
            for e in exports:
                if e["class"] in ("StaticMeshComponent", "SceneComponent", "CameraComponent", "CineCameraComponent"):
                    props, offset = unversioned_header(e["data"])
                    components.append({"export": e["index"], "name": e["name"], "class": e["class"],
                                       "outer": e["outer"], "properties": props, "payload_offset": offset,
                                       "payload_hex": e["data"][offset:].hex()})
            report["worlds"][path] = {"components": components, "package_sha256": hashlib.sha256(chunk).hexdigest(),
                                      "status": "indexed_properties_pending_schema"}
            if path in decoded_worlds:
                report["worlds"][path].update(decoded_worlds[path])
                report["worlds"][path]["status"] = "decoded_component_properties"
    report["counts"] = {"mesh_packages": len(meshes), "geometry_packages": sum(x["status"] == "geometry" for x in report["meshes"].values()),
                         "world_packages": len(worlds), "materials_resolved": sum(bool(x["materials"]) for x in report["meshes"].values())}
    report["counts"]["instances"] = sum(len(w.get("instances", [])) for w in report["worlds"].values())
    (out / "scene-catalog.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    print(report["counts"], flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-full/scene")
    args = parser.parse_args()
    convert(args.game, args.out)


if __name__ == "__main__":
    main()
