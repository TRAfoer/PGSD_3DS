"""Pack the native mesh and texture bytes in original_scene_init read order."""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import sys

HEADER = struct.Struct("<8sI")
ENTRY = struct.Struct("<32sII")


def member_names(report):
    batches = report["batches"]
    textures = report["textures"]
    # Init skips unused worlds. Keep those files available after the hot data.
    used = {batches[item["mesh"]]["material"] & 0x07ffffff
            for item in report.get("instances", [])
            if report["worlds"][item["world_id"]]["mask"] & 6}
    order = sorted(range(len(textures)), key=lambda i: i not in used)
    for kind, suffix, items in (("mesh", "p3m", batches),
                                ("texture", "pgt", (textures[i] for i in order))):
        for item in items:
            key = item["id"]
            if not re.fullmatch("[0-9a-f]{16}", key):
                raise ValueError(f"Invalid {kind} ID: {key!r}")
            yield f"{kind}/{key}.{suffix}"


def gallery_wall(folder, report):
    """Upgrade the plaster behind the paintings without changing SD texture IDs."""
    rows=[t for t in report["textures"] if (t.get("source") or "").endswith("/T_ConcreteWall01_C")
          and t.get("format")=="RGB565"]
    if not rows:
        return {}
    import numpy as np
    from PIL import Image
    sys.path.insert(0, str(Path(__file__).resolve().parent / "asset-converters"))
    from scene_pack import bake_material, morton_order, texture_mips

    assets=json.loads((folder.parent / "catalog.json").read_bytes())["assets"]
    replacements={}
    for row in rows:
        source=next(name for name in assets[row["source"]]["files"] if name.endswith(".png"))
        w,h=row["width"],row["height"]
        with Image.open(folder.parent / source) as image:
            base=image.convert("RGBA").resize((w,h),Image.Resampling.LANCZOS)
        wall=bake_material(base,row["recipe"])
        name=f'texture/{row["id"]}.pgt'
        # Verify that the original art, tint and all mip levels still match
        # this exact SD entry before substituting a higher precision version.
        legacy=struct.pack("<II",w|0x80000000,h)+b"".join(texture_mips(wall,True))
        if legacy!=(folder/name).read_bytes() or wall.getextrema()[3]!=(255,255):
            raise ValueError(f"Gallery wall differs from converted SD texture: {name}")
        pixels=np.asarray(wall)[:,:,:3]
        # Average from level zero to avoid rounding up the neutral shades
        # repeatedly. PICA RGB8 uses the same BGR tiled order as the lightmap.
        data=bytearray(struct.pack("<II",w|0x40000000,h))
        for level in range(row["levels"]):
            step=1<<level
            rgb=pixels.reshape(h//step,step,w//step,step,3).mean(axis=(1,3))
            # Low-contrast plaster repeats across the entire wall. Filter
            # through the wrap seam before rounding, independently per mip.
            for axis in (0,1):
                rgb=(np.roll(rgb,1,axis)+2*rgb+np.roll(rgb,-1,axis))*.25
            rgb=rgb.round().astype("u1")
            tiled=np.empty((rgb.shape[0]*rgb.shape[1],3),dtype="u1")
            tiled[morton_order(w//step,h//step)]=rgb[::-1,:,::-1].reshape(-1,3)
            data.extend(tiled.tobytes())
        replacements[name]=data
    return replacements


def distance_lods(folder,report):
    """Append a second index list, preserving the shared vertices, UVs and light maps."""
    import numpy as np
    sys.path.insert(0,str(Path(__file__).resolve().parent/"asset-converters"))
    from original_lods import Simplifier
    opt=Simplifier()
    result={}
    for b in report["batches"]:
        name="mesh/"+b["id"]+".p3m"
        if b["indices"]<3000 or name in result:continue
        raw=(folder/name).read_bytes()
        nv,ni=struct.unpack_from("<II",raw)
        points=np.frombuffer(raw,"<f4",nv*6,8).reshape(-1,6)
        src=np.frombuffer(raw,"<u2",ni,8+nv*24)
        shelf=b["source"].endswith("/SM_Shelf01")
        ids,error=opt.simplify(src,points[:,:3],points[:,3:5],[.07,.07],np.zeros(nv,"u1"),
                               ni//12,.006 if shelf else .009,lock_border=not shelf)
        if len(ids)>.8*ni:continue
        assert len(ids)>0 and ids.max()<nv and len(ids)%3==0
        # Keep both PICA index arrays 4-byte aligned.
        result[name]=(struct.pack("<IIIIf",nv|0x80000000,ni,len(ids),0,error)+raw[8:]+
                      bytes(2*(ni%2))+ids.astype("<u2").tobytes())
        if shelf:print("Shelf LOD:",ni//3,"->",len(ids)//3,"error",error)
    print("Distance LODs:",len(result),"meshes")
    return result


def pack(folder, output, *, upgrade_wall=False, lod=False):
    report = json.loads((folder / "runtime-report.json").read_bytes())
    replacements=gallery_wall(folder,report) if upgrade_wall else {}
    if lod: replacements.update(distance_lods(folder,report))
    files = dict.fromkeys(member_names(report))
    if not 1 <= len(files) <= 1024:
        raise ValueError("Invalid scene file count")
    offset = HEADER.size + ENTRY.size * len(files)
    with output.open("wb") as stream:
        stream.write(HEADER.pack(b"PGSTR001", len(files)))
        for name in files:
            source = folder / name
            if source.is_symlink() or not source.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f"Unexpected scene source: {name}")
            size = len(replacements[name]) if name in replacements else source.stat().st_size
            if size < 8 or offset + size > 0x7fffffff:
                raise ValueError(f"Invalid scene file size: {name}")
            stream.write(ENTRY.pack(name.encode("ascii"), offset, size))
            offset += size
        for name in files:
            if name in replacements:
                stream.write(replacements[name])
                continue
            with (folder / name).open("rb") as source:
                shutil.copyfileobj(source, stream)
        if stream.tell() != offset:
            raise ValueError("Scene files changed while packing")
    print(f"Scene stream: {len(files)} files, {offset:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gallery-wall", action="store_true", help="Use original RGB8 plaster in the embedded stream")
    parser.add_argument("--lod",action="store_true")
    args = parser.parse_args()
    pack(args.folder, args.output, upgrade_wall=args.gallery_wall,lod=args.lod)
