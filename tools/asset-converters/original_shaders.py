"""Inspect original shared DXBC shader instructions without executing game code."""
import argparse
import ctypes as ct
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct
import sys
import subprocess
import re

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tools/inspection"))
from zen_inventory import IoStore,require
from local_kraken import decompress

OOZ=None


def build_decoder():
    source=ROOT/".local/thirdparty/ooz"
    files=("kraken.cpp","bitknit.cpp","lzna.cpp","stdafx.h","targetver.h")
    require(all((source/name).is_file() for name in files),"Full powzix/ooz source is required for shader-group Mermaid/Leviathan")
    wrapper=source/"pgsd_shim.cpp"
    wrapper.write_text('#include <stddef.h>\n'
        'int Kraken_Decompress(const unsigned char*,size_t,unsigned char*,size_t);\n'
        'extern "C" __declspec(dllexport) int decode_group(const unsigned char* s,size_t n,unsigned char* d,size_t m) {'
        'return Kraken_Decompress(s,n,d,m);}\n',encoding="ascii")
    target=ROOT/".local/ooz_local.dll"
    subprocess.run(["g++","-O2","-std=c++17","-shared","-msse4.2","-mssse3","-include","sys/stat.h",
        "-static-libgcc","-static-libstdc++","kraken.cpp","bitknit.cpp","lzna.cpp",wrapper.name,"-o",str(target)],
        cwd=source,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    (ROOT/".local/ooz-build.json").write_text(json.dumps({"source":"https://github.com/powzix/ooz",
        "source_sha256":{name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in files},
        "library_sha256":hashlib.sha256(target.read_bytes()).hexdigest()},indent=2)+"\n",encoding="utf8")


def decode_group(raw,size):
    global OOZ
    if len(raw)>1 and (raw[1]&0x7f)==6:return decompress(raw,size)
    if OOZ is None:
        target=ROOT/".local/ooz_local.dll"
        if not target.is_file():build_decoder()
        OOZ=ct.CDLL(str(target)).decode_group
        OOZ.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t]
        OOZ.restype=ct.c_int
    require(0<size<=4*1024*1024,"Shader group exceeds bound")
    source=ct.create_string_buffer(raw,len(raw)+64)
    output=ct.create_string_buffer(size+64)
    require(OOZ(source,len(raw),output,size)==size,"Cannot decode shader group")
    return output.raw[:size]


class ShaderLibrary:
    def __init__(self,data):
        require(struct.unpack_from("<I",data)[0]==1,"Unknown shader library version")
        position=4
        def array(fmt):
            nonlocal position
            count,=struct.unpack_from("<I",data,position)
            position+=4
            size=struct.calcsize("<"+fmt)
            require(count<1000000 and position+count*size<=len(data),"Bad shader library array")
            result=list(struct.iter_unpack("<"+fmt,data[position:position+count*size]))
            position+=count*size
            return result
        self.map_hashes=[value[0] for value in array("8s")]
        self.shader_hashes=[value[0] for value in array("8s")]
        self.group_keys=[value[0] for value in array("12s")]
        self.maps=array("II")
        self.entries=[value[0] for value in array("Q")]
        self.groups=array("4I")
        self.indices=[value[0] for value in array("I")]
        require(position==len(data),"Trailing shader library data")
        require(len(self.map_hashes)==len(self.maps) and len(self.shader_hashes)==len(self.entries)
                and len(self.group_keys)==len(self.groups),"Shader library identity count mismatch")


def disassemble_dxbc(data):
    compiler=ct.WinDLL("d3dcompiler_47.dll")
    call=compiler.D3DDisassemble
    call.restype=ct.c_long
    call.argtypes=[ct.c_void_p,ct.c_size_t,ct.c_uint,ct.c_char_p,ct.POINTER(ct.c_void_p)]
    buffer=ct.create_string_buffer(data)
    blob=ct.c_void_p()
    result=call(buffer,len(data),0,None,ct.byref(blob))
    require(result>=0 and blob.value,"D3DDisassemble rejected original shader")
    table=ct.cast(blob,ct.POINTER(ct.POINTER(ct.c_void_p))).contents
    pointer=ct.WINFUNCTYPE(ct.c_void_p,ct.c_void_p)(table[3])
    size=ct.WINFUNCTYPE(ct.c_size_t,ct.c_void_p)(table[4])
    release=ct.WINFUNCTYPE(ct.c_ulong,ct.c_void_p)(table[2])
    try:return ct.string_at(pointer(blob),size(blob)).rstrip(b"\0").decode("utf8")
    finally:release(blob)


class Shaders:
    def __init__(self,game):
        game=Path(game)
        self.store=IoStore(game/game.name/"Content/Paks"/(game.name+"-Windows.utoc"))
        self.handle=self.store.ucas.open("rb")
        self.chunks={key:i for i,(_,_,key,_) in enumerate(self.store.chunks)}
        self.libraries=[]
        for index,(_,_,key,_) in enumerate(self.store.chunks):
            if key[-1]==8:self.libraries.append(ShaderLibrary(self.store.read(self.handle,index)))

    @lru_cache(maxsize=64)
    def group(self,library_index,group_index):
        library=self.libraries[library_index]
        raw=self.store.read(self.handle,self.chunks[library.group_keys[group_index]])
        _,_,uncompressed,compressed=library.groups[group_index]
        require(len(raw)==compressed,"Shader group compressed size mismatch")
        decoded=raw if compressed==uncompressed else decode_group(raw,uncompressed)
        require(len(decoded)==uncompressed,"Shader group decoded size mismatch")
        return decoded

    def code(self,resource_hash,resource_index):
        key=bytes.fromhex(resource_hash)[:8]
        for library_index,library in enumerate(self.libraries):
            if key not in library.map_hashes:continue
            index=library.map_hashes.index(key)
            offset,count=library.maps[index]
            require(0<=resource_index<count,"Shader resource index exceeds map")
            shader_index=library.indices[offset+resource_index]
            packed=library.entries[shader_index]
            group_index=(packed>>4)&0x3fffffff
            at=packed>>34
            decoded=self.group(library_index,group_index)
            other_offsets=[entry>>34 for entry in library.entries if ((entry>>4)&0x3fffffff)==group_index and (entry>>34)>at]
            stop=min(other_offsets) if other_offsets else len(decoded)
            raw=decoded[at:stop]
            dxbc=raw.find(b"DXBC")
            require(dxbc>=0 and dxbc+32<=len(raw),"Shader group entry has no DXBC header")
            size,=struct.unpack_from("<I",raw,dxbc+24)
            require(dxbc+size<=len(raw),"DXBC object crosses shader entry")
            return raw[dxbc:dxbc+size],{"library":library_index,"group":group_index,"shader_index":shader_index,
                "shader_hash":library.shader_hashes[shader_index].hex(),"raw_prefix_bytes":dxbc}
        raise ValueError("Material shader resource hash absent from shared libraries")


def compiled_colour(text,uniforms):
    """Recognize checked constant-output forms, not arbitrary shader semantics."""
    numeric=uniforms.get("UniformNumericParameters",[])
    selection=next((p for p in numeric if p.get("ParameterInfo",{}).get("Name")=="SelectionColor"),None)
    selection_value=selection.get("Value",{}) if selection else None
    black_selection=selection_value is not None and all(selection_value.get(channel,0)==0 for channel in "RGBA")
    zero_gbuffers=all(re.search(r"mov o%d\.xyzw, l\(0,0,0,0\)"%index,text) for index in (1,2,3))
    if black_selection and zero_gbuffers and "mul r0.xyz, cb2[0].yzwy, cb2[0].xxxx" in text:
        return {"linear_rgba":[0,0,0,1],"basis":"compiled unlit emission = SelectionColor.rgb * SelectionColor.a; source default is exactly zero",
                "conditions":["normal game view; editor selection/bounds debug disabled"],
                "proof":[line.strip() for line in text.splitlines() if line.startswith(("mul r0.xyz, cb2[0]","mov o1.xyzw","mov o2.xyzw","mov o3.xyzw"))]}
    output=re.search(r"mov(?: \[[^\]]*\])? o3\.xyz, (r\d+)\.xyzx",text)
    if output:
        reg=output[1]
        matches=re.findall(r"movc(?: \[[^\]]*\])? "+reg+r"\.xyz, [^\n]*, l\(([-0-9.]+),([-0-9.]+),([-0-9.]+),0\)",text)
        if len(matches)==1:
            return {"linear_rgba":[*map(float,matches[0]),1],
                    "basis":"compiled base-colour GBuffer output literal in the non-DBuffer-decal branch",
                    "conditions":["base material colour; scene decals may modify it"],
                    "proof":[line.strip() for line in text.splitlines() if (reg+".xyz,") in line and line.startswith("movc") or line.startswith("mov [precise(xyz)] o3.xyz")]}
    return None


def inspect_materials(game,folder):
    folder=Path(folder)
    source=folder/"material-shaders"
    index=json.loads((source/"index.json").read_bytes())
    out=folder/"scene/shader-evidence"
    out.mkdir(parents=True,exist_ok=True)
    shaders=Shaders(game)
    records={}
    for path,entry in index.items():
        if not any(name in path for name in ("M_OpacityMask0","M_Outline.uasset","M_surgical_tools_02","M_BoardEye_Stylized","M_BoardEyeHalo","BlackUnlitMaterial.uasset")):
            continue
        objects=json.loads((source/entry["file"]).read_bytes())
        for obj in objects:
            for resource in obj.get("LoadedMaterialResources",[]):
                mapped=resource.get("LoadedShaderMap",{})
                content=mapped.get("Content",{})
                for mesh in content.get("OrderedMeshShaderMaps",[]):
                    for shader in mesh.get("Shaders",[]):
                        if shader and shader.get("Type","").startswith("TBasePassPS"):
                            name=obj["Name"]
                            try:
                                code,provenance=shaders.code(mapped["ResourceHash"],shader["ResourceIndex"])
                                text=disassemble_dxbc(code)
                                (out/(name+".asm")).write_text(text,encoding="utf8")
                                (out/(name+".dxbc")).write_bytes(code)
                                records[obj.get("Package",path)]={"status":"disassembled","shader_type":shader["Type"],
                                    "dxbc_sha256":hashlib.sha256(code).hexdigest(),**provenance,
                                    "assembly_file":name+".asm"}
                                uniforms=content.get("MaterialCompilationOutput",{}).get("UniformExpressionSet",{})
                                constant=compiled_colour(text,uniforms)
                                if constant:records[obj.get("Package",path)]["constant_colour"]=constant
                                print(f"DXBC {name}: {len(code)} bytes",flush=True)
                            except (ValueError,KeyError) as error:
                                records[obj.get("Package",path)]={"status":"unresolved","error":str(error)}
                            break
                    if obj.get("Package",path) in records:break
    (out/"index.json").write_text(json.dumps(records,indent=2)+"\n",encoding="utf8")
    print(json.dumps(records,indent=2))
    return records


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",type=Path)
    parser.add_argument("--assets",type=Path,default=ROOT/".local/original-full")
    args=parser.parse_args()
    inspect_materials(args.game,args.assets)
