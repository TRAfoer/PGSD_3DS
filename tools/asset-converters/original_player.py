"""Pack WB_PlayerAnimation's native frame maps, timing and material-keyed art."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

import numpy as np
from PIL import Image

from original_materials import srgb_to_linear
from original_media import tile_rgba4

ROOT=Path(__file__).resolve().parents[2]
WIDGET="/Game/Bacchus/Art/UI/PlayerAnimation/WB_PlayerAnimation"
PREFIX="/Game/Bacchus/Art/Character/Player/Media/"


def keyed_image(image):
    """Exact source Chroma_Key_Alpha arithmetic from Slate pixel DXBC.

    The original material uses a binary radius .2 test after normalized colour
    separation. Preserve native RGB; the source shader does not spill-correct it.
    """
    pixels=np.asarray(image.convert("RGBA"),np.float32)/255
    rgb=srgb_to_linear(pixels[...,:3])
    total=rgb.sum(axis=-1,keepdims=True)
    lifted=rgb+np.exp2(total*-45.323605)*(total-rgb)
    denominator=2*lifted.sum(axis=-1,keepdims=True)
    normal=np.divide(lifted,denominator,out=np.zeros_like(lifted),where=denominator>0)
    distance=np.linalg.norm(normal-np.array([0,.491662,.008338],np.float32),axis=-1)
    result=np.asarray(image.convert("RGBA")).copy()
    result[...,3]=np.where(distance<=.2,0,255)
    return Image.fromarray(result)


def nodes(value):
    if isinstance(value,dict):
        yield value
        for item in value.values():yield from nodes(item)
    elif isinstance(value,list):
        for item in value:yield from nodes(item)


def native_map_proof(game,out):
    """Read the verified native lookup implementation as bytes, never execute it."""
    import capstone
    import pefile
    executable=next(Path(game).glob("*/Binaries/Win64/*Shipping.exe"))
    data=executable.read_bytes();pe=pefile.PE(data=data,fast_load=True)
    rva=0x4dd0720;offset=pe.get_offset_from_rva(rva)
    code=data[offset:offset+80]
    instructions=list(capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64).disasm(code,pe.OPTIONAL_HEADER.ImageBase+rva))
    text="\n".join(f"{i.address:x}: {i.mnemonic} {i.op_str}" for i in instructions)
    for expression in ("cmovl ecx, ebx","cmovg eax, ecx","mov eax, dword ptr [rax + rcx*4]"):
        if expression not in text:raise ValueError("Source native frame-map lookup changed")
    (out/"frame-map-native.asm").write_text(text+"\n",encoding="ascii")
    return {"function_rva":hex(rva),"native_code_sha256":hashlib.sha256(code).hexdigest(),
        "executable_sha256":hashlib.sha256(data).hexdigest(),"registration_string_va":"0x1478f20d8","exec_rva":"0x4d21e70",
        "operation":"FrameToSlice[clamp(frame,0,Num-1)]; identity if no nonempty frame map","file":"frame-map-native.asm"}


def convert(folder,game,refresh=False):
    folder=Path(folder);out=folder/"player";out.mkdir(exist_ok=True);(out/"frames").mkdir(exist_ok=True)
    metadata=json.loads((ROOT/".local/zen/packages.json").read_bytes())
    packages=[metadata[WIDGET]["file"]]+[v["file"] for k,v in metadata.items() if k.startswith(PREFIX) and v["class"]=="Texture2DArray"]
    selection=out/"packages.json";selection.write_text(json.dumps(packages)+"\n",encoding="utf8")
    script_root=out/"scripts"
    if refresh or not (script_root/"index.json").is_file():
        subprocess.run(["dotnet",str(ROOT/"tools/asset-converters/CueDump/bin/Release/net10.0/CueDump.dll"),
            str(Path(game)/Path(game).name/"Content/Paks"),str(folder/"PGSD.usmap"),str(script_root),str(selection),"--scripts"],check=True)
    index=json.loads((script_root/"index.json").read_bytes())
    documents={k:json.loads((script_root/v["file"]).read_bytes()) for k,v in index.items() if v.get("status")=="exported"}
    if any(p not in documents for p in packages):raise ValueError("Incomplete source player property/script export")
    widget=documents[metadata[WIDGET]["file"]]
    default=next(o["Properties"] for o in widget if o["Name"]=="Default__WB_PlayerAnimation_C")
    graph=next(o for o in widget if o["Name"]=="ExecuteUbergraph_WB_PlayerAnimation")
    timer=next(n for n in nodes(graph["ScriptBytecode"]) if "K2_SetTimerDelegate" in str(n.get("Function","")))
    interval_us=round(timer["Parameters"][1]["Value"]*1000000)
    if interval_us!=41667:raise ValueError("Original player timer changed")
    # Keep native shader proof alongside the recipe; no game executable is run.
    from original_shaders import Shaders,disassemble_dxbc
    shader_root=folder/"material-shaders";shader_index=json.loads((shader_root/"index.json").read_bytes())
    entry=next(v for k,v in shader_index.items() if k.endswith("/BaseM_T2DArrayAnimation.uasset"))
    material=json.loads((shader_root/entry["file"]).read_bytes())[0]
    mapped=material["LoadedMaterialResources"][0]["LoadedShaderMap"]
    shader=next(s for s in mapped["Content"]["Shaders"] if s and s["Type"]=="TSlateMaterialShaderPSDefault")
    code,provenance=Shaders(Path(game)).code(mapped["ResourceHash"],shader["ResourceIndex"])
    assembly=disassemble_dxbc(code)
    if "l(0.200000)" not in assembly or "-45.323605" not in assembly:raise ValueError("Source chroma arithmetic changed")
    (out/"Chroma.asm").write_text(assembly,encoding="utf8");(out/"Chroma.dxbc").write_bytes(code)
    art=json.loads((folder/"catalog.json").read_bytes())["assets"]
    records=[];maps=[];coverage={}
    for package,info in sorted(metadata.items()):
        if not package.startswith(PREFIX) or info["class"]!="Texture2DArray":continue
        source=art[package];files=[f for f in source["files"] if f.endswith(".png")]
        if not files:continue
        document=documents[info["file"]]
        frame_map=next((o["Properties"]["FrameToSlice"] for o in document if o["Type"]=="BCS_TextureArrayFrameMap"),list(range(len(files))))
        if any(not 0<=v<len(files) for v in frame_map):raise ValueError("Source player slice map outside native array")
        ident=hashlib.sha1(package.encode()).hexdigest()[:16]
        records.append((ident,len(maps),len(frame_map),len(files)));maps.extend(frame_map)
        outputs=[]
        for slice_index,file in enumerate(files):
            with Image.open(folder/file) as image:
                image=keyed_image(image)
                image=image.resize((400,225),Image.Resampling.LANCZOS)
                raw=tile_rgba4(image,512,256)
            filename=f"{ident}_{slice_index:03d}.pgp"
            payload=struct.pack("<8s5I",b"PGIMG001",400,225,512,256,len(raw))+raw
            (out/"frames"/filename).write_bytes(payload)
            outputs.append({"source":file,"file":"frames/"+filename,"sha256":hashlib.sha256(payload).hexdigest()})
        coverage[package]={"id":ident,"source_blake3_20":source["source_blake3_20"],"frame_to_slice":frame_map,"outputs":outputs}
    flags=int(default.get("Use Reverse",False))|int(default.get("Only Use Reverse",False))<<1
    offsets=[float(default.get(name,{}).get(c,0)) for name in ("Image Offset","Image Reverse Offset") for c in "XY"]
    with (out/"player.bin").open("wb") as stream:
        stream.write(struct.pack("<8s4I4f",b"PGPLY001",len(records),len(maps),interval_us,flags,*offsets))
        for ident,start,count,slices in records:stream.write(struct.pack("<24s3I",ident.encode(),start,count,slices))
        stream.write(struct.pack("<"+"H"*len(maps),*maps))
    report={"widget":WIDGET,"source_canvas":[1920,1080],"runtime_canvas":[400,225],"timer_seconds":timer["Parameters"][1]["Value"],
        "timer_microseconds":interval_us,"defaults":default,"arrays":coverage,"runtime_gpu_cache_bytes":512*256*2,
        "frame_map_native_proof":native_map_proof(game,out),
        "loop_semantics":"CurrentFrame increments each source timer tick; at equality MaxFrame reset to -1 for loop, otherwise clear timer and optionally RemoveFromParent.",
        "material":{"source":"/Game/Bacchus/Art/Shared/BaseMaterial/BaseM_T2DArrayAnimation",**provenance,"shader_sha256":hashlib.sha256(code).hexdigest(),
            "alpha":"source normalized RGB chroma distance >.2; original RGB preserved; keyed before resizing","proof":"Chroma.asm"},
        "placement":"Full-canvas UMG Image in a centred constrained16:9viewport, not a world plane; optional Image_Reverse mirrors horizontally. Native offsets scale to that viewport.",
        "renderer_orientation":"This generated native-array PICA payload requires C2D negative Y scale; Image_Reverse additionally uses negative X. Both orientations were compared to native source PNGs in an isolated Old3DS probe. Other media/UI payload conventions are unchanged.",
        "limits":["RGBA4 and 400x225 are portable resolution/precision reductions.","Current typed PlayPlayerAnim commands expose array,max-frame,loop,auto-remove only; other Blueprint callers need explicit style adapter calls."]}
    (out/"catalog.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Original player: {len(records)} arrays, {len(maps)} source timeline entries, {sum(v[3] for v in records)} unique keyed slices; GPU cache256KiB")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT/".local/original-full")
    parser.add_argument("--game",type=Path,default=Path("C:/Program Files (x86)/Steam/steamapps/common/PUKEY_GODDESS_SHOT_TRICK"))
    parser.add_argument("--refresh",action="store_true")
    args=parser.parse_args();convert(args.assets,args.game,args.refresh)
