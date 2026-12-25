"""Export source SRS fog parameters and inventory native lights/Niagara.

The PGSCN006 scene uses an altitude/depth lookup for M_Fog. Older scenes
use the centre ray through the hardware depth LUT. Stencil/secondary bounds,
HDR order and fog around translucent objects remain approximations.
Niagara bytecode is retained, never replaced by invented
particle motion.
"""
import argparse
import base64
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct

from original_properties import Properties, package_path
from original_materials import lower_material, resource_path

ROOT=Path(__file__).resolve().parents[2]
FOG_MATERIAL="/Game/_Fab/StylizedRenderingSystem/Materials/Private/Fog/M_Fog"


def vector(value, channels="XYZ", default=0):
    return [float((value or {}).get(c,default)) for c in channels]


def parameter_store(store):
    """Decode typed original Niagara parameter bytes without inferring semantics."""
    data=bytes(store.get("ParameterData",[]))
    result={}
    for item in store.get("SortedParameterOffsets",[]):
        offset=item["Offset"]
        kind=item.get("TypeDef",{}).get("ClassStructOrEnum",{}).get("ObjectName","")
        count=4 if "LinearColor" in kind or "Vector4" in kind else 3 if "Vector3" in kind else 2 if "Vector2" in kind else 1
        fmt="i" if "Int32" in kind or "NiagaraBool" in kind else "f"
        if offset+count*4<=len(data):
            values=struct.unpack_from("<"+fmt*count,data,offset)
            result[item["Name"]]={"type":kind,"offset":offset,"value":values[0] if count==1 else list(values)}
        else:
            result[item["Name"]]={"type":kind,"offset":offset,"status":"non_numeric_or_external_binding"}
    return result


def fog_transmittance(depth_cm, eye_height_cm, slope, height, half, scale):
    """Source DXBC density integral/power on a single ray, before bounds masks."""
    if depth_cm<=0:return 1.0
    if half<=0 or scale<=0:raise ValueError("Source fog scale must be positive")
    end=eye_height_cm+slope*depth_cm
    a=2**max(-80,min(80,-(eye_height_cm-height)/half))
    b=2**max(-80,min(80,-(end-height)/half))
    delta=(end-eye_height_cm)/half
    average=abs(a-b)/abs(delta) if abs(end-eye_height_cm)>=0.05 else math.log(2)*b
    return max(0,1-min(average,1))**(depth_cm/scale)


def fog_record(package,index,obj,props):
    values=props.inherited(obj)
    material_refs=values.get("Fog_Materials",[])
    material=props.object(material_refs[0]) if material_refs else None
    if not material:return None
    m=props.inherited(material)
    scalars={x["ParameterInfo"]["Name"]:float(x["ParameterValue"]) for x in m.get("ScalarParameterValues",[])}
    vectors={x["ParameterInfo"]["Name"]:x["ParameterValue"] for x in m.get("VectorParameterValues",[])}
    if any(name not in scalars for name in ("Fog Height","Fog Half Density Height","Camera Distance Scale")):
        raise ValueError("Placed fog has no cooked native density parameters: "+package)
    primary=props.inherited(props.object(values.get("Primary Bounds")))
    return {"source":f"{package}.{index}","world":package,"actor":obj["Name"],
        "material":resource_path(m.get("Parent")),"source_scalar_parameters":scalars,
        "source_vector_parameters":vectors,"enabled":bool(values.get("Enable Fog",True)),
        "postprocess_primary_box_extent":vector(primary.get("BoxExtent")),
        "half_density_height_cm":scalars["Fog Half Density Height"],
        "height_cm":scalars["Fog Height"],"distance_scale_cm":scalars["Camera Distance Scale"],
        "colour_linear":vector(vectors["Fog Color"],"RGBA"),
        "bounds_origin_cm":vector(vectors["Bounds Origin"],"RGB"),
        "primary_bounds_cm":vector(vectors["Primary Bounds Size"],"RGB"),
        "secondary_bounds_cm":vector(vectors["Bounds Size"],"RGB"),
        "basis":[vector(vectors[name],"RGB") for name in ("Bounds Forward Vector","Bounds Right Vector","Bounds Up Vector")],
        "portable_default_mask":2 if package.endswith("_Fog_MainGame") else 4 if package.endswith("_Fog_Seach_Lose") else 0,
        "status":"source_density_integral_height_and_depth_lut_with_legacy_fallback"}


def source_hash(props,package):
    entry=props.packages[package]
    return {"properties_file":entry["file"],"properties_sha256":hashlib.sha256((props.folder/entry["file"]).read_bytes()).hexdigest()}


def niagara_record(package,objects,props,art,out):
    system=next(o for o in objects if o["Type"]=="NiagaraSystem")
    prefix=hashlib.sha256(package.encode()).hexdigest()[:16]
    record={"source":package,**source_hash(props,package),"source_dependency":not package.startswith("/Game/Bacchus/"),
        "user_parameters":parameter_store(system.get("Properties",{}).get("SystemCompiledData",{}).get("InstanceParamStore",{})),
        "exposed_parameters":parameter_store(system.get("Properties",{}).get("ExposedParameters",{})),
        "emitters":[],"renderers":[],"scripts":[],"data_interfaces":[],
        "status":"native_compiled_evidence_retained_not_executed","unsupported_operations":[]}
    for index,obj in enumerate(objects):
        values=props.inherited(obj)
        kind=obj["Type"]
        if kind=="NiagaraEmitter":
            for version in values.get("VersionData",[]):
                record["emitters"].append({"source":f"{package}.{index}","name":obj["Name"],
                    **{k:version[k] for k in ("bLocalSpace","bDeterminism","RandomSeed","SimTarget","FixedBounds","RendererProperties","SimulationStages","SpawnScriptProps","UpdateScriptProps") if k in version}})
        elif kind.endswith("RendererProperties"):
            material=resource_path(values.get("Material"))
            recipe=lower_material(material,props,art) if material else None
            record["renderers"].append({"source":f"{package}.{index}","type":kind,"material":material,
                "material_recipe":recipe,"source_properties":values})
        elif kind=="NiagaraScript":
            vm=values.get("CachedScriptVM",{})
            bytecode=bytes(vm.get("ByteCode",{}).get("Data",[]))
            literals=bytes(vm.get("ScriptLiterals",[]))
            name=f"{prefix}_{index:03d}"
            (out/"niagara"/(name+".vm")).write_bytes(bytecode)
            (out/"niagara"/(name+".literals")).write_bytes(literals)
            record["scripts"].append({"source":f"{package}.{index}","name":obj["Name"],"usage":values.get("Usage"),
                "vm_bytes":len(bytecode),"vm_sha256":hashlib.sha256(bytecode).hexdigest(),
                "vm_file":"niagara/"+name+".vm","literal_bytes":len(literals),"literal_file":"niagara/"+name+".literals",
                "external_calls":vm.get("CalledVMExternalFunctions",[]),"function_debug":vm.get("FunctionDebugData",[]),
                "num_temp_registers":vm.get("NumTempRegisters"),"status":"retained_native_vector_vm_not_implemented"})
        elif kind.startswith("NiagaraDataInterface"):
            record["data_interfaces"].append({"source":f"{package}.{index}","type":kind,"source_properties":values})
    record["unsupported_operations"]=["Niagara_VectorVM_spawn_update_and_external_function_execution"]
    record["unsupported_operations"]+=sorted({"data_interface:"+x["type"] for x in record["data_interfaces"]})
    if any("GPU" in e.get("SimTarget","") for e in record["emitters"]):
        record["unsupported_operations"].append("GPU_compute_simulation_and_simulation_stages")
    if any("Mesh" in r["type"] for r in record["renderers"]):
        record["unsupported_operations"].append("Niagara_dynamic_mesh_particle_instances")
    return record


def shader_evidence(game,folder,out):
    source=folder/"material-shaders"
    if not (source/"index.json").is_file():return {"status":"missing_shader_map_dump"}
    from original_shaders import Shaders,disassemble_dxbc
    index=json.loads((source/"index.json").read_bytes())
    entry=next((e for n,e in index.items() if n.endswith("/Fog/M_Fog.uasset")),None)
    if not entry:return {"status":"missing_source_fog_shader"}
    obj=json.loads((source/entry["file"]).read_bytes())[0]
    mapped=obj["LoadedMaterialResources"][0]["LoadedShaderMap"]
    shader=next(x for x in mapped["Content"]["Shaders"] if x["Type"]=="FPostProcessMaterialPS")
    code,proof=Shaders(game).code(mapped["ResourceHash"],shader["ResourceIndex"])
    assembly=disassemble_dxbc(code)
    (out/"M_Fog.asm").write_text(assembly,encoding="utf8")
    (out/"M_Fog.dxbc").write_bytes(code)
    uniforms=mapped["Content"]["MaterialCompilationOutput"]["UniformExpressionSet"]
    (out/"M_Fog-uniforms.json").write_text(json.dumps(uniforms,indent=2)+"\n",encoding="utf8")
    # Validate the three central arithmetic operations used by the portable LUT.
    for marker in ("mul [precise(w)] r2.w, r2.w, cb2[0].w","exp [precise(x)] r3.x, r3.x","mul [precise(w)] r0.w, r0.w, r2.w"):
        if marker not in assembly:raise ValueError("Source fog shader arithmetic changed: "+marker)
    return {"status":"source_pixel_shader_disassembled",**proof,"dxbc_sha256":hashlib.sha256(code).hexdigest(),
        "material":FOG_MATERIAL,"assembly":"M_Fog.asm","uniforms":"M_Fog-uniforms.json",
        "formula":"rho(z)=exp2(-(z-FogHeight)/HalfHeight); a=min(abs(rho(end)-rho(eye))/abs((end-eye)/HalfHeight),1), with horizontal limit ln(2)*rho; T=(1-a)^(depth/CameraDistanceScale)",
        "uniform_mapping":{"cb2[0].x":"Fog Height","cb2[0].y":"1/Fog Half Density Height","cb2[0].w":"1/Camera Distance Scale","cb2[1].yzw":"Fog Color"}}


def convert(folder,game):
    folder=Path(folder);out=folder/"environment";out.mkdir(exist_ok=True);(out/"niagara").mkdir(exist_ok=True)
    props=Properties(folder/"properties")
    art=json.loads((folder/"catalog.json").read_bytes())["assets"]
    fog=[];lights=[];systems=[];placements=[]
    for package in sorted(props.packages):
        if not package.startswith("/Game/"):continue
        objects=props.package(package)
        for index,obj in enumerate(objects):
            kind=obj["Type"];values=props.inherited(obj)
            if kind=="BP_SRS_Fog_C" and "Default__" not in obj["Name"]:
                record=fog_record(package,index,obj,props)
                if record:fog.append({**record,**source_hash(props,package)})
            if kind in ("PointLightComponent","SpotLightComponent","RectLightComponent","DirectionalLightComponent","SkyLightComponent") and "/Maps/" in package:
                lights.append({"source":f"{package}.{index}","world":package,"type":kind,"source_properties":values,
                    "status":"source_lighting_parameters_retained","unsupported_operations":["source_dynamic_lighting_and_shadowing_not_applied_by_fog_module"]})
            if kind=="NiagaraComponent":
                placements.append({"source":f"{package}.{index}","world":package,"source_properties":values})
        if any(x["Type"]=="NiagaraSystem" for x in objects):systems.append(niagara_record(package,objects,props,art,out))
    proof=shader_evidence(game,folder,out)
    with (out/"environment.bin").open("wb") as stream:
        stream.write(struct.pack("<8sI",b"PGSEV001",len(fog)))
        for item in fog:
            scalar=item["source_scalar_parameters"]
            nums=[item["height_cm"],item["half_density_height_cm"],item["distance_scale_cm"],*item["colour_linear"],
                *item["bounds_origin_cm"],*item["primary_bounds_cm"],*item["secondary_bounds_cm"],
                *(v for row in item["basis"] for v in row),float(item["enabled"]),1.0,
                scalar.get("Only on Custom Depth",0),scalar.get("Use Corrected Outline Depth",0),scalar.get("Enable Primary Bounds Feathering",0)]
            stream.write(struct.pack("<80sI30f",item["world"].rsplit("/",1)[-1].encode(),item["portable_default_mask"],*nums))
    report={"version":1,"fog":fog,"fog_shader_evidence":proof,"lights":lights,"niagara_systems":systems,"niagara_placements":placements,
        "counts":{"fog":len(fog),"lights":len(lights),"project_niagara_systems":sum(not s["source_dependency"] for s in systems),
            "dependency_niagara_systems":sum(s["source_dependency"] for s in systems),"niagara_emitters":sum(len(s["emitters"]) for s in systems),
            "niagara_scripts":sum(len(s["scripts"]) for s in systems),"niagara_renderers":sum(len(s["renderers"]) for s in systems)},
        "portable_fog_limits":["PGSCN006_128x64_depth_height_lookup_legacy_centre_ray_fallback","SRS_custom_depth_stencil_secondary_bounds_masks_not_reproduced",
            "HDR_fog_colour_represented_by_normalized_source_hue_on_PICA","fog_blends_in_sRGB_framebuffer_instead_of_UE_linear_HDR_postprocess",
              "before_translucency_postprocess_order_unavailable_with_fixed_fog","lit_bar_uses_search_win_reference_fog_explicit_sublevel_commands_override"]}
    (out/"catalog.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("Original environment:",report["counts"],"; runtime fog bytes",(out/"environment.bin").stat().st_size)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT/".local/original-full")
    parser.add_argument("--game",type=Path,default=Path("C:/Program Files (x86)/Steam/steamapps/common/PUKEY_GODDESS_SHOT_TRICK"))
    args=parser.parse_args();convert(args.assets,args.game)
