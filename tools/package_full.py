"""Package only converted runtime assets and verify the complete local SD image."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED,ZIP_STORED

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT / "build/full"
PREFIX="3ds/PGSD_3DS/"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def runtime_files(assets):
    files=set()
    audio=json.loads((assets / "audio/index.json").read_bytes())
    files.add("audio/catalog.bin")
    for record in audio["records"]:
        filename=record.get("file",f"{record['id']:04d}.pcm")
        files.add("audio/"+Path(filename).name)
    media=json.loads((assets / "media/index.json").read_bytes())
    files.add("media/catalog.bin")
    files.update("media/"+record["file"] for record in media["clips"])
    scene=json.loads((assets / "scene/runtime-report.json").read_bytes())
    files.add("scene/scene.bin")
    files.add("scene/outlines.bin")
    files.update("scene/mesh/"+record["id"]+".p3m" for record in scene["batches"])
    files.update("scene/texture/"+record["id"]+".pgt" for record in scene["textures"])
    sprites=json.loads((assets / "sprites/sprite-catalog.json").read_bytes())
    files.add("sprites/sprites.bin")
    files.add("sprites/cups.bin")
    files.add("drinks/drinks.bin")
    files.add("environment/environment.bin")
    player=json.loads((assets / "player/catalog.json").read_bytes())
    files.add("player/player.bin")
    files.update("player/"+output["file"] for array in player["arrays"].values() for output in array["outputs"])
    files.update("sprites/"+record["file"] for record in sprites["pages"])
    files.update(("events/index.bin","events/animations.bin"))
    images=json.loads((assets / "ui/images/manifest.json").read_bytes())
    files.add("ui/images/index.bin")
    files.update("ui/images/"+record["file"] for record in images["entries"].values())
    index=(assets / "events/index.bin").read_bytes()
    magic,count,size=struct.unpack_from("<8sII",index)
    if magic!=b"PGSDEVI1" or size!=180 or len(index)!=16+count*size:
        raise ValueError("Invalid event index")
    for i in range(count):
        filename=index[16+i*size+160:16+(i+1)*size].split(b"\0",1)[0].decode("ascii")
        if len(filename)!=16 or not all(c in "0123456789abcdef" for c in filename):
            raise ValueError("Invalid converted event filename")
        files.add("events/scripts/"+filename+".evb")
    for name in files:
        path=assets / name
        if not path.is_file() or path.is_symlink() or path.resolve().is_relative_to(assets.resolve()) is False:
            raise ValueError(f"Missing converted runtime asset: {name}")
    return sorted(files)


def package(assets,dual_menu=False,battle_touch=False):
    output=BUILD / "checks/dual-touch" if battle_touch else BUILD / "checks/dual-menu" if dual_menu else BUILD
    app=output / "PGSD_3DS.3dsx"
    data=app.read_bytes()
    if data[:4]!=b"3DSX":
        raise ValueError("Invalid full-mode 3DSX")
    icon,size,romfs=struct.unpack_from("<III",data,32)
    if data[icon:icon+size]!=(output / "arm/app.smdh").read_bytes() or romfs>=len(data):
        raise ValueError("Incorrect full-mode metadata")
    if (dual_menu or battle_touch) and (b"PGSDWG02" not in data[romfs:] or b"PGSD lower=1" not in data[:romfs]):
        raise ValueError("Dual-menu program and widget layout must be packaged together")
    if battle_touch and b"lcd_battle" not in data[:romfs]:
        raise ValueError("Missing experimental touch panel")
    # Sprite page coordinates must match the HD pages installed on the SD card.
    for relative in ("audio/catalog.bin","media/catalog.bin","sprites/sprites.bin","sprites/cups.bin"):
        if (assets / relative).read_bytes() not in data[romfs:]:
            raise ValueError(f"Missing embedded full catalogue: {relative}")
    files=runtime_files(assets)
    if battle_touch:
        root=assets/"runtime"
        index=(root/"files.json").read_bytes()
        stamp=b"PGSD-SD1-"+hashlib.sha256(index).hexdigest().encode()
        if (root/"runtime.id").read_bytes()!=stamp or stamp not in data[romfs:]:
            raise ValueError("3DSX and SD payloads are from different builds")
        if len(data)>8*1024*1024:
            raise ValueError("Touch program unexpectedly includes bulk assets")
        for name,expected in json.loads(index).items():
            path=root/name
            if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink() or digest(path)!=expected:
                raise ValueError(f"Invalid external runtime payload: {name}")
            files.append("runtime/"+name)
        files.extend(("runtime/runtime.id","runtime/files.json"))
    manifest={PREFIX+app.name:{"size":len(data),"sha256":hashlib.sha256(data).hexdigest()}}
    for relative in files:
        path=assets / relative
        manifest[PREFIX+"assets/"+relative]={"size":path.stat().st_size,"sha256":digest(path)}
    target=output / ("PGSD_3DS_Dual_Menu_SD.zip" if dual_menu else "PGSD_3DS_Full_SD.zip")
    if battle_touch:target=output / "PGSD_3DS_Dual_Touch_SD.zip"
    temp=target.with_suffix(".zip.tmp")
    with ZipFile(temp,"w",allowZip64=True) as archive:
        archive.writestr(ZipInfo(PREFIX+app.name),data,compress_type=ZIP_DEFLATED,compresslevel=6)
        for relative in files:
            path=assets / relative
            # Movie frames are already independently compressed for streaming.
            compression=ZIP_STORED if relative.endswith(".m3d") else ZIP_DEFLATED
            info=ZipInfo(PREFIX+"assets/"+relative)
            info.compress_type=compression
            with path.open("rb") as source,archive.open(info,"w",force_zip64=True) as member:
                while block:=source.read(1024*1024):
                    member.write(block)
        archive.writestr(PREFIX+"asset-manifest.json",json.dumps(manifest,indent=2)+"\n")
    with ZipFile(temp) as archive:
        expected=set(manifest)|{PREFIX+"asset-manifest.json"}
        if set(archive.namelist())!=expected:
            raise ValueError("Unexpected full SD archive entries")
        for name,record in manifest.items():
            with archive.open(name) as stream:
                actual=hashlib.file_digest(stream,"sha256").hexdigest()
            if actual!=record["sha256"]:
                raise ValueError(f"Archive content mismatch: {name}")
    temp.replace(target)
    (output / "asset-manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf8")
    report={p.name:{"size":p.stat().st_size,"sha256":digest(p)} for p in (app,target)}
    report["runtime_assets"]={"files":len(files),"bytes":sum(r["size"] for n,r in manifest.items() if "/assets/" in n)}
    (output / "manifest.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(f"Verified full SD archive: {len(files)} runtime files, {target.stat().st_size:,} bytes")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets",type=Path,default=ROOT / ".local/original-full")
    variant=parser.add_mutually_exclusive_group()
    variant.add_argument("--dual-menu",action="store_true",help="Package the optional dual-screen build separately")
    variant.add_argument("--battle-touch",action="store_true",help="Package the experimental touch build separately")
    args=parser.parse_args()
    package(args.assets.resolve(),args.dual_menu,args.battle_touch)
