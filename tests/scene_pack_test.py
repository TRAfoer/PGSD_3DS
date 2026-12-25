"""Check the native scene's index ABI, original transforms and material byte layout."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest
import zlib

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "tools/asset-converters"))
from scene_pack import CONVERT, MIRROR_FINISH, SEARCH_BILLBOARD, VERTEX, main_camera


class Coordinates(unittest.TestCase):
    def test_centimetres_and_axes(self):
        self.assertEqual(VERTEX.itemsize,24)
        np.testing.assert_array_equal(CONVERT @ [100,200,300,1],[100,300,200,1])
        np.testing.assert_allclose(CONVERT@CONVERT,np.eye(4))

    def test_camera_uses_original_profile(self):
        source={"eye":[0,40,170],"target":[0,-160,170],"fov_horizontal":70}
        eye,target,fov,_=main_camera({"camera_profiles":{"match":source}})
        np.testing.assert_allclose(eye,[0,1.7,.4])
        np.testing.assert_allclose(target,[0,1.7,-1.6])
        self.assertTrue(42<fov<44)


def check_assets(folder):
    report=json.loads((folder / "runtime-report.json").read_text(encoding="utf8"))
    header=struct.Struct("<8sIIII20f")
    mesh=struct.Struct("<24sIII4f")
    instance=struct.Struct("<III16f")
    texture=struct.Struct("<24sII")
    data=(folder / "scene.bin").read_bytes()
    magic,meshes,instances,textures,worlds,*_=header.unpack_from(data)
    assert magic in (b"PGSCN005",b"PGSCN006") and magic.decode()==report["format"]
    lods=json.loads((folder/"lods/manifest.json").read_bytes())["meshes"] if report["lod"] else {}
    assert (meshes,instances,textures)==tuple(len(report[k])for k in ("batches","instances","textures"))
    end=header.size+mesh.size*meshes+instance.size*instances+texture.size*textures+164*worlds+28
    if magic==b"PGSCN006":
        light=report["lighting"]
        assert hashlib.sha256(data[end:]).hexdigest()==light["sha256"]
        ident,count,side,n,crc,*bloom=struct.unpack_from("<8s4I2f",data,end)
        assert ident==b"PGLIT001" and count==instances and side==512 and 0<n<=524288
        np.testing.assert_allclose(bloom,[rig["bloom"] for rig in light["rigs"]])
        assert light["mode_order"]==["Search","MainGame"] and len(light["rigs"])==2
        assert all(rig["lights"] and rig["texels"]>0 for rig in light["rigs"])
        assert zlib.crc32(data[end+32:])==crc
        kind=np.frombuffer(data,"<u4",count,end+32)
        assert kind.max()<=2 and np.flatnonzero(kind==1).tolist()==light["atlas_instances"]
        assert sum(report["batches"][i["mesh"]]["vertices"] for i,k in zip(report["instances"],kind) if k==2)==n
        assert np.sum(kind==2)==light["vertex_instances"]
        off=end+32+4*count
        assert len(data)==off+light["linear_bytes"]==off+side*side*6+n*8
        atlases=np.frombuffer(data,"u1",side*side*6,off).reshape(2,-1,3)
        assert np.mean(np.any(atlases[0]!=atlases[1],axis=1))>.01
        assert all(np.ptp(atlas)>60 for atlas in atlases)
        gallery=light["gallery"]
        assert sorted(gallery["glass"]+gallery["bronze"])==[
            j for j,i in enumerate(report["instances"]) if i["flags"]&MIRROR_FINISH]
        assert all(kind[j]==1 for j in gallery["picture"]+gallery["wall"])
        assert len(gallery["picture"])==16 and len(gallery["glass"])==len(gallery["bronze"])==1
        assert len({report["instances"][j]["mesh"] for j in gallery["picture"]})==len(gallery["picture"])
        glass=report["batches"][report["instances"][gallery["glass"][0]]["mesh"]]
        tex=report["textures"][glass["material"]&0x07ffffff]
        assert tex["recipe"]["lighting_path"]=="mirror_reflection"
        assert any((folder/"texture"/(tex["id"]+".pgt")).read_bytes()[8:])
        portraits=np.flatnonzero([i["flags"]&SEARCH_BILLBOARD for i in report["instances"]])
        assert len(portraits)==1 and kind[portraits[0]]==0
        plane=report["instances"][portraits[0]]
        assert plane["world"].endswith("/LV_Sandbox_SearchMode_Fam") and plane["flags"]&6==4
        material=report["batches"][plane["mesh"]]["material"]
        tex=report["textures"][material&0x07ffffff]
        assert tex["source"].endswith("/T_FAM_STAND1_I_TYPEA") and material&0x10000000
        if report["texture_limit"]>=256: assert (tex["width"],tex["height"])==(512,1024)
        for i,k in zip(report["instances"],kind):
            b=report["batches"][i["mesh"]]
            if b["material"]==0x80000000: assert k==0
            if k==1:
                raw=(folder/"mesh"/(b["id"]+".p3m")).read_bytes()
                coords=np.ndarray((b["vertices"],2),"<i2",raw,28,(24,2))
                assert coords.min()>=0 and np.ptp(coords)>0
        print(f"PASS: {len(light['atlas_instances'])} mapped surfaces, {light['vertex_instances']} vertex-lit draws, two independent light rigs")
    else:
        assert len(data)==end
    scene=json.loads((folder/"scene-catalog.json").read_bytes())
    eye,target,fov,_=main_camera(scene,"match_near" if "match_near" in scene.get("camera_profiles",{}) else "match")
    np.testing.assert_allclose(struct.unpack_from("<7f",data,end-28),[*eye,*target,fov],atol=1e-5)
    if "match_near" in scene.get("camera_profiles",{}):
        assert any(w["name"].endswith("/LV_Sandbox_Opening_Env") and w["mask"]==6 for w in report["worlds"])
    at=header.size
    for batch in report["batches"]:
        ident,nv,ni,material,*_=mesh.unpack_from(data,at);at+=mesh.size
        assert nv==batch["vertices"] and ni==batch["indices"] and ni%3==0 and 0<nv<=65535
        assert (material&0x07ffffff)<textures or material==0x80000000
        name=ident.rstrip(b"\0").decode()
        raw=(folder / "mesh" / (name+".p3m")).read_bytes()
        assert len(raw)==8+nv*24+ni*2 and struct.unpack_from("<II",raw)==(nv,ni)
        vertices=np.frombuffer(raw,VERTEX,count=nv,offset=8)
        indices=np.frombuffer(raw,"<u2",count=ni,offset=8+nv*24)
        assert indices.max()<nv and np.isfinite(vertices["position"]).all() and np.isfinite(vertices["uv"]).all()
        if lods:
            with np.load(folder/lods[batch["source"]]["file"]) as src:
                start=batch["first_index"]
                source_idx=src["indices"][start:start+ni]
                uv=src["uv"]
                if uv.ndim==3: uv=uv[:,0,:]
                np.testing.assert_allclose(vertices["uv"][indices],
                    uv[source_idx]*batch["uv_scale"]+batch["uv_offset"],atol=1e-6)
                np.testing.assert_allclose(vertices["position"][indices],
                    src["position"][source_idx][:,[0,2,1]]*.01,atol=1e-6)
    for record in report["instances"]:
        mid,flags,world,*matrix=instance.unpack_from(data,at);at+=instance.size
        assert mid<meshes and 0<=flags<=63 and world<worlds
        assert (mid,flags,world)==(record["mesh"],record["flags"],record["world_id"])
        np.testing.assert_allclose(np.array(matrix).reshape(4,4),record["matrix"],rtol=1e-6,atol=1e-6)
    for record in report["textures"]:
        ident,w,h=texture.unpack_from(data,at);at+=texture.size
        name=ident.rstrip(b"\0").decode()
        raw=(folder / "texture" / (name+".pgt")).read_bytes()
        levels=min(w,h).bit_length()-3
        assert levels==record["levels"]
        rgb565=record.get("format")=="RGB565"
        if rgb565: assert magic==b"PGSCN006"
        assert struct.unpack_from("<II",raw)==(w|(rgb565<<31),h) and len(raw)==8+sum(w*h*2>>(2*i) for i in range(levels))
    print(f"PASS: {meshes} native batches, {instances} original scene draws, {textures} material textures")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--assets",type=Path)
    args,remaining=parser.parse_known_args()
    if args.assets:
        check_assets(args.assets)
    else:
        unittest.main(argv=[sys.argv[0]]+remaining)
