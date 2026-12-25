"""Resolve the cooked search rewards, collision boxes and overlay materials.

Spatial fields use scene_pack's (UE X, UE Z, UE Y) axes and metres. Each
point's axes[i] is a world unit vector for local extent[i]. Shader parameters
retain their source units and unclamped linear colour. No souls are assigned
here: the level links a reward to a mesh independently of the search save.
"""
import json
from pathlib import Path

import numpy as np

from original_properties import Properties, package_path
from original_scene import transform_matrix, vector


GAME = "/Game/Bacchus/Gameplay/"
MAIN = GAME + "MainGame/"
PRESET = GAME + "Search/Player/Ability/DT_TargetPreset_Interact"
AXES = [0, 2, 1]


def _metres(xyz):
    return (np.asarray(xyz, float)[AXES] * .01).tolist()


def _enum(value):
    return value.rsplit("::", 1)[-1]


def _trace(props, scene):
    preset = props.object(PRESET)["Properties"]
    tasks = [props.object(ref) for ref in preset["TargetingTaskSet"]["Tasks"]]
    by_type = {task["Type"]: task.get("Properties", {}) for task in tasks}
    trace = by_type["TargetingSelectionTask_Trace"]
    if _enum(trace["TraceType"]) != "Sphere":
        raise ValueError("Unsupported interaction trace shape")
    offset = np.array(vector(trace["DefaultSourceOffset"]))
    occlusion = by_type["BCS_TargetingFilterTask_Occluded"]
    player, = [actor for level in scene["worlds"].values()
               for actor in level.get("actors", []) if actor["type"] == "BP_Player_Search_C"]
    origin = np.asarray(player["matrix"])[:3, 3]
    eye = np.asarray(scene["camera_profiles"]["search"]["eye"])
    return dict(length=trace["DefaultTraceLength"]["Value"] * .01,
                radius=trace["DefaultSweptTraceRadius"]["Value"] * .01,
                source_offset=_metres(offset), eye_offset=_metres(origin + offset - eye),
                occlusion_eye_offset=_metres(origin + vector(occlusion["SourceOffset"]) - eye),
                channel=_enum(trace["TraceChannel"]), complex=trace["bComplexTrace"],
                ignore_source=trace["bIgnoreSourceActor"], tasks=list(by_type))


def _material(props, ref):
    # Material instances inherit via Parent, independently of UObject.Template.
    source = package_path(ref)
    chain = []
    while ref:
        obj = props.object(ref)
        if not obj or obj["Type"] == "Material":
            break
        if len(chain) >= 16:
            raise ValueError(f"Invalid outline material ancestry: {source}")
        fields = props.inherited(obj)
        chain.append(fields)
        ref = fields.get("Parent")
    scalars, vectors = {}, {}
    for fields in reversed(chain):
        for kind, params in (("Scalar", scalars), ("Vector", vectors)):
            for item in fields.get(kind + "ParameterValues", []):
                params[item["ParameterInfo"]["Name"]] = item["ParameterValue"]
    color = vectors["Color"]
    return dict(source=source, color=[color[k] for k in "RGBA"], srgb=color["Hex"],
                period=scalars.get("PulsePeriod", 0.), intensity=scalars.get("Intensity", 1.),
                scalars=scalars, vectors=vectors)


def _box(props, actor):
    fields = actor["properties"]
    obj = props.object(fields["Box"])
    box = props.inherited(obj)
    if obj["Type"] != "BoxComponent" or box["AttachParent"]["ObjectPath"] != fields["RootComponent"]["ObjectPath"]:
        raise ValueError(f"Unknown reward collision attachment: {actor['name']}")
    relative = transform_matrix(vector(box.get("RelativeLocation")),
                                vector(box.get("RelativeRotation"), rotation=True),
                                vector(box.get("RelativeScale3D"), default=[1.] * 3))
    root = np.asarray(actor["matrix"])
    world = root @ relative
    size = np.linalg.norm(world[:3, :3], axis=0)
    if np.any(size <= 0):
        raise ValueError(f"Degenerate reward collision scale: {actor['name']}")
    directions = (world[:3, :3] / size).T
    if not np.allclose(directions @ directions.T, np.eye(3), atol=1.e-6):
        raise ValueError(f"Non-orthogonal reward collision axes: {actor['name']}")
    # An unmodified UBoxComponent omits its native 32 cm half extent from
    # both the placed object and the Box_GEN_VARIABLE blueprint template.
    extent = _metres(size * vector(box.get("BoxExtent"), default=[32.] * 3))
    offset = fields.get("InteractFrontYawOffset", 0.)
    yaw = np.arctan2(root[1, 0], root[0, 0]) + np.deg2rad(offset)
    return dict(center=_metres(world[:3, 3]), extent=extent, radius=float(np.linalg.norm(extent)),
                axes=directions[AXES][:, AXES].tolist(), native_extent="BoxExtent" not in box,
                origin=_metres(root[:3, 3]), front=[float(np.cos(yaw)), 0., float(np.sin(yaw))],
                front_only=fields.get("bInteractOnlyFromFront", False), front_yaw_offset=offset)


def _rules(props):
    """Expose only serialized overrides. Missing native defaults stay absent."""
    main = props.object(MAIN + "DA_MainGameRule")["Properties"]
    levels = []
    for ref in main["GameLevelDatas"]:
        package = ref["AssetPathName"].split(".")[0]
        fields = props.object(package)["Properties"]
        overrides = {k: fields[k] for k in ("SoulDropCount", "UniqueSoulDrawRate", "SoulSpotCandidates")
                     if k in fields}
        levels.append(dict(source=package, rounds=fields["Rounds"], overrides=overrides))
    fixed = []
    for package in sorted(props.packages):
        if not package.startswith(MAIN + "Soul/DA_Soul_"):
            continue
        soul = props.object(package)["Properties"]
        if soul.get("FixedSpotCandidates"):
            fixed.append(dict(source=package, soul=soul["SoulID"],
                              spots=[_enum(s) for s in soul["FixedSpotCandidates"]],
                              guaranteed=soul.get("bGuaranteedWhenAvailable", False),
                              appear_on=_enum(soul.get("AppearOn", "")),
                              condition=soul.get("AppearCondition", {})))
    return dict(max_search_count=main["MaxSearchAvailableCount"],
                denominator=main["SearchAvailableCountDenominator"], levels=levels, fixed=fixed)


def outline_bindings(out, scene=None, instances=None):
    """Read local exports or bind directly to scene_pack's in-memory instances.

    Indices reference the flattened runtime table, including all split mesh
    sections. Only rewards with an actual OutlineActor are included. Their
    order follows the level exports regardless of batch order or LOD.
    """
    folder = Path(out)
    if (folder / "scene").is_dir():
        folder /= "scene"
    if scene is None:
        scene = json.loads((folder / "scene-catalog.json").read_bytes())
    if instances is None:
        instances = json.loads((folder / "runtime-report.json").read_bytes())["instances"]
    props = Properties(folder.parent / "properties")
    schema = json.loads((folder.parent / "PGSD.schema.json").read_bytes())
    ids = {name: i for i, name in schema["enums"]["EBCS_SearchModeInteractPointID"]}
    events = {}
    for package in props.packages:
        if package.startswith(MAIN + "InteractPoint/DA_InteractPoint_"):
            event = props.object(package)["Properties"]
            events[_enum(event["SpotID"])] = event
    runtime = {}
    for index, row in enumerate(instances):
        runtime.setdefault((row["world"], row["export"]), []).append(index)
    materials = {}
    points = []
    for world, level in sorted(scene["worlds"].items()):
        for actor in level.get("actors", []):
            if actor["type"] != "BP_InteractObjectReward_C":
                continue
            fields = actor["properties"]
            target = fields.get("OutlineActor")
            if not target:
                continue
            name = _enum(fields["InteractPointID"])
            event = events.get(name, {})
            mesh_world = package_path(target)
            components = [c["export"] for c in scene["worlds"][mesh_world]["instances"]
                          if (c.get("outer") or {}).get("ObjectPath") == target["ObjectPath"]]
            if not components or any((mesh_world, c) not in runtime for c in components):
                raise ValueError(f"{name}: missing outline mesh for {target['ObjectPath']}")
            indices = sorted(i for c in components for i in runtime[mesh_world, c])
            hint, focus = fields["HintOutlineMaterial"], fields["Outline Material"]
            for ref in (hint, focus):
                key = ref["ObjectPath"]
                if key not in materials:
                    materials[key] = _material(props, ref)
            hint, focus = materials[hint["ObjectPath"]], materials[focus["ObjectPath"]]
            gray = focus["source"].endswith("_Gray")
            mirror = focus["source"].endswith("_Mirror")
            points.append(dict(name=name, id=ids[name], world=world, export=actor["export"],
                               mesh_world=mesh_world, mesh_exports=components, instances=indices,
                               aura=bool(fields.get("System Template")),
                               hint_without_aura=fields.get("bShowHintOutlineWithoutAura", False),
                               can_lose=fields.get("bCanInteractWhenLose", False),
                               in_fam_room=fields.get("bInsideFamRoom", False),
                               enabled=event.get("bIsEnabled", True), appear_on=_enum(event.get("AppearOn", "")),
                               gray=gray, variant=1 if gray else 2 if mirror else 0,
                               hint=hint, focus=focus, **_box(props, actor)))
    if not points or len({point["id"] for point in points}) != len(points):
        raise ValueError("Missing or duplicate reward outline bindings")
    return dict(points=points, trace=_trace(props, scene), rules=_rules(props))
