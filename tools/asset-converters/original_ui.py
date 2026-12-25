"""Pack all original UI/card artwork for the native renderer without redrawing it."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import re

from PIL import Image, ImageOps
from original_media import tile_rgba4
from original_properties import Properties

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "/Game/Bacchus/Art/"
ALIASES = {
    "button.normal":"UI/Daialogue/Bacchus_GUI_05_AcceptBUTTON_psd/Bacchus_GUI_05_AcceptBUTTON_Base_Button_Normal",
    "button.focus":"UI/Daialogue/Bacchus_GUI_05_AcceptBUTTON_psd/Bacchus_GUI_05_AcceptBUTTON_Base_Button_Hovered",
    "button.pressed":"UI/Daialogue/Bacchus_GUI_05_AcceptBUTTON_psd/Bacchus_GUI_05_AcceptBUTTON_Base_Button_Pressed",
    "dialogue.main":"UI/Daialogue/Bacchus_GUI_01_DaialogueBASE-01_psd/Bacchus_GUI_01_DaialogueBASE-01_DialogueBox",
    "dialogue.sub":"UI/Daialogue/Bacchus_GUI_02_DaialogueSUB_psd/Bacchus_GUI_02_DaialogueSUB_DialogueBox_sub",
    "dialogue.obi":"UI/Daialogue/Bacchus_GUI_01_DaialogueBASE-01_psd/Bacchus_GUI_01_DaialogueBASE-01_DialogueBox_Obi",
    "dialogue.fam":"UI/Daialogue/Bacchus_GUI_01_DaialogueBASE-02_psd/Bacchus_GUI_01_DaialogueBASE-02_Fam_Obi",
    "heading.normal":"UI/Common/Texture/FRAME_HEADING_NORMAL",
    "heading.serif":"UI/Common/Texture/FRAME_HEADING_SERIF",
    "money":"UI/Daialogue/Bacchus_GUI_08_Money_psd/Bacchus_GUI_08_Money_Money_obi",
    "coin":"UI/Daialogue/Bacchus_GUI_10_CoinFlip_psd/Bacchus_GUI_10_CoinFlip_coin_back",
    "logo.zh":"UI/Logo/BACCHUS_logo_A_RGB_SC_20260416",
    "logo.en":"UI/Logo/BACCHUS_logo_mihon_EN",
    "logo.jp":"UI/Logo/BACCHUS_logo_mihon_JP_fix",
    "card.back":"Prop/Card/T_CARD_I_99_Background",
    "card.check":"Prop/Card/T_CARD_I_00_Check_010_LEVEL1",
    "cup.idle":"Prop/Glass/Texture/T_GLASS_A_TYPEA_LOOP/T_GLASS_A_TYPEA_LOOP_0001",
    "cup.active":"Prop/Glass/Texture/T_GLASS_A_TYPEA_SELECT/T_GLASS_A_TYPEA_SELECT_0004",
    "line.alcohol":"UI/MainGame/Board/line_alcohol",
    "help":"UI/Common/Texture/HELP_ICON",
    "pause":"UI/GameMenu/POSEMENU",
    "frame":"UI/MainGame/RunSkill/T_MainGame_RunSkillFrame",
    "band.white":"UI/Daialogue/DialogueBox_Obi_White",
    "nav.normal":"UI/Common/Texture/Base_Button_Normal_",
    "nav.focus":"UI/Common/Texture/Base_Button_Hovered_",
    "nav.pressed":"UI/Common/Texture/Base_Button_Pressed_",
    "settings.panel":"UI/Setting/Texture/DialogueBox_sub",
}
for digit in range(10):
    ALIASES[f"number.{digit}"] = f"UI/Common/Number/N2_{digit}_Number_blackborder"
    ALIASES[f"number.focus.{digit}"] = f"UI/Common/Number/N3_{digit}_Number_focus"
ALIASES["number.minus"] = "UI/Common/Number/N2_-_Number_blackborder"


def key_hash(key):
    value = 2166136261
    for byte in key.encode("utf8"):
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value


def prepare_image(image, maximum, crop=True):
    source = image.convert("RGBA")
    bounds = source.getchannel("A").getbbox() if crop else (0,0,source.width,source.height)
    if bounds is None:
        bounds = (0,0,1,1)
    cropped = source.crop(bounds)
    result = ImageOps.contain(cropped,maximum,Image.Resampling.LANCZOS)
    return result,list(bounds)


def select_assets(catalog):
    return {name:entry for name,entry in catalog["assets"].items()
            if entry["class"] == "Texture2D" and ("/Art/UI/" in name or "/Art/Prop/Card/" in name
                or "/Art/Prop/Drink/" in name or "/Art/Prop/Key/" in name or "/Art/Prop/Skill/" in name
                or name in (PREFIX+ALIASES["cup.idle"],PREFIX+ALIASES["cup.active"]))}


def pack(catalog_root,out):
    catalog_root,out = Path(catalog_root),Path(out)
    catalog = json.loads((catalog_root/"catalog.json").read_bytes())
    assets = select_assets(catalog)
    missing = [name for name,path in ALIASES.items() if PREFIX+path not in assets]
    if missing:
        raise ValueError(f"Missing original UI aliases: {missing}")
    out.mkdir(parents=True,exist_ok=True)
    priority = {PREFIX+path:i for i,path in enumerate(ALIASES.values()) if not path.startswith("UI/Logo/")}
    ordered = sorted(assets,key=lambda key:(priority.get(key,999),key))
    pages,entries,area = [[]],{},0
    for name in ordered:
        entry = assets[name]
        maximum = (320,180) if "/UI/" in name else (80,112)
        if "/Number/" in name:
            maximum = (36,40)
        if "/Glass/" in name:
            maximum = (52,76)
        with Image.open(catalog_root/entry["files"][0]) as image:
            im,bounds = prepare_image(image,maximum)
        padded = (im.width+2)*(im.height+2)
        is_core=name in priority
        if pages[-1] and ((not is_core and len(pages)==1) or (not is_core and area+padded > 300000)):
            pages.append([])
            area = 0
        page,index = len(pages)-1,len(pages[-1])
        filename = f"art_{entry['id']}.png"
        im.save(out/filename)
        pages[-1].append(filename)
        entries[name] = {"page":page,"index":index,"width":im.width,"height":im.height,
                         "source":name,"source_size":entry["size"],"alpha_crop":bounds,
                         "source_blake3_20":entry["source_blake3_20"],
                         "png_sha256":hashlib.sha256((out/filename).read_bytes()).hexdigest()}
        area += padded
    for name,path in ALIASES.items():
        entries[name] = dict(entries[PREFIX+path])
    records = sorted((key_hash(name),value) for name,value in entries.items())
    if len({key for key,_ in records}) != len(records):
        raise ValueError("UI identifier hash collision")
    (out/"index.bin").write_bytes(struct.pack("<8sII",b"PGSDUI01",len(records),len(pages))+
        b"".join(struct.pack("<I4H",key,v["page"],v["index"],v["width"],v["height"]) for key,v in records))
    for page,files in enumerate(pages):
        (out/f"page_{page:03d}.t3s").write_text("--atlas -f rgba4 --border transparent -z lzss\n"+
            "\n".join(files)+"\n",encoding="ascii",newline="\n")
    report = {"version":1,"textures":len(assets),"pages":len(pages),"records":len(records),"entries":entries,
              "composition":"Original image pixels with native alpha; source UMG hierarchy/layout/style templates are compiled separately in widgets/layouts.json. Runtime state bindings remain explicit adapters."}
    (out/"manifest.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Original UI: {len(assets)} source images, {len(pages)} RGBA4 atlas pages, {len(ALIASES)} semantic aliases")
    return report


def font_whitelist(catalog_root,out):
    catalog_root,out=Path(catalog_root),Path(out)
    catalog=json.loads((catalog_root/"catalog.json").read_bytes())
    chars=set(chr(i) for i in range(32,127))
    for name,entry in catalog["assets"].items():
        if entry["class"] == "LocalizeTextData":
            table=json.loads((catalog_root/entry["files"][0]).read_bytes())
            for translations in table.values():
                for language,value in translations.items():
                    if language.lower() in ("zh-hans","zh-hans-cn"):chars.update(value)
    chars.update("…−×★梵醉酒度你的对手硬币回合暂停继续退出礼盒工坊升级星点热度")
    for source in (ROOT/"source").glob("original_*.c"):
        literals=re.findall(r'"(?:\\.|[^"\\])*"',source.read_text(encoding="utf8"))
        chars.update(character for text in literals for character in text if ord(character)>127)
    points=sorted(ord(c) for c in chars if 32 <= ord(c) <= 0xffff)
    (out/"font-codepoints.txt").write_text("\n".join(map(str,points))+"\n",encoding="ascii")
    report={"source":"/Game/Bacchus/Gameplay/Font/MiSans-Demibold/MiSans-Demibold","glyphs":len(points),
            "source_ttf_sha256":hashlib.sha256((catalog_root/"fonts/MiSans-Demibold.ttf").read_bytes()).hexdigest(),
            "point_size":14,"range_file":"font-codepoints.txt"}
    fallbacks=[]
    for suffix in ("/MiSansThai-Demibold","/MinSans-SemiBold","/NotoSerifJP-Black"):
        matches=[entry["files"][0] for name,entry in catalog["assets"].items() if entry["class"] == "FontFace" and name.endswith(suffix)]
        fallbacks.extend(matches)
    report["fallback_files"]=fallbacks
    (out/"font-inputs.txt").write_text("../fonts/MiSans-Demibold.ttf\n"+"\n".join("../"+f for f in fallbacks)+"\n",encoding="ascii",newline="\n")
    (out/"font-manifest.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(f"Original MiSans font: {len(points)} codepoints in whitelist")
    return report


def image_reference(value):
    if isinstance(value,str) and value.startswith("/Game/"):return value.split(".",1)[0]
    if isinstance(value,dict):
        for key in ("ObjectPath","AssetPathName"):
            if key in value:
                found=image_reference(value[key])
                if found:return found
        for child in value.values():
            found=image_reference(child)
            if found:return found
    return None


def pack_images(catalog_root,out):
    """Stream the actual still artwork referenced by original presentation commands."""
    catalog_root,out=Path(catalog_root),Path(out)
    out.mkdir(parents=True,exist_ok=True)
    catalog=json.loads((catalog_root/"catalog.json").read_bytes())["assets"]
    props=Properties(catalog_root/"properties")
    sources={}
    deferred={}
    for package in props.packages:
        for obj in props.package(package):
            if any(name in obj["Type"] for name in ("ChangeComicImage","ShowScreenImage","ShowComicImageOverlay")):
                reference=image_reference(obj.get("Properties",{}).get("Image"))
                if not reference:continue
                if reference in catalog and catalog[reference]["class"]=="Texture2D":
                    sources.setdefault(reference,[]).append({"script":package,"object":obj["Name"]})
                else:deferred[reference]="media/material resource, requires the media presentation path"
    # Every game image remains addressable, including data-asset-selected Soul
    # icons, template defaults and sprite frames absent from direct script nodes.
    for source,entry in catalog.items():
        if source.startswith("/Game/") and entry["class"]=="Texture2D" and entry["status"].startswith("decoded"):
            sources.setdefault(source,[])
    records=[]
    entries={}
    for source,uses in sorted(sources.items()):
        entry=catalog[source]
        filename=entry["id"]
        with Image.open(catalog_root/next(f for f in entry["files"] if f.endswith(".png"))) as image:
            rgba=ImageOps.contain(image.convert("RGBA"),(400,240),Image.Resampling.LANCZOS)
        width,height=rgba.size
        tw,th=(max(8,1<<(value-1).bit_length()) for value in (width,height))
        pixels=tile_rgba4(rgba,tw,th)
        data=struct.pack("<8s5I",b"PGIMG001",width,height,tw,th,len(pixels))+pixels
        target=out/(filename+".pgi")
        if not target.is_file() or target.read_bytes()!=data:target.write_bytes(data)
        records.append((key_hash(source),filename))
        entries[source]={"file":filename+".pgi","size":[width,height],"texture_size":[tw,th],
                         "source_blake3_20":entry["source_blake3_20"],"uses":uses,
                         "sha256":hashlib.sha256(data).hexdigest()}
    for source,entry in catalog.items():
        if entry["class"]!="PaperSprite" or entry.get("status")!="decoded":continue
        metadata=json.loads((catalog_root/next(file for file in entry["files"] if file.endswith(".json"))).read_bytes())
        sprite=metadata["decoded"][0]
        texture=sprite.get("texture",{}).get("package") if sprite.get("texture") else None
        if texture in entries:
            original=entries[texture]
            filename=original["file"].removesuffix(".pgi")
            records.append((key_hash(source),filename))
            entries[source]={**original,"sprite_source_texture":texture,"source_blake3_20":entry["source_blake3_20"],
                             "source_uv_bounds":sprite["uv_bounds"],"source_pivot":sprite["pivot_from_geometry"],
                             "canvas":"native full texture canvas preserves a common animation origin"}
    records.sort()
    if len({key for key,_ in records})!=len(records):raise ValueError("Presentation image hash collision")
    (out/"index.bin").write_bytes(struct.pack("<8sI",b"PGSDIM01",len(records))+
        b"".join(struct.pack("<I24s",key,filename.encode()) for key,filename in records))
    report={"count":len(entries),"deferred_resources":deferred,"entries":entries}
    (out/"manifest.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(f"Original image registry: {len(entries)} lazy GPU images, {len(deferred)} media-driven resources")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,default=ROOT/".local/original-full")
    parser.add_argument("--out",type=Path,default=ROOT/".local/original-full/ui")
    args = parser.parse_args()
    pack(args.catalog,args.out)
    font_whitelist(args.catalog,args.out)
    pack_images(args.catalog,args.out/"images")


if __name__ == "__main__":
    main()
