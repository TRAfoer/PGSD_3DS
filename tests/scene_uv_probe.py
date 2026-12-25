"""Exercise scene UV packing and Azahar's emulated GPU sampler with a synthetic plane.

Run python -B tests/scene_uv_probe.py after building the full PGSD_Test.3dsx.
Add --legacy to exercise PGSCN004 with just the base RGBA4 level.
Use --billboard to view a search actor from its side and behind.
Use --vertex-light to check independent lighting on three copies of one mesh.
An isolated asset tree contains only the generated scene. Azahar retains each
run's screenshots in its own unique checks directory.
"""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

import numpy as np
from PIL import Image, ImageDraw

from azahar import PROFILE_DIR, require

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "build/full/checks"
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
import scene_pack
from scene_lighting import SIZE,tile_rgb8

RED, GREEN, BLUE, YELLOW, WHITE = (
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 255, 255))
FRAMES = (30, 70)


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf8")


def pack_plane(assets,billboard=False):
    scene, props = assets / "scene", assets / "properties"
    scene.mkdir()
    props.mkdir()
    image = Image.new("RGB", (64, 64), RED)
    draw = ImageDraw.Draw(image)
    draw.rectangle((32, 0, 63, 31), fill=GREEN)
    draw.rectangle((0, 32, 31, 63), fill=BLUE)
    draw.rectangle((32, 32, 63, 63), fill=YELLOW)
    # An inset L with a left stem and bottom foot detects rotations and shifts.
    draw.rectangle((18, 17, 22, 28), fill=WHITE)
    draw.rectangle((18, 24, 28, 28), fill=WHITE)
    image.save(assets / "probe.png")
    write_json(assets / "catalog.json", {"assets": {
        "/Game/Colours": {"class": "Texture2D", "files": ["probe.png"]}}})
    write_json(props / "index.json", {"Probe/Content/Check.uasset": {
        "status": "complete", "file": "material.json"}})
    write_json(props / "material.json", [{"Name": "Check", "Type": "Material",
        "Properties": {"TwoSided": True}, "ReferencedTextures": [{"ObjectPath": "/Game/Colours.0"}]}])

    # 90-degree horizontal FOV, plane 100 cm ahead. Its corners land exactly
    # at the 400x225 viewport edges. UE uses X right, Z up and V down here.
    camera = {"eye": [0, 0, 1000], "target": [0, -100, 1000], "fov_horizontal": 90}
    np.savez(scene / "plane.npz",
             position=[[x, -100, 1000 + z] for z in (56.25, -56.25) for x in (-100, 100)],
             uv=[[u, v] for v in (0, 2) for u in (0, 2)],
             normal=[[0, 1, 0]] * 4, color=np.full((4, 4), 255, np.uint8),
             indices=[0, 2, 1, 1, 2, 3])
    lod = {"file": "plane.npz", "sections": [{"first_index": 0, "triangles": 2, "material": 0}]}
    mesh = {"lods": [lod], "materials": [{"package": "/Game/Check.0"}]}
    instance = {"export": 1, "mesh": "plane", "matrix": np.eye(4).tolist()}
    world="/Game/LV_Sandbox_MainGame"
    if billboard:
        # Put the geometry in actor space. A fixed plane would disappear
        # at the first camera and present a mirror image at the second.
        world="/Game/LV_Sandbox_SearchMode_Fam"
        instance.update(actor_type="BP_LookPlayerCamera_C",mesh="/Engine/BasicShapes/Plane")
        transform=np.eye(4)
        transform[:3,3]=camera["target"]
        instance["matrix"]=transform.tolist()
        with np.load(scene/"plane.npz") as arrays:
            local=dict(arrays)
        local["position"]-=transform[:3,3]
        np.savez(scene/"plane.npz",**local)
        camera["eye"]=[100,-100,1000]
    write_json(scene / "scene-catalog.json", {
        "camera_profiles": {"match": camera, "search": camera},
        "worlds": {world: {"instances": [instance]}},
        "meshes": {instance["mesh"]: mesh}})
    report = scene_pack.convert(assets)
    if billboard: require(report["instances"][0]["flags"]==20,"Missing yaw billboard flag or wrong visibility")
    require(report["batches"][0]["material"] & 0x08000000, "Probe must be a double-sided plane")
    require(report["textures"][0]["source"] == "/Game/Colours", "Synthetic albedo was not packed")
    return scene / "texture" / (report["textures"][0]["id"] + ".pgt")


def verify(image):
    # Positions are specified independently of the packed vertices and pixels.
    # Avoid the top/bottom HUD and the narrow decorative frame at the edges.
    checks = [(0.20, 0.36, RED), (0.78, 0.36, GREEN), (0.20, 0.66, BLUE),
              (0.78, 0.66, YELLOW), (0.32, 0.33, WHITE), (0.41, 0.41, WHITE),
              (0.41, 0.33, RED)]
    errors = []
    for row in range(2):
        for col in range(2):
            for u, v, expected in checks:
                x, y = round(200 * (col + u)), round(7.5 + 112.5 * (row + v))
                sample = np.asarray(image.crop((x-1, y-1, x+2, y+2)))
                actual = np.median(sample, axis=(0, 1)).astype(int).tolist()
                if any(abs(a-b) > 35 for a, b in zip(actual, expected)):
                    errors.append(f"({x},{y}) expected {expected}, got {actual}")
    require(not errors, "GPU UV mismatch\n" + "\n".join(errors))


def add_light_probe(assets,texture):
    """Replace the albedo with white, put all four colours in UV1 instead."""
    scene=assets/"scene"
    packet=scene/"scene.bin"
    raw=packet.read_bytes()
    mesh=next((scene/"mesh").glob("*.p3m"))
    verts=bytearray(mesh.read_bytes())
    for i in range(4):
        struct.pack_into("<hh",verts,8+24*i+20,32767*(i%2),32767*(i//2))
    mesh.write_bytes(verts)
    texture.write_bytes(texture.read_bytes()[:8]+b"\xff"*(texture.stat().st_size-8))
    atlas=np.empty((SIZE,SIZE,3),np.uint8)
    for y in range(2):
        for x in range(2):
            atlas[y*256:y*256+256,x*256:x*256+256]=np.minimum((RED,GREEN,BLUE,YELLOW)[2*y+x],127)
    payload=struct.pack("<I",1)+2*tile_rgb8(atlas)
    tail=struct.pack("<8s4I2f",b"PGLIT001",1,SIZE,0,zlib.crc32(payload),0,0)
    packet.write_bytes(b"PGSCN006"+raw[8:]+tail+payload)


def verify_light(image):
    for x,y,expected in [(90,66,RED),(310,66,GREEN),(90,170,BLUE),(310,170,YELLOW)]:
        actual=np.asarray(image.convert("RGB"))[y,x]
        require(np.max(np.abs(actual-np.asarray(expected)))<12,f"Atlas quadrant {(x,y)} expected {expected}, got {actual}")


def add_vertex_probe(assets):
    """Two lit draws share the mesh with an unlit, masked material alias."""
    scene = assets / "scene"
    packet = scene / "scene.bin"
    raw = packet.read_bytes()
    header = struct.Struct("<8s4I20f")
    batch = struct.Struct("<24sIII4f")
    draw = struct.Struct("<III16f")
    magic, nm, ni, nt, nw, *camera = header.unpack_from(raw)
    require((magic, nm, ni, nt, nw) == (b"PGSCN005", 1, 1, 1, 1), "Unexpected plane layout")
    ident, nv, ne, material, *bounds = batch.unpack_from(raw, header.size)
    require((nv, ne) == (4, 6), "Expected four shared vertices")
    start = header.size + batch.size
    _, flags, world, *matrix = draw.unpack_from(raw, start)
    # Each projected plane is 120 px wide. Keep the two UV repeats in
    # each direction to catch errors in the stride or UV attribute order.
    meshes = raw[header.size:start] + batch.pack(ident, nv, ne, material | 0x10000000, *bounds)
    draws = bytearray()
    for index, centre in ((0, 70), (1, 200), (0, 330)):
        matrix[0], matrix[3] = 120 / 400, (centre - 200) / 200
        draws.extend(draw.pack(index, flags, world, *matrix))

    # Order is TL, TR, BL, BR. The middle plane must retain its own
    # non-white RGBA bytes even when both neighbours use baked lighting.
    mesh = next((scene / "mesh").glob("*.p3m"))
    vertices = bytearray(mesh.read_bytes())
    left, right = bytearray(), bytearray()
    for i in range(4):
        x, y = i % 2, i // 2
        struct.pack_into("4B", vertices, 8 + 24*i + 20, 40 + 160*x, 200 - 160*y, 240, 255)
        left.extend((120, 20 + 80*x, 20 + 80*y, 255))
        right.extend((100 - 80*y, 120, 100 - 80*x, 255))
    mesh.write_bytes(vertices)
    # The search rig is active. Swap colours in the unused match rig
    # so that accidentally using the wrong half will also fail.
    payload = struct.pack("<3I", 2, 0, 2) + bytes(2*SIZE*SIZE*3) + left + right + right + left
    lights = struct.pack("<8s4I2f", b"PGLIT001", 3, SIZE, 8, zlib.crc32(payload), 0, 0)
    packet.write_bytes(header.pack(b"PGSCN006", 2, 3, nt, nw, *camera) + meshes + draws +
                       raw[start+draw.size:] + lights + payload)


def verify_vertex_light(image):
    rgb = np.asarray(image.convert("RGB"))
    for column, origin in enumerate((10, 140, 270)):
        for row in range(2):
            for tile in range(2):
                for u, v, mask in ((.2,.3,RED), (.8,.3,GREEN), (.2,.7,BLUE), (.8,.7,YELLOW)):
                    x, y = (tile+u)/2, (row+v)/2
                    px, py = round(origin+120*x), round(7.5+225*y)
                    # Expected interpolated RGB after the lit material's 2x gain.
                    colour = ((240, 40+160*x, 40+160*y), (40+160*x, 200-160*y, 240),
                              (200-160*y, 240, 200-160*x))[column]
                    expected = np.asarray(mask)*colour/255
                    actual = np.median(rgb[py-1:py+2, px-1:px+2], axis=(0, 1))
                    require(np.max(np.abs(actual-expected)) < 15,
                            f"Instance {column} at {(px,py)} expected {expected}, got {actual}")


def fog_plane(assets):
    # A nearly black vertical receiver at 4 m. Hold depth fixed so that
    # fog must vary with surface altitude, independently of UV1 and UV0.
    scene=assets/"scene"
    packet=scene/"scene.bin"
    data=bytearray(packet.read_bytes())
    struct.pack_into("<6f",data,24+7*4,0,1.84,0,0,1.84,-4)
    packet.write_bytes(data)
    mesh=next((scene/"mesh").glob("*.p3m"))
    verts=bytearray(mesh.read_bytes())
    for i in range(4):
        struct.pack_into("<3f",verts,8+24*i,4 if i%2 else -4,1.84+(2.25 if i<2 else -2.25),-4)
    mesh.write_bytes(verts)
    texture=next((scene/"texture").glob("*.pgt"))
    texture.write_bytes(texture.read_bytes()[:8]+b"\x0f\x00"*((texture.stat().st_size-8)//2))


def verify_fog(image):
    profile=np.asarray(image.convert("RGB"),float)[:,90:310,:].mean(axis=(1,2))
    require(profile[55]<5 and profile[198]>profile[120]+12 and profile[215]>profile[198],
            f"Unexpected fog profile {profile[[55,120,198,215]]}")


def run(app, assets, check=verify, instances=1):
    command = [sys.executable, "-B", str(ROOT / "tests/azahar.py"), "--app", str(app),
               "--assets", str(assets), "--shots", ",".join(map(str, FRAMES)), "--no-dsp",
               "--expect-black-bottom"]
    result = subprocess.run(command, cwd=ROOT, env=dict(os.environ, PGSD_FULL="1"),
                            stdout=subprocess.PIPE, text=True, timeout=210)
    print(result.stdout, end="", flush=True)
    folder = next((Path(line.removeprefix("Run folder ")) for line in result.stdout.splitlines()
                   if line.startswith("Run folder ")), None)
    if folder and folder.parent == CHECKS:
        # Remove only this run's private SD junction before its target expires.
        link = folder / PROFILE_DIR / "assets"
        if link.resolve() == assets.resolve():
            link.rmdir()
    result.check_returncode()
    require(folder, "Azahar did not report its capture directory")
    report = json.loads((folder / "report.json").read_bytes())
    require(any(f"original scene=1 instances={instances} " in line for line in report["events"]),
            "The private test scene was not loaded")
    for frame in FRAMES:
        with Image.open(folder / f"frame_{frame:05d}_top.png") as image:
            check(image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=CHECKS / "PGSD_Test.3dsx")
    parser.add_argument("--legacy", action="store_true", help="Exercise the PGSCN004 base texture path")
    parser.add_argument("--lighting", action="store_true", help="Exercise PGSCN006 lightmap UVs, channels and scale")
    parser.add_argument("--vertex-light", action="store_true", help="Check baked and unlit mesh aliases")
    parser.add_argument("--billboard",action="store_true",help="Verify search yaw and handedness on the GPU")
    args = parser.parse_args()
    if sum((args.lighting,args.vertex_light,args.legacy,args.billboard))>1: parser.error("Choose one scene format")
    with tempfile.TemporaryDirectory(prefix="scene_uv_", dir=CHECKS) as temporary:
        assets = Path(temporary)
        texture = pack_plane(assets,args.billboard)
        packet = assets / "scene/scene.bin"
        magic = packet.read_bytes()[:8]
        require(magic in (b"PGSCN004", b"PGSCN005"), f"Unsupported scene layout {magic!r}")
        raw = texture.read_bytes()
        width, height = struct.unpack_from("<II", raw)
        require((width, height) == (64, 64), "Unexpected probe texture dimensions")
        levels = (64, 32, 16, 8) if magic == b"PGSCN005" else (64,)
        require(len(raw) == 8 + sum(2 * side**2 for side in levels), "Invalid RGBA4 mip chain")
        if args.billboard:
            run(args.app.resolve(strict=True),assets)
            data=bytearray(packet.read_bytes())
            struct.pack_into("<3f",data,struct.calcsize("<8s4I7f"),0,10,-2)
            packet.write_bytes(data)
            run(args.app.resolve(strict=True),assets)
            print("PASS: search billboard faces camera from side and rear, with upright asymmetric details")
            return
        if args.vertex_light:
            add_vertex_probe(assets)
            run(args.app.resolve(strict=True), assets, verify_vertex_light, instances=3)
            print("PASS: three shared-mesh draws, two independent colour ramps, original RGBA and oriented UVs")
            return
        if args.lighting:
            add_light_probe(assets,texture)
            run(args.app.resolve(strict=True),assets,verify_light)
            print("PASS: PGSCN006 independent atlas coordinates, RGB order and intensity, black lower LCD")
            fog_plane(assets)
            run(args.app.resolve(strict=True),assets,verify_fog)
            print("PASS: per-fragment height fog thickens towards the floor at constant depth")
            return
        if args.legacy and magic == b"PGSCN005":
            # Both ABIs share vertex and instance records. Strip the 005
            # near-camera trailer and lower mip levels.
            texture.write_bytes(raw[:8 + 2 * width * height])
            magic = b"PGSCN004"
            packet.write_bytes(magic + packet.read_bytes()[8:-28])
        run(args.app.resolve(strict=True), assets)
        print(f"PASS: {magic.decode()} orientation, four repeated asymmetric tiles, black lower LCD")


if __name__ == "__main__":
    main()
