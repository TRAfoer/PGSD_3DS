"""Offline, instance-aware lightmaps and vertex irradiance for the bar.

The original room has no cooked lightmaps. Trace against its converted triangles
in metres. Keep both sets of lights separate, including shadow flags and cones.
Bake chart UVs into the unused colour field of opaque architectural surfaces.
Other meshes stay instanced and get one small RGB multiplier stream per mode.
"""
from collections import Counter
import hashlib
import math
from pathlib import Path
import struct
import sys
import zlib

import numpy as np

from original_media import morton_order

SIZE=512
ATLAS=1
VERTEX_LIGHT=2
MODES=("Search","MainGame")
ROOT=Path(__file__).resolve().parents[2]


def dependencies():
    # Keep native build-time packages private to this checkout.
    sys.path.insert(0,str(ROOT/".local/lighting-python"))
    try:
        import xatlas
        from embreex.rtcore_scene import EmbreeScene
        from embreex.mesh_construction import TriangleMesh
    except ImportError as exc:
        raise RuntimeError("Install scene bake dependencies with python -m pip install --target .local/lighting-python -r tools/asset-converters/lighting-requirements.txt") from exc
    return xatlas,EmbreeScene,TriangleMesh


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1.e-8)


def dot(a,b):
    return np.einsum("ij,ij->i",a,b)


def get_rig(props,worlds,mode):
    world=next(w["name"] for w in worlds if w["name"].endswith("_Light_"+mode))
    lights=[]
    bloom=0.
    for index,obj in enumerate(props.package(world)):
        kind=obj["Type"]
        if kind not in ("SpotLightComponent","DirectionalLightComponent","SkyLightComponent","PostProcessVolume"):
            continue
        v=props.inherited(obj)
        if kind=="PostProcessVolume":
            post=v.get("Settings",{})
            if v.get("bUnbound") and post.get("bOverride_BloomIntensity"):
                bloom=post["BloomIntensity"]
            continue
        if not v.get("bVisible",True) or not v.get("bAffectsWorld",True) or v.get("AttachParent"):
            continue
        pos=v.get("RelativeLocation",{})
        rot=v.get("RelativeRotation",{})
        pitch,yaw=np.radians([rot.get(k,0) for k in ("Pitch","Yaw")])
        rgb=v.get("LightColor",{})
        colour=np.asarray([rgb.get(c,255) for c in "RGB"])/255
        lights.append(dict(source=f"{world}.{index}",kind=kind,
            xyz=[float(pos.get(c,0)*.01) for c in "XZY"],
            direction=[math.cos(pitch)*math.cos(yaw),math.sin(pitch),math.cos(pitch)*math.sin(yaw)],
            rgb=np.where(colour<.04045,colour/12.92,((colour+.055)/1.055)**2.4).tolist(),
            intensity=v.get("Intensity",1. if kind=="SkyLightComponent" else 8.),
            soft_radius=v.get("SoftSourceRadius",0)*.01,
            radius=v.get("AttenuationRadius",1000)*.01,shadows=v.get("CastShadows",True),
            inverse_square=v.get("bUseInverseSquaredFalloff",True),falloff=v.get("LightFalloffExponent",8),
            inner=v.get("InnerConeAngle",0),outer=v.get("OuterConeAngle",44)))
    if not lights:
        raise ValueError(f"No source lights in {world}")
    return dict(world=world,lights=lights,bloom=bloom)


def shadow_mask(scene,origins,directions):
    # Embree returns ray parameter t. The light sits at t=1, so geometry
    # *behind* a light cannot occlude it.
    dist=scene.run(np.ascontiguousarray(origins,np.float32),np.ascontiguousarray(directions,np.float32),query="DISTANCE")
    return dist>=.999


def ambient_visibility(scene,pos,normal,samples=16):
    # Deterministic cosine-weighted samples over the local hemisphere.
    tangent=unit(np.cross(normal,np.eye(3,dtype=np.float32)[np.argmin(abs(normal),axis=1)]))
    bitangent=np.cross(normal,tangent)
    ao=np.zeros(len(pos),np.float32)
    for j in range(samples):
        r=math.sqrt((j+.5)/samples)
        a=2.3999632297*j
        d=normal*math.sqrt(1-r*r)+tangent*(r*math.cos(a))+bitangent*(r*math.sin(a))
        dist=scene.run(np.ascontiguousarray(pos,np.float32),np.ascontiguousarray(d,np.float32),query="DISTANCE")
        ao+=np.clip(dist/.46,0,1)
    return ao/samples


def incident(scene,rig,pos,normal):
    result=np.zeros((len(pos),3),np.float32)
    for light in rig["lights"]:
        if light["kind"]=="SkyLightComponent": continue
        axis=np.float32(light["direction"])
        if light["kind"]=="DirectionalLightComponent":
            to_light=np.broadcast_to(-axis*45,pos.shape)
            power=np.maximum(0,normal@-axis)*light["intensity"]
        else:
            to_light=np.float32(light["xyz"])-pos
            d2=np.maximum(.0064,dot(to_light,to_light))
            d=d2**.5
            cosine=-(to_light@axis)/d
            wide=math.cos(math.radians(min(89.9,light["outer"])))
            narrow=math.cos(math.radians(min(89.8,light["inner"])))
            cone=np.clip((cosine-wide)/max(.0001,narrow-wide),0,1)**2
            radial=np.minimum(1,d2/(light["radius"]**2))
            falloff=(1-radial**2)**2/d2 if light["inverse_square"] else (1-radial)**light["falloff"]
            power=light["intensity"]*falloff*cone*np.clip(dot(normal,to_light)/d,0,1)
        keep=np.flatnonzero(power>.005)
        if not len(keep): continue
        if light["shadows"] and light["soft_radius"]>0:
            # Sample the emitter disk. A centre ray alone places the large
            # cabinet spotlight in the shadow of its own narrow shelf edge.
            tangent=unit(np.cross(axis,np.eye(3,dtype=np.float32)[np.argmin(abs(axis))]))
            other=np.cross(axis,tangent)
            vis=np.zeros(len(keep),np.float32)
            for j in range(12):
                theta=2.3999632297*j
                radius=light["soft_radius"]*math.sqrt((j+.5)/12)
                delta=radius*(tangent*math.cos(theta)+other*math.sin(theta))
                vis+=shadow_mask(scene,pos[keep],to_light[keep]+delta)
            power[keep]*=vis/12
        elif light["shadows"]:
            keep=keep[shadow_mask(scene,pos[keep],to_light[keep])]
        result[keep]+=power[keep,None]*np.float32(light["rgb"])
    return result


def chart_samples(xy,triangles,positions,normals):
    """Barycentric samples at texel centres. Thin slivers retain an edge sample."""
    points=[];vectors=[];indexes=[]
    for tri in triangles:
        t=xy[tri]*SIZE-.5
        lo=np.maximum(0,np.floor(t.min(axis=0)).astype(int))
        hi=np.minimum(SIZE-1,np.ceil(t.max(axis=0)).astype(int))
        a,b=t[1]-t[0],t[2]-t[0]
        det=a[0]*b[1]-a[1]*b[0]
        if abs(det)<1.e-7: continue
        y,x=np.mgrid[lo[1]:hi[1]+1,lo[0]:hi[0]+1]
        dx=x.ravel()-t[0,0];dy=y.ravel()-t[0,1]
        u=(dx*b[1]-dy*b[0])/det
        v=(a[0]*dy-a[1]*dx)/det
        w=np.stack([1-u-v,u,v],axis=1)
        valid=(w>=-1.e-5).all(axis=1)
        if not valid.any():
            j=w.min(axis=1).argmax()
            valid[j]=True
            w[j]=np.maximum(0,w[j]);w[j]/=w[j].sum()
        points.append(w[valid]@positions[tri])
        vectors.append(w[valid]@normals[tri])
        indexes.append((x+y*SIZE).ravel()[valid])
    return np.concatenate(indexes),np.concatenate(points),unit(np.concatenate(vectors))


def atlas_uvs(xatlas,entries,out,batches):
    atlas=xatlas.Atlas()
    for item in entries:
        # The counter needs more texels per metre for shadows of small props.
        scale=2.4 if item["name"]=="SM_Table01" else 1.
        if item["gallery"]=="wall": scale=2.5
        if item["gallery"]=="picture": scale=3.2
        atlas.add_mesh(np.ascontiguousarray(item["pos"]*scale,np.float32),item["idx"].astype(np.uint32))
    pack=xatlas.PackOptions()
    pack.padding=3
    pack.resolution=SIZE
    atlas.generate(pack_options=pack)
    if atlas.atlas_count!=1: raise ValueError("Expected a single non-overlapping lighting atlas")
    for k,item in enumerate(entries):
        remap,triangles,uv=atlas[k]
        if len(remap)>65535 or not np.array_equal(remap[triangles],item["idx"]):
            raise ValueError("UV1 split changed source triangle order")
        if not np.isfinite(uv).all() or uv.min()<0 or uv.max()>1: raise ValueError("Invalid atlas UV")
        # Quantize *before* sampling. These two signed shorts are loaded as
        # texcoord1 instead of the unused all-white vertex colour attribute.
        packed_uv=np.rint(uv*32767).astype("<i2")
        verts=item["verts"][remap].copy()
        verts["colour"]=packed_uv.view(np.uint8).reshape(-1,4)
        packed=struct.pack("<II",len(verts),triangles.size)+verts.tobytes()+triangles.astype("<u2").tobytes()
        batch=batches[item["mesh"]]
        batch["id"]=hashlib.sha256(packed).hexdigest()[:16]
        batch["vertices"]=len(verts)
        (out/"mesh"/(batch["id"]+".p3m")).write_bytes(packed)
        item["samples"]=chart_samples(packed_uv.astype(float)/32767,triangles,item["pos"][remap],item["normal"][remap])
    return atlas.chart_count


def tile_rgb8(pixels):
    # PICA reads BGR bytes and stores the highest texture V first, like UV0.
    out=np.empty((SIZE*SIZE,3),np.uint8)
    out[morton_order(SIZE,SIZE)]=pixels[::-1].reshape(-1,3)[:,::-1]
    return out.tobytes()


def grade(ao,direct,normal,sky,styles,points):
    # Display-referred multipliers calibrated against the supplied bar views.
    # The direct pass rolls off into highlights, retaining a low purple fill.
    up=normal[:,1:2]
    ambient=np.array([.36,.266,.35],np.float32)*(1+.12*up)
    ambient*=sky*(.40+.60*ao[:,None])
    # The reflected fill falls off towards the vaulted ceiling.
    ambient*=1-.65*np.clip((points[:,1:2]-2.35)/1.45,0,1)
    light=direct*styles[:,3:]
    shoulder=1.72
    offset=ambient**2.2
    gain=(offset+light/(1+light/shoulder**2.2))**(1/2.2)
    # The stylized custom-depth surfaces retain their base tint in shadows.
    gain*=styles[:,:3]
    return gain


def grille_visibility(scene,pos,direction,radius):
    # The light is embedded in the horizontal rail. End shadow rays
    # 27 cm before its centre, between the rail and the vertical grille.
    # Sub-centimetre samples soften edges without erasing the grille.
    end=1-.27/(-direction[:,2:3])
    lit=np.zeros((len(pos),1),np.float32)
    for shift in (-radius,0,radius):
        lit+=shadow_mask(scene,pos,(direction+np.float32([shift,0,0]))*end)[:,None]
    return lit/3


def gallery_light(scene,rig,entries,points,norm,colour):
    """Resolve the reflected sky and the cabinet's shadow across the gallery."""
    lamp=next((l for l in rig["lights"] if l["source"].endswith("_Light_Search.46")),None)
    for item in entries:
        role=item["gallery"]
        if not role: continue
        span=item["slice"]
        p=points[span]
        if role=="glass":
            # The mirror's diffuse tint is black. Approximate the smooth
            # reflected room in the two reference views on the neutral
            # (104,105,104) map, independently of cabinet occlusion.
            height=(p[:,1:2].max()-p[:,1:2])/np.ptp(p[:,1])
            reflection=item["reflection"]/.33
            colour[span]=reflection*(np.float32([.215,.137,.195])+height*np.float32([.73,.56,.69]))
            continue
        if not lamp: continue
        direction=np.float32(lamp["xyz"])-p
        distance=np.linalg.norm(direction,axis=1,keepdims=True)
        to_lamp=direction/distance
        x=np.abs(p[:,0:1])
        y=p[:,1:2]
        cosine=np.clip(dot(norm[span],to_lamp)[:,None],0,1)
        # Match the custom-depth wall's cel shading and the distinct lit
        # response of the painted surfaces and the bronze relief.
        if role=="wall":
            fill=np.float32([.25,.19,.294])
            key=np.float32([.29,.219,.275])
            gain=fill+(grille_visibility(scene,p,direction,.0035)>0)*key
            gain*=1-.16*np.clip((1.6-x)/.99,0,1)
        else:
            axis=np.float32(lamp["direction"])
            wide=math.cos(math.radians(lamp["outer"]))
            cone=np.clip((-to_lamp@axis[:,None]-wide)/(1-wide),0,1)
            radial=np.minimum(1,distance/lamp["radius"])
            power=(lamp["intensity"]*cosine*(1-radial**4)**2*(cone/distance)**2)
            light=power*np.float32(lamp["rgb"])
            if role=="bronze":
                # Model the copper highlight with a narrower lobe than the
                # broad diffuse light on the paintings. Preserve dark relief.
                gain=.09+np.sqrt(light*.015)*(.56+.44*cosine**2)*np.float32([1.15,1.20,1.18])
                gain*=.44+.56*grille_visibility(scene,p,direction,.005)
                gain*=1-.84*np.clip((y-3.02)/.46,0,1)
            else:
                gain=.022+grille_visibility(scene,p,direction,.002)*np.sqrt(light*.022)*np.float32([1.,.97,1.04])
        # Upper cornice and outer bays receive very little reflected fill.
        fade_top=1-.97*np.clip((y-3.40)/.27,0,1)
        fade_side=1-.72*np.clip((x-2.71)/1.69,0,1)
        fade_base=1-.16*np.clip((1.97-y)/.32,0,1)
        colour[span]=gain*fade_top*fade_side*fade_base


def bake(out,props,lods,worlds,instances,batches,textures,vertex):
    from scipy.ndimage import distance_transform_edt
    xatlas,Scene,TriangleMesh=dependencies()
    rigs=[get_rig(props,worlds,mode) for mode in MODES]
    counts=Counter(i["mesh"] for i in instances)
    entries=[];casters=[];faces=[];offset=0
    for index,inst in enumerate(instances):
        if not inst["flags"]&6 or inst["flags"]&1: continue
        mesh=inst["mesh"]
        batch=batches[mesh]
        material=batch["material"]
        if material&0x80000000: continue
        texture=textures[material&0x07ffffff]
        recipe=texture["recipe"]
        name=batch["source"].rsplit("/",1)[-1]
        tex=(texture["source"] or "").rsplit("/",1)[-1]
        if tex.startswith("T_FAM_") or recipe["family"] in ("board_eye","board_halo","godray"): continue
        data=(out/"mesh"/(batch["id"]+".p3m")).read_bytes()
        n=batch["vertices"]
        verts=np.frombuffer(data,vertex,n,8)
        idx=np.frombuffer(data,"<u2",batch["indices"],8+n*vertex.itemsize).reshape(-1,3)
        matrix=np.asarray(inst["matrix"],np.float32)
        pos=verts["position"]@matrix[:3,:3].T+matrix[:3,3]
        with np.load(out/lods["meshes"][batch["source"]]["file"]) as src:
            start=batch["first_index"]
            source_ids=np.unique(src["indices"][start:start+idx.size])
            normals=src["normal"][source_ids,:3][:,[0,2,1]]
        normal=unit(normals@np.linalg.pinv(matrix[:3,:3]))
        v=props.inherited(props.package(inst["world"])[inst["export"]])
        emission=recipe["family"]=="hdr_emissive"
        bottles=tex.startswith(("T_Center","T_SideBottle"))
        if (not emission and not bottles and not material&0x60000000 and
              v.get("CastShadow",True) and inst["flags"]&6==6 and not inst["flags"]&8):
            casters.append(pos);faces.append(idx.astype(np.int32)+offset);offset+=len(pos)
        lightmap=(counts[mesh]==1 and n<1400 and batch["radius"]>.95 and
                  name.startswith(("SM_Wall01","SM_Wall02","SM_Table01","SM_TableMat","SM_Partition01","SM_Floor01","SM_Backroom01","SM_Ceilingarch01"))
                  and not material&0x60000000 and np.all(verts["colour"]==255))
        style=(1.,1.,1.)
        if bottles: style=(1.82,1.65,1.98)
        elif name=="SM_TableMat": style=(.56,.48,.53)
        elif name=="SM_Table01": style=(.91,.80,.78)
        elif name=="SM_Door01": style=(.83,.80,.88)
        elif name=="SM_Door02": style=(.45,.41,.35)
        elif name=="SM_FruitBowl01": style=(.55,.59,.56)
        elif "Shelf" in name or "Relief" in name: style=(1.08,.9,1.)
        elif "Knight" in name: style=(1.58,1.46,1.66)
        elif tex.startswith("Book_"): style=(1.25,1.07,1.)
        elif recipe["family"]=="generic": style=(.81,.78,.86)
        # Distinguish custom-depth cel shading from lit PBR props. The UE
        # postprocess uses different light response on the two paths.
        cel=v.get("bRenderCustomDepth",False) or recipe["family"]=="stylized_rendering_system"
        exposure=.00042 if cel or bottles else .0032
        if not cel and (tex.startswith("Book_") or "Gramophone" in name):
            exposure=.089
        if name=="SM_Floor01": exposure=.006
        style=(*style,exposure)
        gallery=None
        if name=="SM_Wall01" and tex=="T_ConcreteWall01_C": gallery="wall"
        if name=="SM_OvalMirrorFrame01":
            gallery="glass" if recipe.get("lighting_path")=="mirror_reflection" else "bronze"
        entries.append(dict(index=index,mesh=mesh,name=name,tex=tex,verts=verts,idx=idx,pos=pos,normal=normal,
                            gallery=gallery,reflection=recipe["parameters"]["scalar"].get("Reflection",0),
                            atlas=lightmap,style=style,emission=recipe["emissive_linear"][:3] if emission else None))
    wall=next((item["pos"] for item in entries if item["gallery"]=="wall"),None)
    if wall is not None:
        for item in entries:
            if not item["name"].startswith("SM_Picture"): continue
            centre=item["pos"].mean(axis=0)
            if np.all(centre>=wall.min(axis=0)-.10) and np.all(centre<=wall.max(axis=0)+.10):
                if counts[item["mesh"]]!=1: raise ValueError("Gallery frames need independent UV1")
                item.update(atlas=True,gallery="picture")
    mapped=[item for item in entries if item["atlas"]]
    if not mapped or not faces: raise ValueError("No mapped room surfaces or shadow casters")
    charts=atlas_uvs(xatlas,mapped,out,batches)
    scene=Scene()
    geometry=TriangleMesh(scene,np.ascontiguousarray(np.concatenate(casters),np.float32),np.concatenate(faces))
    points=[];normals=[];styles=[];cursor=0
    for item in entries:
        if item["emission"] is not None: continue
        if item["atlas"]: _,pos,norm=item["samples"]
        else: pos,norm=item["pos"],item["normal"]
        points.append(pos);normals.append(norm)
        styles.append(np.broadcast_to(item["style"],(len(pos),4)))
        item["slice"]=slice(cursor,cursor+len(pos));cursor+=len(pos)
    norm=np.asarray(np.concatenate(normals),np.float32)
    points=np.asarray(np.concatenate(points),np.float32)+norm*.0035
    styles=np.asarray(np.concatenate(styles),np.float32)
    print(f"Baking {len(points):,} samples on {len(entries)} placements, {charts} UV charts",flush=True)
    ao=ambient_visibility(scene,points,norm)
    streams=[];maps=[]
    for rig in rigs:
        direct=incident(scene,rig,points,norm)
        sky=sum(l["intensity"] for l in rig["lights"] if l["kind"]=="SkyLightComponent")
        colour=grade(ao,direct,norm,sky,styles,points)
        gallery_light(scene,rig,entries,points,norm,colour)
        image=np.zeros((SIZE*SIZE,3),np.uint8)
        coverage=np.zeros(SIZE*SIZE,bool)
        stream=[]
        for item in entries:
            if item["emission"] is not None:
                hdr=np.float32(item["emission"])
                display=np.minimum(1,1.055*((hdr*.13)/(1+hdr*.13))**(1/2.4)-.055)
                base=np.maximum(.001,1.055*(hdr/hdr.max())**(1/2.4)-.055)
                rgb=display/base
            else: rgb=colour[item["slice"]]
            enc=np.rint(np.clip(rgb*.5,0,1)*255).astype(np.uint8)
            if item["atlas"]:
                idx=item["samples"][0]
                coverage[idx]=True;image[idx]=enc
            else:
                v=item["verts"]["colour"].copy()
                v[:,:3]=np.rint(v[:,:3].astype(np.float32)*enc/255).astype(np.uint8)
                stream.append(v.tobytes())
        nearest=distance_transform_edt(~coverage.reshape(SIZE,SIZE),return_distances=False,return_indices=True)
        image=image.reshape(SIZE,SIZE,3)[tuple(nearest)]
        maps.append(tile_rgb8(image))
        streams.append(b"".join(stream))
        rig["texels"]=int(coverage.sum())
        rig["irradiance_p50_p90_p99"]=np.percentile(direct,[50,90,99],axis=0).tolist()
    kind=np.zeros(len(instances),"<u4")
    for item in entries:
        kind[item["index"]]=ATLAS if item["atlas"] else VERTEX_LIGHT
    payload=kind.tobytes()+b"".join(maps+streams)
    header=struct.pack("<8s4I2f",b"PGLIT001",len(instances),SIZE,len(streams[0])//4,zlib.crc32(payload),
                       *[rig["bloom"] for rig in rigs])
    report=dict(format="PGLIT001",rigs=rigs,mode_order=MODES,atlas_size=SIZE,charts=charts,
                atlas_instances=[i["index"] for i in mapped],vertex_instances=int((kind==VERTEX_LIGHT).sum()),
                gallery={role:[i["index"] for i in entries if i["gallery"]==role]
                         for role in ("wall","picture","bronze","glass")},
                shadow_triangles=sum(len(f) for f in faces),ao_samples=16,ao_radius_m=.46,
                ao_p10_p50_p90=np.percentile(ao,[10,50,90]).tolist(),
                linear_bytes=2*(len(streams[0])+len(maps[0])),sha256=hashlib.sha256(header+payload).hexdigest())
    return header+payload,report
