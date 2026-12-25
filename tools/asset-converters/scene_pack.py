"""Pack original scene instances, material art and checked mesh buffers for PICA200."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

import numpy as np
from PIL import Image

from original_media import tile_rgba4,morton_order
from original_properties import Properties, package_path
from original_materials import lower_material, bake_material

ROOT=Path(__file__).resolve().parents[2]
VERTEX=np.dtype([("position","<f4",3),("uv","<f4",2),("colour","u1",4)])
CONVERT=np.array([[1,0,0,0],[0,0,1,0],[0,1,0,0],[0,0,0,1]],float)
SEARCH_BILLBOARD=16
MIRROR_FINISH=32


def stable(value):
    return hashlib.sha256(value.encode("utf8")).hexdigest()[:16]


def main_camera(scene,profile="match"):
    if scene.get("camera_profiles",{}).get(profile):
        source=scene["camera_profiles"][profile]
        eye=(CONVERT[:3,:3]@np.asarray(source["eye"],float))*.01
        target=(CONVERT[:3,:3]@np.asarray(source["target"],float))*.01
        hfov=source.get("fov_horizontal",source.get("fov",70))
        vfov=math.degrees(2*math.atan(math.tan(math.radians(hfov)/2)/(16/9)))
        return eye,target,vfov,source
    world=next((v for k,v in scene["worlds"].items() if k.endswith("/LV_Sandbox_MainGame")),{})
    cameras=world.get("cameras",[])
    if not cameras:
        raise ValueError("Original main camera was not recovered")
    source=cameras[0]
    matrix=np.asarray(source["matrix"])
    eye=(CONVERT @ matrix[:,3])[:3]*.01
    target=eye+(CONVERT[:3,:3] @ matrix[:3,0])
    hfov=source["properties"].get("FieldOfView",80)
    vfov=math.degrees(2*math.atan(math.tan(math.radians(hfov)/2)/(16/9)))
    return eye,target,vfov,source


def material_texture(reference, props, art, visited=None):
    """Follow original MI parameters/parents; return explicit source art and tint."""
    visited=set() if visited is None else visited
    key=reference.get("ObjectPath","") if isinstance(reference,dict) else reference
    if not key or key in visited:
        return None,[1,1,1,1],"no_colour_parameter"
    visited.add(key)
    obj=props.object(key)
    values=props.inherited(obj)
    tint=[1,1,1,1]
    for item in values.get("VectorParameterValues",[]):
        parameter=item.get("ParameterInfo",{}).get("Name","").lower()
        if any(term in parameter for term in ("basecolor","base color","tint","colour","color")):
            colour=item.get("ParameterValue",{})
            tint=[colour.get(k,1) for k in ("R","G","B","A")]
            break
    choices=[]
    for item in values.get("TextureParameterValues",[]):
        parameter=item.get("ParameterInfo",{}).get("Name","").lower()
        texture=package_path(item.get("ParameterValue"))
        if texture in art and art[texture].get("class")=="Texture2D":
            score=sum(20 for term in ("basecolor","base color","albedo","diffuse","texture","main") if term in parameter)
            score-=sum(100 for term in ("normal","rough","metal","mask","noise","flow","ao") if term in parameter)
            choices.append((score,texture))
    if choices:
        score,texture=max(choices)
        if score>=0:
            return texture,tint,"texture_parameter"
    if values.get("Parent"):
        texture,parent_tint,reason=material_texture(values["Parent"],props,art,visited)
        return texture,[tint[i]*parent_tint[i] for i in range(4)],reason
    # Material cached expressions preserve actual referenced texture objects.
    def walk(value):
        if isinstance(value,dict):
            path=package_path(value)
            if path in art and art[path].get("class")=="Texture2D":
                yield path
            for item in value.values():
                yield from walk(item)
        elif isinstance(value,list):
            for item in value:
                yield from walk(item)
    candidates=list(dict.fromkeys(walk(obj)))
    albedo=[p for p in candidates if not any(t in p.rsplit("/",1)[-1].lower() for t in
            ("normal","_n","_orm","rough","mask","noise","_ao","ambientocclusion","metallic"))]
    if len(albedo)==1:
        return albedo[0],tint,"material_reference"
    ranked=[p for p in albedo if any(t in p.rsplit("/",1)[-1].lower() for t in ("basecolor","albedo","diffuse"))]
    if len(ranked)==1:
        return ranked[0],tint,"material_reference"
    return None,tint,"constant_or_unresolved"


def tile_rgb565(image):
    width,height=image.size
    rgb=np.asarray(image,dtype=np.uint16)[::-1,:,:3]
    # Use the alpha budget for smooth shadow gradients on opaque surfaces.
    r,g,b=((rgb*np.array([31,63,31],np.uint16)+127)//255).transpose(2,0,1)
    packed=np.empty(width*height,"<u2")
    packed[morton_order(width,height)]=((r<<11)|(g<<5)|b).ravel()
    return packed.tobytes()


def texture_mips(image,rgb565=False):
    """PICA reads consecutive Morton-tiled levels, down to an 8 pixel short side."""
    while True:
        yield tile_rgb565(image) if rgb565 else tile_rgba4(image,*image.size)
        if min(image.size)<=8:
            return
        image=image.resize((image.width//2,image.height//2),Image.Resampling.BOX)


def hide_coincident_layers(instances,batches):
    # An outline pass without UE's displaced vertices covers the underlying
    # surface. Only suppress it when that exact base surface is present.
    layers={}
    for record in instances:
        if record["flags"]&1: continue
        b=batches[record["mesh"]]
        if b["material"]&0xe0000000: continue
        key=(record["world_id"],b["id"],tuple(map(tuple,record["matrix"])))
        layers.setdefault(key,[]).append(record)
    for group in layers.values():
        if len(group)<2: continue
        def outline(record):
            return (package_path(record["material_source"]) or "").endswith("/M_Outline")
        base=any(not outline(r) for r in group)
        seen=set()
        for record in group:
            material=batches[record["mesh"]]["material"]
            if base and outline(record):
                record["skip"]="coincident_undisplaced_outline"
            elif material in seen:
                record["skip"]="duplicate_opaque_surface"
            else:
                seen.add(material)
                continue
            record["flags"]|=1


def texture_size(size,limit):
    # Keep the same texel budget without forcing wide surfaces into square
    # maps. Anisotropic rescaling also distorts PICA's mip selection.
    width,height=size
    choices=[(1<<x,1<<y) for x in range(3,limit.bit_length())
             for y in range(3,limit.bit_length())
             if x+y<=14 and x<=max(3,(width-1).bit_length()) and y<=max(3,(height-1).bit_length())]
    return min(choices,key=lambda wh:(max(width/wh[0],height/wh[1]),
                                      abs(math.log2((width*wh[1])/(height*wh[0])))))


def convert(folder, texture_limit=256):
    folder=Path(folder)
    scene=json.loads((folder / "scene/scene-catalog.json").read_text(encoding="utf8"))
    lod_manifest=folder / "scene/lods/manifest.json"
    lods=json.loads(lod_manifest.read_bytes()) if lod_manifest.exists() else None
    if lods:
        if set(lods["meshes"])!=set(scene["meshes"]) or lods["error_limit_relative_diagonal"]>.01:
            raise ValueError("LOD coverage or geometry error limit does not match the source scene")
        for source,record in lods["meshes"].items():
            native=folder / "scene" / scene["meshes"][source]["lods"][0]["file"]
            output=folder / "scene" / record["file"]
            if hashlib.sha256(native.read_bytes()).hexdigest()!=record["lod0_sha256"] or \
               hashlib.sha256(output.read_bytes()).hexdigest()!=record["output_sha256"]:
                raise ValueError(f"LOD input/output hash mismatch: {source}")
    art=json.loads((folder / "catalog.json").read_text(encoding="utf8"))["assets"]
    props=Properties(folder / "properties")
    main=next((k for k in scene["worlds"] if k.endswith("/LV_Sandbox_MainGame")),None)
    persistent={main}
    if main and main in props.packages:
        for entry in props.package(main):
            if entry["Type"]=="LevelStreamingAlwaysLoaded":
                persistent.add(entry["Properties"]["WorldAsset"]["AssetPathName"].split(".")[0])
    else:
        # Isolated test scenes do not carry the UE streaming export table.
        persistent.update(k for k in scene["worlds"] if k.endswith(("/LV_Sandbox_MainGame_Env",
            "/LV_Sandbox_MainGame_Prop","/LV_Sandbox_MainGame_GamePlay","/LV_Sandbox_MainGame_InteractObject")))
    out=folder / "scene"
    (out / "mesh").mkdir(exist_ok=True)
    (out / "texture").mkdir(exist_ok=True)
    textures,texture_lookup=[],{}
    batches,batch_lookup,instances=[],{},[]
    coverage=[]
    world_bounds=[]
    worlds=[]
    lit=lods and any(k.endswith("_Light_Search") for k in scene["worlds"])

    def texture_id(source,recipe,billboard):
        key=(source,billboard,json.dumps({k:recipe.get(k) for k in ("base_tint_linear","opacity","strategy","source_properties","emissive_linear","runtime_blend")},sort_keys=True))
        if key in texture_lookup:
            return texture_lookup[key]
        if source:
            image=Image.open(folder / next(p for p in art[source]["files"] if p.endswith(".png"))).convert("RGBA")
            if recipe.get("runtime_blend")=="opaque":
                image.putalpha(255)
            size=texture_size(image.size,texture_limit)
            if lit and texture_limit>=256 and min(image.size)>=256 and source.rsplit("/",1)[-1] in (
                    "T_Table01_C","T_Shelf01_C","T_Wall02_C","T_BrickWall01_C",
                    "T_Picture01_C","T_Picture02_C","T_Picture03_C","T_Picture05_C",
                    "T_OvalMirrorFrame_usdz_OvalMirrorFrame_baseColor"):
                size=(256,256)
            if lit and billboard and texture_limit>=256 and image.width>=512 and image.height>=1024:
                # This masked portrait fills the screen at close range. Its
                # aspect in world space is set by the original component.
                size=(512,1024)
            image=image.resize(size,Image.Resampling.LANCZOS)
        else:
            image=Image.new("RGBA",(8,8),"white")
        if lit and (recipe.get("source") or "").endswith("/MI_Mirror") and not any(recipe["base_tint_linear"][:3]):
            # MI_Mirror has black diffuse. Keep its neutral map as the carrier
            # for the independent reflected light term in the lighting stream.
            recipe["lighting_path"]="mirror_reflection"
            image=image.resize((8,8),Image.Resampling.BOX)
        else:
            image=bake_material(image,recipe)
        rgb565=bool(lit and image.getextrema()[3]==(255,255))
        levels=list(texture_mips(image,rgb565))
        data=b"".join(levels)
        packed=struct.pack("<II",image.width|(int(rgb565)<<31),image.height)+data
        ident=hashlib.sha256(packed).hexdigest()[:16]
        (out / "texture" / (ident+".pgt")).write_bytes(packed)
        index=len(textures)
        textures.append(dict(id=ident,source=source,recipe=recipe,width=image.width,height=image.height,bytes=len(data),levels=len(levels),
                             format="RGB565" if rgb565 else "RGBA4"))
        texture_lookup[key]=index
        return index

    for world,level in scene["worlds"].items():
        name=world.rsplit("/",1)[-1]
        # Keep all original scene records, activate exact streaming variants separately.
        common=world in persistent
        mask=6 if common else 2 if name=="LV_Sandbox_MainGame_Light_MainGame" else 4 if name in (
            "LV_Sandbox_MainGame_Light_Search","LV_Sandbox_SearchMode_Fam") else 0
        world_id=len(worlds)
        worlds.append(dict(name=world,mask=mask))
        for instance in level.get("instances",[]):
            source=instance["mesh"]
            billboard=(name=="LV_Sandbox_SearchMode_Fam" and instance.get("actor_type")=="BP_LookPlayerCamera_C"
                       and source=="/Engine/BasicShapes/Plane")
            mesh=scene["meshes"][source]
            lod=lods["meshes"][source] if lods else mesh["lods"][0]
            arrays=np.load(out / lod["file"])
            position=np.asarray(arrays["position"],np.float32)[:,[0,2,1]]*.01
            normal=np.asarray(arrays["normal"],np.float32)[:,[0,2,1]]
            uv=np.asarray(arrays["uv"],np.float32)
            if uv.ndim==3:
                uv=uv[:,0,:]
            uv=uv.copy()
            colors=np.asarray(arrays["color"])
            matrix=CONVERT @ np.asarray(instance["matrix"]) @ CONVERT
            matrix[:3,3]*=.01
            if mask:
                corners=(matrix[:3,:3]@position.T).T+matrix[:3,3]
                world_bounds.extend([corners.min(axis=0),corners.max(axis=0)])
            mapped=[]
            for section_index,section in enumerate(lod["sections"]):
                slot=section["material"]
                overridden=instance.get("materials",[])
                reference=overridden[slot] if slot<len(overridden) and overridden[slot] else mesh["materials"][slot]["package"] if slot<len(mesh["materials"]) else None
                recipe=lower_material(reference,props,art)
                tex=recipe.get("texture")
                reason=recipe.get("strategy","missing_material")
                direct=instance.get("texture_override")
                if direct in art:
                    tex=direct; reason="actor_texture_override"
                tid=texture_id(tex,recipe,billboard)
                if recipe.get("runtime_blend")=="additive": tid|=0x40000000
                elif recipe.get("runtime_blend")=="translucent": tid|=0x20000000
                elif recipe.get("runtime_blend")=="masked": tid|=0x10000000
                if recipe.get("two_sided",False): tid|=0x08000000
                if package_path(reference)=="/Game/Bacchus/Art/Character/Fam/MI_Fam_Movie":
                    tid=0x80000000; reason="original_media_texture"
                scale=tuple(recipe.get("uv_scale",[1,1]))
                offset=tuple(recipe.get("uv_offset",[0,0]))
                key=(source,section_index,tid,scale,offset)
                if lit and source.rsplit("/",1)[-1].startswith("SM_Picture"):
                    # The same frame can be used many times across the room.
                    # Each placement needs independent lightmap coordinates.
                    key+=(world_id,instance["export"])
                if key not in batch_lookup:
                    indices=arrays["indices"][section["first_index"]:section["first_index"]+section["triangles"]*3].reshape(-1,3)
                    # Split at triangle boundaries for the hardware's 16-bit index limit.
                    pieces=[]
                    start=0
                    while start<len(indices):
                        stop=min(start+18000,len(indices))
                        unique,inverse=np.unique(indices[start:stop],return_inverse=True)
                        while len(unique)>65535:
                            stop=start+(stop-start)//2
                            unique,inverse=np.unique(indices[start:stop],return_inverse=True)
                        inverse=inverse.ravel()
                        vertex=np.zeros(len(unique),VERTEX)
                        vertex["position"]=position[unique]
                        vertex["uv"]=uv[unique]*scale+offset
                        # Preserve source vertex colours; directional bake is kept separate.
                        vertex["colour"]=colors[unique] if len(colors)==len(position) else 255
                        packed=struct.pack("<II",len(unique),len(inverse))+vertex.tobytes()+inverse.astype("<u2").tobytes()
                        ident=hashlib.sha256(packed).hexdigest()[:16]
                        (out / "mesh" / (ident+".p3m")).write_bytes(packed)
                        centre=position[unique].mean(axis=0)
                        radius=float(np.linalg.norm(position[unique]-centre,axis=1).max())
                        pieces.append(len(batches))
                        batches.append(dict(id=ident,vertices=len(unique),indices=len(inverse),material=tid,
                            centre=centre.tolist(),radius=radius,source=source,section=section_index,
                            first_index=section["first_index"]+3*start,uv_scale=scale,uv_offset=offset))
                        start=stop
                    batch_lookup[key]=pieces
                for batch in batch_lookup[key]:
                    hidden=not instance.get("visible",True) or instance.get("actor_properties",{}).get("bHidden",False)
                    active=mask | int(hidden)
                    if instance.get("actor_type")=="BP_Board_C":
                        active|=8
                    if billboard:
                        active|=SEARCH_BILLBOARD
                    if lit and source.endswith("/SM_OvalMirrorFrame01"):
                        active|=MIRROR_FINISH
                    instances.append(dict(mesh=batch,flags=active,world_id=world_id,matrix=matrix.tolist(),world=world,
                                          export=instance["export"],material_source=reference))
                    mapped.append(dict(batch=batch,material=reference,texture=tex,reason=reason))
            coverage.append(dict(world=world,export=instance["export"],mesh=source,sections=mapped))
    hide_coincident_layers(instances,batches)
    lighting,light_report=b"",None
    if lit:
        from scene_lighting import bake
        lighting,light_report=bake(out,props,lods,worlds,instances,batches,textures,VERTEX)
    magic=b"PGSCN006" if lighting else b"PGSCN005"
    eye,target,fov,camera=main_camera(scene)
    search_eye,search_target,search_fov,_=main_camera(scene,"search")
    near_eye,near_target,near_fov,_=main_camera(scene,"match_near" if "match_near" in scene.get("camera_profiles",{}) else "match")
    bounds=np.asarray(world_bounds)
    box=np.r_[bounds.min(axis=0),bounds.max(axis=0)]
    with (out / "scene.bin").open("wb") as stream:
        stream.write(struct.pack("<8sIIII20f",magic,len(batches),len(instances),len(textures),len(worlds),
                                 *eye,*target,fov,*search_eye,*search_target,search_fov,*box))
        for b in batches:
            stream.write(struct.pack("<24sIII4f",b["id"].encode(),b["vertices"],b["indices"],b["material"],*b["centre"],b["radius"]))
        for instance in instances:
            stream.write(struct.pack("<III16f",instance["mesh"],instance["flags"],instance["world_id"],*np.asarray(instance["matrix"]).ravel()))
        for t in textures:
            stream.write(struct.pack("<24sII",t["id"].encode(),t["width"],t["height"]))
        for w in worlds:
            stream.write(struct.pack("<160sI",w["name"].encode(),w["mask"]))
        stream.write(struct.pack("<7f",*near_eye,*near_target,near_fov))
        stream.write(lighting)
    report=dict(format=magic.decode(),lighting=light_report,texture_max=max(max(t["width"],t["height"]) for t in textures),
                texture_limit=texture_limit,batches=batches,instances=instances,worlds=worlds,
                lod=dict(manifest="lods/manifest.json",source_active_triangles=lods["source_active_triangles"],
                    active_triangles=lods["lod_active_triangles"],error_limit=lods["error_limit_relative_diagonal"],
                    method="Original vertex attributes, source material/UV boundaries and connected components retained; bidirectional sampled surface check") if lods else None,
                textures=textures,coverage=coverage,main_camera=camera,bounds=box.tolist(),
                geometry_bytes=sum((out / "mesh" / (ident+".p3m")).stat().st_size for ident in {b["id"] for b in batches}),
                texture_bytes=sum(t["bytes"] for t in textures),
                material_status={reason:sum(s["reason"]==reason for c in coverage for s in c["sections"])
                    for reason in {s["reason"] for c in coverage for s in c["sections"]}})
    (out / "runtime-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Packed original scene: {len(batches)} batches, {len(instances)} draws, {len(textures)} materials; "
          f"geometry {report['geometry_bytes']:,} B, textures {report['texture_bytes']:,} B")
    print(report["material_status"])
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT / ".local/original-full")
    parser.add_argument("--texture-limit",type=int,default=256,choices=(8,16,32,64,128,256,512))
    args=parser.parse_args()
    convert(args.assets,args.texture_limit)
