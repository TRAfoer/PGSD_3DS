"""Read the installed Windows PE icon resources and export the native 48px icon.

The original executable is read as data; it is never launched or modified.
Requires Pillow. No game textures or prototype icon converters are involved.
"""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import struct

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]


class Resources:
    def __init__(self, path):
        self.path, self.data = Path(path), Path(path).read_bytes()
        self.require(self.data[:2] == b"MZ", "Expected a Windows PE executable")
        offset, = self.read("<I", 0x3c)
        self.require(self.data[offset:offset+4] == b"PE\0\0", "Invalid PE signature")
        sections, = self.read("<H", offset+6)
        optional_size, = self.read("<H", offset+20)
        optional = offset+24
        magic, = self.read("<H", optional)
        self.require(magic in (0x10b,0x20b), "Unsupported PE optional header")
        directories = optional+(112 if magic == 0x20b else 96)
        resource_rva, resource_size = self.read("<II", directories+16)
        self.require(resource_rva and resource_size, "PE has no resources")
        self.sections = []
        for index in range(sections):
            size, va, raw_size, raw = self.read("<4I", optional+optional_size+index*40+8)
            self.sections.append((va,size,raw,raw_size))
        self.base = self.file_offset(resource_rva,16)
        self.resources = {}
        self.directory(0,[])

    @staticmethod
    def require(ok, detail):
        if not ok: raise ValueError(detail)

    def read(self, fmt, at):
        size = struct.calcsize(fmt)
        self.require(0 <= at <= len(self.data)-size, "Truncated PE structure")
        return struct.unpack_from(fmt,self.data,at)

    def file_offset(self, rva, size):
        for va, virtual_size, raw, raw_size in self.sections:
            if va <= rva < va+max(virtual_size,raw_size):
                delta=rva-va
                self.require(size <= raw_size-delta, "Resource exceeds raw PE section")
                self.require(raw+delta <= len(self.data)-size, "Truncated PE resource")
                return raw+delta
        raise ValueError("Resource RVA is outside PE sections")

    def directory(self, relative, parents):
        self.require(len(parents)<3, "Unexpected PE resource nesting")
        named, ids = self.read("<HH",self.base+relative+12)
        self.require(named+ids <= 16384, "Excessive PE resource directory")
        for i in range(named+ids):
            name, child = self.read("<II",self.base+relative+16+i*8)
            if name&0x80000000:
                at=self.base+(name&0x7fffffff)
                length, = self.read("<H",at)
                self.require(length <= 1024 and at+2+length*2 <= len(self.data), "Invalid resource name")
                name=self.data[at+2:at+2+length*2].decode("utf-16le")
            keys=parents+[name]
            if child&0x80000000:
                self.directory(child&0x7fffffff,keys)
            elif keys[0] in (3,14):
                self.require(len(keys)==3, "Unexpected icon resource path")
                rva,size,_,_=self.read("<4I",self.base+child)
                self.require(0<size<=16*1024*1024, "Unexpected icon resource size")
                at=self.file_offset(rva,size)
                key=tuple(keys)
                self.require(key not in self.resources, "Duplicate icon resource")
                self.resources[key]=self.data[at:at+size]


def groups(resources):
    result=[]
    for (kind,id,language),data in resources.resources.items():
        if kind!=14:continue
        row={"id":id,"language":language,"sha256":hashlib.sha256(data).hexdigest(),"frames":[],"valid":False}
        try:
            reserved,type,count=struct.unpack_from("<3H",data)
            if reserved or type!=1 or not 0<count<=128 or len(data)!=6+count*14:
                raise ValueError("Invalid RT_GROUP_ICON structure")
            for i in range(count):
                width,height,colours,_,planes,bits,size,icon_id=struct.unpack_from("<4B2HIH",data,6+i*14)
                key=(3,icon_id,language)
                if key not in resources.resources:
                    matches=[k for k in resources.resources if k[:2]==(3,icon_id)]
                    if len(matches)!=1:raise ValueError("Missing or ambiguous RT_ICON language")
                    key=matches[0]
                raw=resources.resources[key]
                if len(raw)!=size:raise ValueError(f"RT_ICON {icon_id} size mismatch: group {size}, resource {len(raw)}")
                row["frames"].append({"width":width or 256,"height":height or 256,"colours":colours,
                                      "planes":planes,"bits":bits,"bytes":size,"icon_id":icon_id,
                                      "language":key[2],"sha256":hashlib.sha256(raw).hexdigest()})
            row["valid"]=True
        except (ValueError,struct.error) as error:
            row["error"]=str(error)
        result.append(row)
    return result


def decode(resources, frame):
    raw=resources.resources[(3,frame["icon_id"],frame["language"])]
    header=struct.pack("<3H4B2H2I",0,1,1,frame["width"]%256,frame["height"]%256,
                       frame["colours"],0,frame["planes"],frame["bits"],len(raw),22)
    with Image.open(BytesIO(header+raw)) as image:
        return image.convert("RGBA")


def convert(game,out):
    game,out=Path(game).resolve(),Path(out).resolve()
    if game.is_file():paths=[game]
    else:
        shipping=sorted(game.glob(f"**/{game.name}-Win64-Shipping.exe"))
        launchers=[game/(game.name+".exe")] if (game/(game.name+".exe")).is_file() else []
        paths=shipping+launchers
    if not paths:raise ValueError("No original shipping executable or launcher found")
    sources,candidates=[],[]
    for path in paths:
        resource=Resources(path)
        catalog=groups(resource)
        sources.append({"file":str(path),"sha256":hashlib.sha256(resource.data).hexdigest(),"groups":catalog})
        for group in catalog:
            if not group["valid"]:continue
            for frame in group["frames"]:
                # Prefer the exact shipped 48px frame; never crop another asset.
                priority=(frame["width"]!=48 or frame["height"]!=48,
                          frame["width"]<48 or frame["height"]<48,
                          abs(frame["width"]-48)+abs(frame["height"]-48),-frame["bits"],len(sources)-1)
                candidates.append((priority,resource,group,frame))
    if not candidates:raise ValueError("No complete original icon group found")
    _,resource,group,frame=min(candidates,key=lambda x:x[0])
    image=decode(resource,frame)
    original_size=list(image.size)
    resized=image.size!=(48,48)
    if resized:image=image.resize((48,48),Image.Resampling.LANCZOS)
    out.mkdir(parents=True,exist_ok=True)
    target=out/"ICON.png"
    image.save(target)
    matching=[s["file"] for s in sources if any(f["sha256"]==frame["sha256"] for g in s["groups"] if g["valid"] for f in g["frames"])]
    report={"adapter":"read-only-original-PE-icon-1","sources":sources,
            "selected":{"file":str(resource.path),"group":group["id"],"language":group["language"],"frame":frame},
            "matching_executables":matching,"source_pixel_size":original_size,"resized":resized,
            "output":{"file":target.name,"size":[48,48],"sha256":hashlib.sha256(target.read_bytes()).hexdigest(),
                      "rgba_sha256":hashlib.sha256(image.tobytes()).hexdigest()},
            "notes":["Read PE RT_GROUP_ICON/RT_ICON as data; no original executable was run or changed.",
                     "Exact original 48px frame selected when available; no coin texture, crop or invented graphic."]}
    (out/"icon-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Original PC icon: group {group['id']}, frame {frame['icon_id']}, {original_size} ->48x48, resized={resized}; matching executables={len(matching)}")
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game",type=Path,help="Original installation directory or shipping PE executable")
    parser.add_argument("--out",type=Path,default=ROOT/".local/original-full")
    args=parser.parse_args();convert(args.game,args.out)
