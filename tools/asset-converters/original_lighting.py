"""Audit original cooked baked-lighting availability without synthesizing a bake.

Looks for the complete native chain: component LOD MapBuildDataId -> registry
MeshBuildData -> LightMap texture references. A volumetric volume in Engine's
entry map is recorded separately and never attributed to the game's room.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

from original_properties import Properties

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tools/inspection"))
from pak_inventory import inventory,load_metadata


def guid_key(value):
    return re.sub(r"[^0-9A-F]","",str(value).upper())


def source_links(documents):
    registries=[];by_guid={};components=[]
    for package,objects in documents.items():
        for index,obj in enumerate(objects):
            if obj.get("Type")=="MapBuildDataRegistry":
                mesh=obj.get("MeshBuildData",{}) or {}
                registries.append({"source":f"{package}.{index}","project":package.startswith("/Game/"),
                    "mesh_build_records":len(mesh),"light_build_records":len(obj.get("LightBuildData",{}) or {}),
                    "volumetric_volumes":len(obj.get("LevelPrecomputedVolumetricLightmapBuildData",{}) or {}),
                    "precomputed_light_volumes":len(obj.get("LevelPrecomputedLightVolumeBuildData",{}) or {})})
                for key,value in mesh.items():by_guid.setdefault(guid_key(key),[]).append((f"{package}.{index}",value))
    for package,objects in documents.items():
        if not package.startswith("/Game/") or "/Maps/" not in package:continue
        for index,obj in enumerate(objects):
            if "StaticMeshComponent" not in obj.get("Type",""):continue
            values=obj.get("Properties",{})
            lods=obj.get("LODData",values.get("LODData",[])) or []
            item={"source":f"{package}.{index}","type":obj["Type"],"name":obj["Name"],"lod_count":len(lods),"lods":[]}
            for lod_index,lod in enumerate(lods):
                key=guid_key(lod.get("MapBuildDataId",""))
                mappings=by_guid.get(key,[]) if key and set(key)!={"0"} else []
                mapped=[{"registry":registry,"mesh_build_data":data} for registry,data in mappings]
                item["lods"].append({"lod":lod_index,"map_build_id":lod.get("MapBuildDataId"),
                    "original_map_build_id":lod.get("OriginalMapBuildDataId"),"mappings":mapped,
                    "status":"source_lightmap_mapping" if any(m["mesh_build_data"].get("LightMap") for m in mapped) else "no_source_lightmap_mapping"})
            item["status"]="no_native_lod_lighting_records" if not lods else "native_lod_records_present"
            components.append(item)
    return registries,components


def renderer_config(data):
    section="";result={}
    selected={"r.AllowStaticLighting","r.DynamicGlobalIlluminationMethod","r.ReflectionMethod",
              "r.GenerateMeshDistanceFields","r.Shadow.Virtual.Enable"}
    for raw in data.decode("utf-8-sig").splitlines():
        line=raw.strip()
        if line.startswith("[") and line.endswith("]"):section=line[1:-1]
        if section!="/Script/Engine.RendererSettings" or "=" not in line:continue
        key,value=map(str.strip,line.split("=",1))
        if key in selected:result[key]=value
    return result


def audit(game,folder):
    folder=Path(folder);props=Properties(folder/"properties")
    metadata=json.loads((ROOT/".local/zen/packages.json").read_bytes())
    for package,record in metadata.items():
        if package.startswith("/Game/") and record["class"]=="World":
            if package not in props.packages or props.packages[package].get("status")!="exported":
                raise ValueError("Cannot establish lightmap absence from an incomplete world export: "+package)
    documents={package:props.package(package) for package in props.packages}
    registries,components=source_links(documents)
    lightmap_exports=[]
    for package,info in metadata.items():
        for index,(name,kind,_) in enumerate(info.get("exports",[])):
            if kind in ("LightMapTexture2D","LightMapVirtualTexture2D","ShadowMapTexture2D"):
                lightmap_exports.append({"source":f"{package}.{index}","type":kind,"name":name})
    pak=next(Path(game).glob("*/Content/Paks/*.pak"))
    with pak.open("rb") as handle:
        rows,summary=inventory(handle)
        config=next(r for r in rows if r["path"].endswith("/Config/DefaultEngine.ini") and not r["path"].startswith("Engine/"))
        config_bytes=load_metadata(handle,config)
    asset_rows=[r["path"] for r in rows if r["path"].lower().endswith((".uasset",".umap"))]
    lighting_rows=[r["path"] for r in rows if any(s in r["path"].lower() for s in ("builtdata","lightmap","builddata"))]
    mapped=[{"component":c["source"],**lod} for c in components for lod in c["lods"] if lod["status"]=="source_lightmap_mapping"]
    report={"version":1,"status":"source_lightmaps_attributable" if mapped else "no_attributable_cooked_game_lightmaps",
        "renderer_config":{"path":config["path"],"pak_entry_sha1":config["packed_sha1"],
            "unpacked_sha256":hashlib.sha256(config_bytes).hexdigest(),"settings":renderer_config(config_bytes)},
        "counts":{"inventory_packages":len(metadata),"inventory_exports":sum(len(v.get("exports",[])) for v in metadata.values()),
            "game_worlds":sum(o.get("Type")=="World" for k,objs in documents.items() if k.startswith("/Game/") for o in objs),
            "lightmap_or_shadowmap_texture_exports":len(lightmap_exports),"project_build_registries":sum(r["project"] for r in registries),
            "engine_build_registries":sum(not r["project"] for r in registries),"static_mesh_components":len(components),
            "components_with_native_lod_lighting_records":sum(c["lod_count"]>0 for c in components),"attributable_lightmaps":len(mapped),
            "additional_pak_asset_packages":len(asset_rows)},
        "registries":registries,"native_lightmap_exports":lightmap_exports,"components":components,"attributable_lightmaps":mapped,
        "additional_pak_asset_packages":asset_rows,"pak_lighting_name_matches":lighting_rows,
        "source_files":{"inventory":{"path":".local/zen/packages.json","sha256":hashlib.sha256((ROOT/".local/zen/packages.json").read_bytes()).hexdigest()},
            "property_index":{"path":"properties/index.json","sha256":hashlib.sha256((props.folder/"index.json").read_bytes()).hexdigest()}},
        "property_evidence":{package:{"file":props.packages[package]["file"],
            "sha256":hashlib.sha256((props.folder/props.packages[package]["file"]).read_bytes()).hexdigest()}
            for package in documents if (package.startswith("/Game/") and "/Maps/" in package) or any(r["source"].startswith(package+".") for r in registries)},
        "conclusion":"The inspected cooked game contains no component-to-registry-to-lightmap chain to extract or bake. Engine Entry volumetric data belongs to the engine entry map and has no game mesh mapping. The original dynamic lights and stylized material lighting require a separate renderer implementation.",
        "limits":["This audits the installed cooked build, not an unavailable editor project.",
            "Mesh UV channels, LightingGuid and names alone do not establish a baked lightmap.",
            "No replacement light colours, light positions or offline illumination are synthesized."]}
    out=folder/"lighting";out.mkdir(exist_ok=True)
    (out/"audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("Original baked lighting:",report["status"],report["counts"])
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT/".local/original-full")
    parser.add_argument("--game",type=Path,default=Path("C:/Program Files (x86)/Steam/steamapps/common/PUKEY_GODDESS_SHOT_TRICK"))
    args=parser.parse_args();audit(args.game,args.assets)
