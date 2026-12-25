"""Export shipped drink planes, six-bottle placement, numeric arrays and labels."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import numpy as np

from original_properties import Properties, package_path
from original_scene import transform_matrix

ROOT = Path(__file__).resolve().parents[2]
AXES = np.array([[1,0,0,0],[0,0,1,0],[0,1,0,0],[0,0,0,1]],float)
HEADER = struct.Struct("<8s5I")
DRINK = struct.Struct("<3iI24s")
GEOMETRY = struct.Struct("<2I")
VERTEX = np.dtype([("position","<f4",3),("uv","<f4",2)])
BP_DRINK = "/Game/Bacchus/Gameplay/MainGame/Drink/BP_Drink"
BP_GLASS = "/Game/Bacchus/Gameplay/Prop/Glass/BP_Glass"
NUMBER = "/Game/Bacchus/Art/UI/Common/Number/T2DA_Number"
AURA = "/Game/Bacchus/Art/Prop/Drink/Texture/T_BOTTLE_Aura"


def identity(value):
    return hashlib.sha1(value.encode()).hexdigest()[:16]


def local(values):
    get = lambda name,keys,default:[float(values.get(name,{}).get(k,default)) for k in keys]
    return transform_matrix(get("RelativeLocation","XYZ",0),get("RelativeRotation",("Pitch","Yaw","Roll"),0),
                            get("RelativeScale3D","XYZ",1))


def renderer(matrix):
    matrix = AXES @ matrix @ AXES
    matrix[:3,3] *= .01
    return matrix


def convert(folder,out):
    folder,out = Path(folder),Path(out)
    out.mkdir(parents=True,exist_ok=True)
    props = Properties(folder/"properties")
    scene = json.loads((folder/"scene/scene-catalog.json").read_bytes())
    sprites = json.loads((folder/"sprites/sprite-catalog.json").read_bytes())
    def component(package,name):
        return props.inherited(next(o for o in props.package(package) if o["Name"]==name+"_GEN_VARIABLE"))
    def actor(kind):
        return next((w,a) for w,l in scene["worlds"].items() for a in l.get("actors",[]) if a["type"]==kind)
    drink_world,handler=actor("BP_DrinkPlacementHandler_C")
    glass_world,glass_handler=actor("BP_GrassPlacementHandler_C")
    bottle=component(BP_DRINK,"Plane")
    aura=component(BP_DRINK,"Plane1")
    number=[component(BP_GLASS,"SM_DrinkPlane0"),component(BP_GLASS,"SM_DrinkPlane1")]
    bottle_number=[component(BP_DRINK,"SM_DrinkPlane"),component(BP_DRINK,"SM_DrinkPlane0"),component(BP_DRINK,"SM_DrinkPlane1")]
    label=component(BP_GLASS,"LabelWidget")
    planes=[]
    offset=np.array([handler["properties"]["PlaceOffest"].get(k,0) for k in "XYZ"])
    glass_offset=np.array([glass_handler["properties"]["SpawnLocationOffset"].get(k,0) for k in "XYZ"])
    # BP_DrinkPlacementHandler: Conv_IntToVector(index)-Vector(2.5), then PlaceOffest.
    bottle_roots=[]
    for i in range(6):
        root=np.array(handler["matrix"],float)
        translation=np.eye(4);translation[:3,3]=(i-2.5)*offset
        bottle_roots.append(root@translation)
    planes.extend(renderer(root@local(bottle)) for root in bottle_roots)
    planes.extend(renderer(root@local(aura)) for root in bottle_roots)
    glass_roots=[]
    for i in range(3):
        root=np.array(glass_handler["matrix"],float)
        translation=np.eye(4);translation[:3,3]=(i-1)*glass_offset
        glass_roots.append(root@translation)
    # Per glass: normal(single,left,right), focused(single,left,right). BP source
    # scales only its number/label Scale parent to .6 or .8; glass sprite is a sibling.
    for root in glass_roots:
        for focused in (False,True):
            scale=local(component(BP_GLASS,"Scale"))
            scale[:3,:3]*=.8 if focused else .6
            for part in range(3):
                values=dict(number[1 if part in (0,2) else 0])
                values["RelativeLocation"]=dict(values["RelativeLocation"],X=0 if part==0 else (-1 if part==1 else 1)*(5 if focused else 7))
                planes.append(renderer(root@scale@local(values)))
    for root in bottle_roots:
        scale=local(component(BP_DRINK,"Scale"))
        for values in bottle_number:planes.append(renderer(root@scale@local(values)))
    for root in glass_roots:
        for focused in (False,True):
            scale=local(component(BP_GLASS,"Scale"));scale[:3,:3]*=.8 if focused else .6
            planes.append(renderer(root@scale@local(label)))
    assert len(planes)==54
    geometries,vertices=[],[]
    for source in (bottle,number[0]):
        package=package_path(source["StaticMesh"])
        mesh=scene["meshes"][package]
        archive=np.load(folder/"scene"/mesh["lods"][0]["file"])
        indices=archive["indices"]
        packed=np.zeros(len(indices),VERTEX)
        packed["position"]=(archive["position"][indices]@AXES[:3,:3])*.01
        packed["uv"]=archive["uv"][indices,0,:]
        geometries.append((sum(len(x) for x in vertices),len(packed)))
        vertices.append(packed)
    drinks=[]
    for package in props.packages:
        if "/MainGame/Drink/DA_Drink_" not in package:continue
        obj=props.object(package)
        if not obj or obj["Type"]!="BCS_DrinkDataAsset":continue
        values=props.inherited(obj);icon=package_path(values["Icon"])
        if icon not in sprites["coverage"].get("images",{}):raise ValueError("Missing original sprite-cache icon "+icon)
        drinks.append({"id":values["DrinkID"],"alcohol":values.get("Alcohol",0),"tp":values.get("TP",0),
                       "special":values.get("bIsSpecial",False),"transform_only":values.get("bDrawOnlyByTransform",False),
                       "icon":icon,"texture_id":identity(icon),"source":package,"properties":values})
    drinks.sort(key=lambda x:x["id"])
    templates=[]
    for package in sorted(props.packages):
        if "/Deck/DA_DeckTemplate" in package:
            values=props.inherited(props.object(package))
            if values.get("Rate",0)>0:templates.append({"source":package,"rate":values["Rate"],"strong":values.get("StrongDrinkCount",0),"weak":values.get("WeakDrinkCount",0)})
    label_objects=props.package("/Game/Bacchus/Gameplay/Prop/Glass/WB_GlassLabel")
    label_text=props.inherited(next(o for o in label_objects if o["Name"]=="LabelText"))
    colour=label_text["ColorAndOpacity"]["SpecifiedColor"]
    label_style=[float(label["DrawSize"][k]) for k in "XY"]+[float(label_text["Font"]["Size"])]+[float(colour[k]) for k in "RGBA"]
    data=np.concatenate(vertices)
    with (out/"drinks.bin").open("wb") as stream:
        stream.write(HEADER.pack(b"PGDRK001",len(drinks),len(geometries),len(data),len(planes),len(templates)))
        for d in drinks:stream.write(DRINK.pack(d["id"],d["alcohol"],d["tp"],d["special"]|d["transform_only"]<<1,d["texture_id"].encode()))
        for g in geometries:stream.write(GEOMETRY.pack(*g))
        stream.write(np.array(planes,"<f4").tobytes())
        for t in templates:stream.write(struct.pack("<3I",t["rate"],t["strong"],t["weak"]))
        stream.write(identity(NUMBER).encode().ljust(24,b"\0"));stream.write(identity(AURA).encode().ljust(24,b"\0"))
        stream.write(struct.pack("<7f",*label_style))
        stream.write(data.tobytes())
    report={"version":1,"drinks":drinks,"deck_templates":templates,"source_handlers":[drink_world+"."+str(handler["export"]),glass_world+"."+str(glass_handler["export"])],
            "geometries":geometries,"planes":len(planes),"vertices":len(data),"number_array":NUMBER,
            "label":{"component":label,"text_style":label_text},
            "coverage":{"source_drink_dataassets":len(drinks),"source_bottle_meshes":1,"source_numeric_meshes":1},
            "notes":["All geometry comes from cooked SM_DrinkPlane and Shape_Plane buffers.",
                     "Bottle icons and aura reuse the bounded sprite texture cache; source icon colours are preserved.",
                     "Dealer uses source enabled deck templates and initially unlocked weak10/strong20; framework selects three glasses and retains its existing end/progression rules.",
                     "Source HDR EyeAdaptationInverse and full special-drink rule execution are not reproduced by PICA."]}
    (out/"drink-catalog.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("Original drinks:",report["coverage"],"vertices",len(data),"planes",len(planes))
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT/".local/original-full")
    parser.add_argument("--out",type=Path)
    args=parser.parse_args();convert(args.assets,args.out or args.assets/"drinks")
