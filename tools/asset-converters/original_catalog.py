"""Export the complete inspected original art set with source identities.

Native pixels remain local. PaperSprite baked geometry and PaperFlipbook frame
runs are recovered where their checked native representation is understood.
Unknown serialized properties are retained as binary, never silently invented.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

from PIL import Image
import texture2ddecoder as decoder
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from zen_inventory import IoStore, inspect, require
from content_checks import bulk_table, table
from original_textures import decode_texture
from pak_inventory import inventory, load_metadata, unpack, take
from local_kraken import decompress

CLASSES = {"Texture2D", "Texture2DArray", "PaperSprite", "PaperFlipbook", "WidgetBlueprintGeneratedClass", "FontFace", "LocalizeTextData"}


def identity(package):
    return hashlib.sha1(package.encode("utf8")).hexdigest()[:16]


def export_rows(chunk, info):
    h = struct.unpack_from("<15I", chunk)
    result = []
    for number, raw in enumerate(struct.iter_unpack("<QQIIQQ32x", chunk[h[8]:h[9]])):
        offset, size, _, _, outer, _ = raw
        label, cls, expected = info["exports"][number]
        require(size == expected, "Export metadata differs")
        result.append({"index": number, "name": label, "class": cls, "outer": outer,
                       "offset": offset, "size": size})
    return result


def object_reference(chunk, info, index):
    if index == 0:
        return None
    if index > 0:
        require(index <= len(info["exports"]), "Bad local object reference")
        return {"local_export": index-1, "name": info["exports"][index-1][0]}
    h = struct.unpack_from("<15I", chunk)
    at = h[7] + (-index-1)*8
    require(at + 8 <= h[8], "Import reference outside map")
    key, = struct.unpack_from("<Q", chunk, at)
    if key >> 62 == 2:
        imported = (key >> 32) & 0x3fffffff
        require(imported < len(info["imports"]), "Bad imported package")
        return {"package": info["imports"][imported], "public_export_hash_index": key & 0xffffffff}
    return {"script_object_index": f"{key:016x}"}


def sprite_native(chunk, info, row):
    """Find the native baked FVector4d triangle tail and preserve UV/pivot geometry."""
    body = chunk[info["header"]+row["offset"]:info["header"]+row["offset"]+row["size"]]
    candidates = []
    for at in range(max(0, len(body)-32*240-8), len(body)-8):
        count, = struct.unpack_from("<I", body, at)
        if not 3 <= count <= 240 or count % 3 or at + 4 + 32*count + 4 != len(body):
            continue
        values = list(struct.iter_unpack("<dddd", body[at+4:at+4+32*count]))
        if all(all(math.isfinite(v) for v in vert) and abs(vert[0]) < 100000 and abs(vert[1]) < 100000
               and -0.01 <= vert[2] <= 1.01 and -0.01 <= vert[3] <= 1.01 for vert in values):
            candidates.append((at, values))
    require(len(candidates) == 1, "Unknown PaperSprite native geometry tail")
    at, vertices = candidates[0]
    xs, ys, us, vs = zip(*vertices)
    du, dv = max(us)-min(us), max(vs)-min(vs)
    require(du > 0 and dv > 0, "Degenerate sprite")
    split, = struct.unpack_from("<I",body,at-4)
    pixel_at = at-8 if split <= 1000 else at-4
    pixels_per_unit, = struct.unpack_from("<f",body,pixel_at)
    require(0 < pixels_per_unit < 10000, "Invalid sprite pixels-per-unit")
    source_w = (max(xs)-min(xs))/du*pixels_per_unit
    source_h = (max(ys)-min(ys))/dv*pixels_per_unit
    pivots = [(u*source_w-x*pixels_per_unit, y*pixels_per_unit+v*source_h) for x,y,u,v in vertices]
    pivot = [sum(p[i] for p in pivots)/len(pivots) for i in (0,1)]
    # Object references immediately precede PixelsPerUnrealUnit/material split/native array.
    texture_ref = material_ref = None
    if pixel_at >= 8:
        texture_ref = object_reference(chunk, info, struct.unpack_from("<i", body, pixel_at-8)[0])
        material_ref = object_reference(chunk, info, struct.unpack_from("<i", body, pixel_at-4)[0])
    return {"status": "baked_geometry_decoded", "vertices_xyuv": vertices,
            "uv_bounds": [min(us),min(vs),max(us),max(vs)], "source_extent_from_geometry": [source_w,source_h],
            "pivot_from_geometry": pivot, "pixels_per_unit": pixels_per_unit,"texture": texture_ref, "material": material_ref,
            "property_bytes": at}


def flipbook_native(chunk, info, row):
    body = chunk[info["header"]+row["offset"]:info["header"]+row["offset"]+row["size"]]
    # UE's unversioned PaperFlipbook properties in this build: fps + keyframe array.
    require(body[:2] in (b"\0\x05",b"\0\x07",b"\0\x09",b"\x01\x03") and len(body) >= 10,
            "Unknown flipbook property fragment")
    if body[:2] == b"\x01\x03":
        fps,count,start = None,struct.unpack_from("<I",body,2)[0],6
    else:
        fps,count = struct.unpack_from("<fI",body,2)
        require(0 < fps <= 120,"Bad flipbook FPS")
        start = 10
    require(0 < count <= 10000, "Bad flipbook keyframe count")
    end = start+10*count
    require(len(body)-end in (4,8,9), "Unexpected flipbook keyframe layout")
    frames = []
    for i in range(count):
        at = start + 10*i
        require(body[at:at+2] == b"\0\x05", "Unknown keyframe fragment")
        reference, run = struct.unpack_from("<iI", body, at+2)
        require(0 < run <= 10000, "Bad frame run")
        frames.append({"sprite": object_reference(chunk, info, reference), "run": run})
    result = {"status": "timing_decoded" if fps else "frames_decoded_default_fps_unresolved",
              "fps": fps,"inherits_default_fps":fps is None,"frames": frames,
              "duration": sum(x["run"] for x in frames)/fps if fps else None}
    if len(body)-end >= 8:
        result["default_material"] = object_reference(chunk,info,struct.unpack_from("<i",body,end)[0])
    if len(body)-end == 9:
        result["collision_mode"] = body[end+4]
    return result


def read_large_pak(handle,row):
    if row["raw"] <= 16*1024*1024:
        return load_metadata(handle,row)
    require(row["raw"] <= 128*1024*1024,"Font unexpectedly large")
    if row["method"] == "stored":
        handle.seek(row["data_offset"])
        return take(handle,row["raw"])
    require(row["method"] == "Oodle","Unsupported font compression")
    handle.seek(row["offset"]+48)
    blocks, = unpack(handle,"I")
    ranges = [unpack(handle,"QQ") for _ in range(blocks)]
    _,block_size = unpack(handle,"BI")
    output = bytearray()
    for first,last in ranges:
        handle.seek(row["offset"]+first)
        output.extend(decompress(take(handle,last-first),min(block_size,row["raw"]-len(output))))
    require(len(output) == row["raw"],"Font decoded length mismatch")
    return bytes(output)


def decode_array(chunk, payload, info):
    rows = export_rows(chunk, info)
    row, = [r for r in rows if r["class"] == "Texture2DArray"]
    body = chunk[info["header"]+row["offset"]:info["header"]+row["offset"]+row["size"]]
    formats = [x for x in info["names"] if x.startswith("PF_")]
    if not formats:
        require(not bulk_table(chunk), "Nonempty array without pixel format")
        return [], {"status": "empty_source", "size": [0,0,0]}
    fmt, = formats
    marker = fmt.encode()+b"\0"
    at = body.index(marker)
    width,height,depth,length = struct.unpack_from("<IIII",body,at-16)
    require(length == len(marker) and 0 < width <= 8192 and 0 < height <= 8192 and 0 < depth <= 256,
            "Invalid texture array dimensions")
    first,levels,index = struct.unpack_from("<III",body,at+length)
    require(first == index == 0 and levels > 0, "Unexpected array mip")
    offset,size,flags = bulk_table(chunk)[index]
    data = (body if flags & 0x40 else payload)[offset:offset+size]
    stride = ((width+3)//4)*((height+3)//4)*(8 if fmt == "PF_DXT1" else 16) if fmt.startswith("PF_DXT") else width*height*4
    require(len(data) == size == stride*depth, "Array top-mip size mismatch")
    images = []
    for i in range(depth):
        raw = data[i*stride:(i+1)*stride]
        if fmt == "PF_DXT1":
            raw = decoder.decode_bc1(raw,width,height)
        elif fmt == "PF_DXT5":
            raw = decoder.decode_bc3(raw,width,height)
        else:
            require(fmt == "PF_B8G8R8A8", f"Unsupported array format {fmt}")
        images.append(Image.frombytes("RGBA",(width,height),raw,"raw","BGRA"))
    return images, {"status": "decoded", "format": fmt,"size": [width,height,depth],"mips": levels}


def decode_extended_texture(chunk,payload,info,out,key):
    """Retain native HDR data as well as a bounded display preview."""
    fmt, = [name for name in info["names"] if name.startswith("PF_")]
    if fmt not in ("PF_FloatRGBA","PF_BC6H"):
        image,details=decode_texture(chunk,payload,info)
        details["status"]="decoded"
        return image,details,[]
    body=chunk[info["header"]:]
    marker=fmt.encode()+b"\0"
    pos=body.index(marker)
    width,height,depth,length=struct.unpack_from("<IIII",body,pos-16)
    require(depth==1 and length==len(marker) and 0<width<=8192 and 0<height<=8192,"Invalid HDR texture")
    offset,size,flags=bulk_table(chunk)[0]
    raw=(body if flags&0x40 else payload)[offset:offset+size]
    require(len(raw)==size,"Short HDR texture")
    sidecar=f"textures/{key}.native"
    (out/sidecar).write_bytes(raw)
    details={"format":fmt,"size":[width,height],"native_bytes":size,"native_file":sidecar,
             "status":"decoded_hdr_with_native_payload" if fmt=="PF_FloatRGBA" else "decoded_preview_with_native_hdr_blocks"}
    if fmt=="PF_FloatRGBA":
        require(size==width*height*8,"HDR half-float dimensions mismatch")
        pixels=np.frombuffer(raw,dtype="<f2").reshape(height,width,4).astype(np.float32)
        # Native IEEE half-float RGBA data is retained verbatim. PNG is a preview.
        rgb=np.nan_to_num(pixels[...,:3],nan=0,posinf=1,neginf=0)
        rgb=np.maximum(rgb,0)/(1+np.maximum(rgb,0))
        alpha=np.clip(np.nan_to_num(pixels[...,3]),0,1)
        image=Image.fromarray(np.rint(np.dstack((rgb,alpha))*255).astype(np.uint8))
        details["preview_transform"]="Reinhard preview only; use native half-float data for source values"
    else:
        require(size==((width+3)//4)*((height+3)//4)*16,"BC6H dimensions mismatch")
        image=Image.frombytes("RGBA",(width,height),decoder.decode_bc6(raw,width,height),"raw","BGRA")
        details["preview_transform"]="decoder 8-bit preview; native BC6H blocks retained"
    return image,details,[sidecar]


def convert(game, out, native=True):
    game,out = Path(game).resolve(),Path(out).resolve()
    survey = ROOT / ".local/zen/packages.json"
    if not survey.is_file():
        inspect(game,survey.parent)
    packages = json.loads(survey.read_bytes())
    store = IoStore(game/game.name/"Content/Paks"/(game.name+"-Windows.utoc"))
    bulk = {p.rsplit(".",1)[0]:i for i,p in store.paths.items() if store.chunks[i][2][-1] == 2}
    for folder in ("textures","arrays","metadata","thumbs","fonts","texts"):
        (out/folder).mkdir(parents=True,exist_ok=True)
    previous = {}
    if (out/"catalog.json").is_file():
        previous = json.loads((out/"catalog.json").read_bytes()).get("assets",{})
    entries = {}
    selected = [(k,v) for k,v in sorted(packages.items()) if (k.startswith("/Game/Bacchus/") and v["class"] in CLASSES)
                or v["class"]=="Texture2D"]
    pak, = game.glob("*/Content/Paks/*.pak")
    with pak.open("rb") as pak_handle:
        pak_rows,_ = inventory(pak_handle)
    font_rows = {r["path"].rsplit(".",1)[0]:r for r in pak_rows if r["path"].endswith(".ufont")}
    with store.ucas.open("rb") as handle, pak.open("rb") as pak_handle:
        for ordinal,(name,info) in enumerate(selected):
            key = identity(name)
            require(store.chunks[info["index"]][3].hex() == info["hash"], "Stale survey; regenerate inventory")
            prior = previous.get(name)
            if prior and prior.get("source_blake3_20") == info["hash"] and prior.get("status") not in ("error",) and all((out/f).is_file() for f in prior.get("files",[])) and (info["class"] not in ("PaperSprite","PaperFlipbook") or prior.get("parser_version") == 2):
                entries[name] = prior
                continue
            chunk = store.read(handle,info["index"])
            payload = store.read(handle,bulk[info["file"].rsplit(".",1)[0]]) if info.get("bulk") else b""
            entry = {"id":key,"class":info["class"],"source_blake3_20":info["hash"],"parser_version":2,
                     "source_sha256":hashlib.sha256(chunk).hexdigest(),"imports":info["imports"],"files":[]}
            try:
                if info["class"] == "LocalizeTextData":
                    languages,rows=table(chunk[info["header"]:])
                    data={key:dict(zip(languages,values)) for key,values in rows}
                    relative=f"texts/{key}.json"
                    (out/relative).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
                    entry.update(status="decoded",files=[relative],languages=languages,rows=len(data))
                elif info["class"] == "FontFace":
                    font_row = font_rows[info["file"].rsplit(".",1)[0]]
                    font_data = read_large_pak(pak_handle,font_row)
                    size, = struct.unpack_from("<I",font_data)
                    require(0 < size <= len(font_data)-4 and font_data[4:8] in (b"\0\x01\0\0",b"OTTO",b"ttcf"),"Invalid font face")
                    relative = f"fonts/{key}.ttf"
                    (out/relative).write_bytes(font_data[4:4+size])
                    entry.update(status="decoded",files=[relative],font_sha256=hashlib.sha256(font_data[4:4+size]).hexdigest(),
                                 pak_source=font_row["path"],pak_stored_sha1=font_row["packed_sha1"])
                    if name.endswith("/MiSans-Demibold"):
                        (out/"fonts/MiSans-Demibold.ttf").write_bytes(font_data[4:4+size])
                elif info["class"] in ("Texture2D","Texture2DArray"):
                    if info["class"] == "Texture2D":
                        image,details,sidecars = decode_extended_texture(chunk,payload,info,out,key)
                        images = [image]
                        entry["files"].extend(sidecars)
                    else:
                        images,details = decode_array(chunk,payload,info)
                    entry.update(details)
                    for i,image in enumerate(images):
                        folder = "textures" if info["class"] == "Texture2D" else "arrays"
                        relative = f"{folder}/{key}" + ("" if folder == "textures" else f"_{i:03d}") + ".png"
                        image.save(out/relative,compress_level=1)
                        entry["files"].append(relative)
                        thumb = image.copy()
                        thumb.thumbnail((128,128),Image.Resampling.LANCZOS)
                        thumb.save(out/"thumbs"/(key+("" if folder == "textures" else f"_{i:03d}")+".png"))
                        image.close()
                else:
                    metadata = {"exports":export_rows(chunk,info),"names":info["names"]}
                    metadata["decoded"] = []
                    for row in metadata["exports"]:
                        if row["class"] == "PaperSprite":
                            metadata["decoded"].append(sprite_native(chunk,info,row))
                        elif row["class"] == "PaperFlipbook":
                            metadata["decoded"].append(flipbook_native(chunk,info,row))
                    entry["status"] = "decoded" if metadata["decoded"] else "hierarchy_only"
                    if info["class"] == "WidgetBlueprintGeneratedClass":
                        metadata["layout_status"] = "Unversioned widget properties require a matching schema; export outer hierarchy is exact."
                    relative = f"metadata/{key}.json"
                    (out/relative).write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
                    entry["files"].append(relative)
            except (ValueError,struct.error,IndexError) as exc:
                entry["status"] = "error"
                entry["error"] = str(exc)
            if info["class"] not in ("Texture2D","Texture2DArray") or entry.get("status") == "error":
                relative = f"metadata/{key}.bin"
                (out/relative).write_bytes(chunk)
                entry["files"].append(relative)
            entries[name] = entry
            if (ordinal+1) % 25 == 0:
                print(f"Art {ordinal+1}/{len(selected)}: {info['class']} {entry['status']}",flush=True)
                save_catalog(out,entries,selected,store)
    return save_catalog(out,entries,selected,store)


def save_catalog(out, entries, selected, store):
    counts = Counter((v["class"],v["status"]) for v in entries.values())
    report = {"version":1,"source_utoc":store.ucas.with_suffix(".utoc").name,
              "counts":{f"{cls}:{status}":n for (cls,status),n in sorted(counts.items())},
              "expected":dict(Counter(v["class"] for _,v in selected)),"assets":entries}
    tmp = out/"catalog.json.tmp"
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    tmp.replace(out/"catalog.json")
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("game",type=Path)
    cli.add_argument("--out",type=Path,default=ROOT/".local/original-full")
    args = cli.parse_args()
    report = convert(args.game,args.out)
    print(json.dumps(report["counts"],indent=2))


if __name__ == "__main__":
    main()
