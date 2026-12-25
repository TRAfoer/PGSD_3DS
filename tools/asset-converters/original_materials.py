"""Lower checked original material parameters into an explicit PICA art recipe.

This preserves source/default parameters and records unsupported shader features.
It is deliberately not a general UE shader interpreter. HDR emissive-only meshes
can request a documented additive proxy for the source bloom contribution.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from functools import lru_cache

import numpy as np
from PIL import Image

from original_properties import Properties, package_path

ROOT=Path(__file__).resolve().parents[2]


@lru_cache(maxsize=8)
def compiled_evidence(folder):
    path=Path(folder)/"scene/shader-evidence/index.json"
    return json.loads(path.read_bytes()) if path.is_file() else {}


def normal(name):
    return re.sub(r"[^a-z0-9]","",str(name).lower())


def resource_path(value):
    if isinstance(value,dict):
        value=value.get("ObjectPath",value.get("AssetPathName",""))
    if not isinstance(value,str) or not value.startswith(("/Game/","/Engine/")):return None
    # Hard export references and soft object paths both identify the package.
    return value.rsplit(".",1)[0] if "." in value.rsplit("/",1)[-1] else value


def rgba(value,default=(0,0,0,0)):
    if isinstance(value,(list,tuple)):
        return [float(x) for x in value[:4]]
    if not isinstance(value,dict):return list(default)
    return [float(value.get(k,default[i])) for i,k in enumerate("RGBA")]


def srgb_to_linear(value):
    value=np.asarray(value,dtype=np.float32)
    return np.where(value<=0.04045,value/12.92,((value+0.055)/1.055)**2.4)


def linear_to_srgb(value):
    value=np.asarray(value,dtype=np.float32)
    return np.where(value<=0.0031308,12.92*value,1.055*np.maximum(value,0)**(1/2.4)-0.055)


def cached_parameters(obj):
    cache=obj.get("CachedExpressionData",{})
    result={kind:{} for kind in ("scalar","vector","texture","switch")}
    errors=[]
    for index,field,kind in ((0,"ScalarValues","scalar"),(1,"VectorValues","vector"),
                             (3,"TextureValues","texture"),(8,"StaticSwitchValues","switch")):
        records=cache.get("RuntimeEntries" if index==0 else f"RuntimeEntries[{index}]",{}).get("ParameterInfoSet",[])
        values=cache.get(field,[])
        if len(records)!=len(values):
            errors.append(f"{field} count {len(values)} != parameter-info count {len(records)}")
            continue
        for record,value in zip(records,values):
            result[kind][record["Name"]]=value
    return result,errors


def source_blend(value):
    value=str(value or "EBlendMode::BLEND_Opaque").lower()
    if "additive" in value:return "additive"
    if "alpha" in value and "composite" in value:return "alpha_composite"
    if "modulate" in value:return "modulate"
    if "translucent" in value or "transmittance" in value:return "translucent"
    if "masked" in value:return "masked"
    return "opaque"


def lower_material(reference,props,art=None):
    """Return source identities plus a bounded fixed-pipeline texture recipe.

    Parameters follow UE inheritance: child overrides replace a parameter with
    the same name. Different shader parameters (Color/Base Color Tint) multiply
    only where their source shader family defines that operation.
    """
    art={} if art is None else art
    chain=[]
    seen=set()
    current=reference
    warnings=[]
    while current:
        path=package_path(current)
        if path in seen:
            warnings.append("material_parent_cycle")
            break
        seen.add(path)
        obj=props.object(current)
        if not obj:
            warnings.append(f"unresolved_material:{path}")
            break
        values=props.inherited(obj)
        chain.append((path,obj,values))
        current=values.get("Parent")
    if not chain:
        return {"source":package_path(reference),"status":"unresolved","texture":None,
                "base_tint_linear":[1,1,1,1],"opacity":1,"source_blend":"opaque",
                "runtime_blend":"opaque","uv_scale":[1,1],"uv_offset":[0,0],
                "strategy":"unresolved_source","emissive_linear":[0,0,0,0],"source_properties":{},
                "warnings":warnings,"unlowered_features":["missing_material_source"]}
    parameters={kind:{} for kind in ("scalar","vector","texture","switch")}
    origins={kind:{} for kind in parameters}
    effective={}
    cache={}
    for path,obj,values in reversed(chain):
        defaults,errors=cached_parameters(obj)
        warnings.extend(f"{path}:{error}" for error in errors)
        for kind,mapping in defaults.items():
            for name,value in mapping.items():
                parameters[kind][name]=value
                origins[kind][name]={"package":path,"kind":"material_cached_default"}
        for prop,kind in (("ScalarParameterValues","scalar"),("VectorParameterValues","vector"),("TextureParameterValues","texture")):
            for item in values.get(prop,[]):
                name=item.get("ParameterInfo",{}).get("Name")
                if name is not None:
                    parameters[kind][name]=item.get("ParameterValue",0 if kind=="scalar" else None)
                    origins[kind][name]={"package":path,"kind":"instance_override"}
        static=values.get("StaticParametersRuntime",values.get("StaticParameters",{}))
        for item in static.get("StaticSwitchParameters",[]):
            if item.get("bOverride",False):
                name=item.get("ParameterInfo",{}).get("Name")
                if name is not None:
                    parameters["switch"][name]=bool(item.get("Value",False))
                    origins["switch"][name]={"package":path,"kind":"static_switch_override"}
        for key in ("BlendMode","ShadingModel","TwoSided","OpacityMaskClipValue","MaterialDomain"):
            if key in values:effective[key]=values[key]
        overrides=values.get("BasePropertyOverrides",{})
        for key in ("BlendMode","ShadingModel","TwoSided","OpacityMaskClipValue"):
            if key in overrides and overrides.get("bOverride_"+key,True):effective[key]=overrides[key]
        if obj.get("CachedExpressionData"):cache=obj["CachedExpressionData"]
    indexed={kind:{normal(name):(name,value) for name,value in mapping.items()} for kind,mapping in parameters.items()}

    def get(kind,*names,default=None):
        for name in names:
            if normal(name) in indexed[kind]:return indexed[kind][normal(name)][1]
        return default

    def selected(kind,*names):
        for name in names:
            value=indexed[kind].get(normal(name))
            if value:return {"parameter":value[0],"value":value[1],"origin":origins[kind].get(value[0])}
        return None

    base_path=chain[-1][0]
    family="stylized_rendering_system" if "M_SRS_" in base_path else "hdr_emissive" if base_path.endswith("/bottlelight") else "godray" if base_path.endswith("/M_GodRay") else "board_eye" if base_path.endswith("/M_BoardEye_Stylized") else "board_halo" if base_path.endswith("/M_BoardEyeHalo") else "generic"
    use_texture=get("switch","Use Base Color Texture","UseBaseColorTexture",default=None)
    candidates=[]
    for name,value in parameters["texture"].items():
        texture=resource_path(value)
        if not texture:continue
        compact=normal(name)
        score=0
        if compact in ("basetexture","basecolortexture","basecolormap","basecolor","colormap","albedo","diffuse","diffusetexture","diffusemap"):score=100
        elif compact in ("texture","maintexture","texture00","texture0"):score=40
        elif compact=="param":score=5
        if any(word in compact for word in ("normal","rough","specular","metallic","mask","pattern","noise","gradient","flow","emissive","mouth")):score=-100
        if score>0 and (not art or texture in art):candidates.append((score,name,texture))
    texture=None
    texture_evidence=None
    if use_texture is not False and candidates:
        _,name,texture=max(candidates)
        texture_evidence={"parameter":name,"origin":origins["texture"].get(name)}
    if texture is None and use_texture is not False:
        # A single explicit base material source image is a valid nonparameter shader input.
        referenced=[]
        for _,obj,values in chain:
            for value in obj.get("ReferencedTextures",values.get("ReferencedDefaultTextures",[])):
                candidate=resource_path(value)
                if candidate and (not art or candidate in art) and not any(word in candidate.rsplit("/",1)[-1].lower() for word in
                    ("normal","_n","_orm","rough","mask","noise","_ao","metallic","pattern","gradient","filter","emissive","occlusion")):
                    referenced.append(candidate)
        referenced=list(dict.fromkeys(referenced))
        if len(referenced)==1:
            texture=referenced[0]
            texture_evidence={"kind":"single_referenced_albedo"}
    tint=rgba(get("vector","Base Color Tint","Color Map Tint","Tint","TintColor","BaseColorTint",default=[1,1,1,1]))
    color_value=selected("vector","Color","Base Color","BaseColor","Colour")
    if texture is None and color_value:
        c=rgba(color_value["value"])
        tint=[tint[i]*c[i] if i<3 else 1 for i in range(4)]
    tint[3]=1 # Base-color vector alpha is not automatically the shader's opacity input.
    emissive=rgba(get("vector","Emissive Color","EmissiveColor",default=[0,0,0,0]))
    emission_tint=rgba(get("vector","Emissive Color Tint",default=[1,1,1,1]))
    emissive=[emissive[i]*emission_tint[i] for i in range(4)]
    emissive_strength=float(get("scalar","Emissive Strength","EmissiveIntensity","Emissive Power",default=1))
    emissive=[value*emissive_strength if i<3 else value for i,value in enumerate(emissive)]
    blend=source_blend(effective.get("BlendMode"))
    runtime_blend=blend
    opacity=float(get("scalar","Opacity","Opacity Amount","Alpha",default=1))
    strategy="texture_and_linear_tint" if texture else "source_constant_colour" if color_value else "unresolved_shader_constant"
    evidence={"tint":selected("vector","Base Color Tint","Color Map Tint","Tint","TintColor"),"colour":color_value,"texture":texture_evidence}
    unlowered=[]
    if strategy=="unresolved_shader_constant":unlowered.append("cooked_constant_expression_graph_not_recovered; white is a declared fallback, not a recovered colour")
    if family=="hdr_emissive":
        parameter=selected("vector","Param")
        if parameter:
            emissive=rgba(parameter["value"])
            peak=max(emissive[:3])
            tint=[value/peak if peak>1 else value for value in emissive[:3]]+[1]
            strategy="hdr_emissive_normalized"
            evidence["emissive"]=parameter
            unlowered.append("HDR intensity is normalized to display range. Bloom is unavailable.")
    elif family=="godray":
        parameter=selected("vector","Param")
        if parameter:
            raw=rgba(parameter["value"])
            tint=raw[:3]+[1]
            emissive=[v*float(get("scalar","Color Rate",default=1)) if i<3 else v for i,v in enumerate(raw)]
            opacity=float(get("scalar","OpacityRate",default=1))
            strategy="source_godray_colour_opacity_proxy"
            evidence["emissive"]=parameter
            noise=[resource_path(value) for _,obj,values in chain for value in obj.get("ReferencedTextures",values.get("ReferencedDefaultTextures",[]))]
            noise=[path for path in noise if path and "noise" in path.lower() and (not art or path in art)]
            if noise:texture=noise[0]
            unlowered.extend(["source noise is used as static opacity; original panning/depth-fade remains unlowered",
                              "HDR godray brightness/bloom is approximated on PICA"])
    uv=rgba(get("vector","Texture Scale / Offset","TextureScaleOffset",default=[1,1,0,0]))
    rotation=float(get("scalar","Texture Rotation Angle",default=0))
    if rotation:unlowered.append("nonzero_texture_rotation_shader_units_unverified")
    if family=="stylized_rendering_system":
        unlowered.extend(["SRS view/light-dependent highlight/rim/shadow patterns are not a general fixed-pipeline shader",
                          "normal/specular/roughness inputs require baked or native lighting support"])
        if blend=="translucent":
            opacity=float(get("scalar","Opacity","Non-Highlight Opacity",default=1))
    for item in cache.get("ReferencedExternalCodeExpressionClasses",[]):
        name=item.get("ObjectName","")
        if any(word in name for word in ("EyeAdaptation","SceneDepth","PixelDepth","WorldPosition","ObjectRadius","ScreenPosition")):
            unlowered.append(name)
    if cache.get("bHasWorldPosition"):unlowered.append("world_position_dependent_expression")
    procedural=None
    if family=="board_eye":
        center=selected("vector","CenterColor")
        edge=selected("vector","EdgeColor")
        if center and edge:
            strategy="source_board_eye_colour_proxy"
            tint=[1,1,1,1]
            evidence["centre"]=center
            evidence["edge"]=edge
            procedural={"kind":"radial_eye","center":rgba(center["value"]),"edge":rgba(edge["value"])}
            unlowered=[item for item in unlowered if not item.startswith("cooked_constant_expression_graph_not_recovered")]
            unlowered.append("source view-normal/rich-layer/pupil/highlight/flow shader is represented by a static source-colour radial proxy, not a full shader evaluation")
    elif family=="board_halo":
        halo=selected("vector","HaloColor")
        if halo:
            strategy="source_board_halo_colour_proxy"
            tint=[1,1,1,1]
            evidence["halo"]=halo
            procedural={"kind":"radial_halo","colour":rgba(halo["value"]),"falloff":float(get("scalar","HaloFalloff",default=4))}
            unlowered=[item for item in unlowered if not item.startswith("cooked_constant_expression_graph_not_recovered")]
            unlowered.append("source screen-space/depth/time halo is represented by a static source-colour/falloff proxy")
    elif base_path.endswith(("/BaseM_ChromaKey","/BaseM_ChromaKeySimple")):
        strategy="original_media_texture"
        evidence["media_texture"]=resource_path(get("texture","Texture00","Texture",default=None))
        unlowered=[item for item in unlowered if not item.startswith("cooked_constant_expression_graph_not_recovered")]
        unlowered.append("runtime media/mouth/chroma/colour-grade source bindings are handled by the separate presentation layer")
    shader_evidence=compiled_evidence(str(props.folder.parent)) if hasattr(props,"folder") else {}
    if strategy=="unresolved_shader_constant":
        recovered=shader_evidence.get(base_path,{})
        constant=recovered.get("constant_colour")
        if constant:
            tint=list(constant["linear_rgba"])
            strategy="compiled_shader_constant_colour"
            evidence["compiled_colour"]={"dxbc_sha256":recovered["dxbc_sha256"],**constant}
            unlowered=[item for item in unlowered if not item.startswith("cooked_constant_expression_graph_not_recovered")]
    return {"source":package_path(reference),"status":"lowered_with_declared_limits" if unlowered else "lowered",
            "parent_chain":[path for path,_,_ in chain],"family":family,"parameters":parameters,
            "parameter_origins":origins,"texture":texture,"base_tint_linear":tint,
            "emissive_linear":emissive,"emissive_hdr_peak":max(emissive[:3]),
            "source_blend":blend,"runtime_blend":runtime_blend,"source_properties":effective,
            "opacity":max(0,min(1,opacity)),"alpha_test":float(effective.get("OpacityMaskClipValue",0.3333)),
            "two_sided":bool(effective.get("TwoSided",False)),"uv_scale":uv[:2],"uv_offset":uv[2:],
            "uv_rotation_shader_value":rotation,"strategy":strategy,"evidence":evidence,
            "procedural":procedural,
            "warnings":warnings,"unlowered_features":sorted(set(unlowered))}


def bake_material(image,recipe):
    """Apply source linear colour parameters, then encode the portable sRGB art."""
    procedural=recipe.get("procedural")
    if procedural:
        # Preserve source colours and expose the remaining view-dependent shader
        # limitation explicitly. These are fixed-pipeline proxies, not new art.
        y,x=np.mgrid[-1:1:64j,-1:1:64j]
        radius=np.sqrt(x*x+y*y).astype(np.float32)
        if procedural["kind"]=="radial_eye":
            weight=np.minimum(radius,1)[...,None]
            center=np.asarray(procedural["center"][:3],dtype=np.float32)
            edge=np.asarray(procedural["edge"][:3],dtype=np.float32)
            rgb=center[None,None,:]*(1-weight)+edge[None,None,:]*weight
            alpha=np.ones((64,64),np.float32)
        else:
            rgb=np.broadcast_to(np.asarray(procedural["colour"][:3],dtype=np.float32),(64,64,3))
            alpha=np.exp(-radius*radius*max(0,procedural["falloff"]))
            alpha*=np.maximum(0,1-radius)
        encoded=np.dstack((np.clip(linear_to_srgb(rgb),0,1),alpha))
        return Image.fromarray(np.rint(encoded*255).astype(np.uint8))
    pixels=np.asarray(image.convert("RGBA"),dtype=np.float32)/255
    rgb=srgb_to_linear(pixels[...,:3])
    tint=np.asarray(recipe["base_tint_linear"][:3],dtype=np.float32)
    rgb*=tint
    if recipe.get("strategy")=="source_godray_colour_opacity_proxy":
        alpha=np.mean(pixels[...,:3],axis=-1)*recipe.get("opacity",1)
        rgb=np.broadcast_to(tint,rgb.shape)
        return Image.fromarray(np.rint(np.concatenate((np.clip(linear_to_srgb(rgb),0,1),alpha[...,None]),axis=-1)*255).astype(np.uint8))
    if recipe.get("strategy") != "hdr_emissive_normalized":
        emission=np.asarray(recipe.get("emissive_linear",[0,0,0,0])[:3],dtype=np.float32)
        if recipe.get("source_properties",{}).get("ShadingModel","").endswith("MSM_Unlit") and np.any(emission>0):
            peak=max(1,float(emission.max()))
            rgb+=emission/peak
    rgb=np.clip(linear_to_srgb(np.clip(rgb,0,1)),0,1)
    alpha=pixels[...,3]*recipe.get("opacity",1)
    if recipe.get("runtime_blend") == "opaque":alpha=np.ones_like(alpha)
    result=np.concatenate((rgb,alpha[...,None]),axis=-1)
    return Image.fromarray(np.rint(result*255).astype(np.uint8))


def report_materials(folder):
    folder=Path(folder)
    props=Properties(folder/"properties")
    art=json.loads((folder/"catalog.json").read_bytes())["assets"]
    recipes={}
    for package in sorted(props.packages):
        for index,obj in enumerate(props.package(package)):
            if obj["Type"] in ("Material","MaterialInstanceConstant"):
                reference=f"{package}.{index}"
                recipes[reference]=lower_material(reference,props,art)
    report={"version":1,"count":len(recipes),"strategies":dict(Counter(r["strategy"] for r in recipes.values())),
            "source_blends":dict(Counter(r["source_blend"] for r in recipes.values())),
            "runtime_blends":dict(Counter(r["runtime_blend"] for r in recipes.values())),"materials":recipes}
    (folder/"scene/materials.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Original materials: {len(recipes)} recipes; {report['strategies']}")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT/".local/original-full")
    report_materials(parser.parse_args().assets)
