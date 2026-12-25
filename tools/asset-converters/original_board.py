"""Compile the world-space BoardWidget from the local UMG and font exports."""
import argparse
import json
import math
from pathlib import Path
import struct

from PIL import Image, ImageDraw, ImageFont

from original_properties import Properties, package_path
from original_widgets import canvas_rect, color, margin


def require(condition, field):
    if not condition:
        raise ValueError(f"Unsupported BoardWidget {field}")


def liquid_tables(root, assets, report, out):
    """Sample the exported material once. Keep only a small repeating flow
    field and the colour ramps for the two original tube meshes."""
    recipes = {t["recipe"]["source"].rsplit("/",1)[-1]: t["recipe"]["parameters"]
               for t in report["textures"] if (t.get("recipe",{}).get("source") or "").rsplit("/",1)[-1]
               in ("MI_BoardLiquid_Fam", "MI_BoardLiquid_Player")}
    left, right = (recipes["MI_BoardLiquid_"+key] for key in ("Fam","Player"))
    path = left["texture"]["FlowNoise"]["AssetPathName"].split(".")[0]
    require(left["texture"]["FlowNoise"] == right["texture"]["FlowNoise"], "flow texture")
    with Image.open(root/assets[path]["files"][0]) as image:
        noise = image.convert("L").resize((32,32), Image.Resampling.LANCZOS)
    p = left["scalar"]
    field = []
    for y in range(128):
        for x in range(16):
            v = noise.getpixel((2*x, y%32))/255
            u = noise.getpixel(((2*x+round(p["VeinWarp"]*5*v))%32, (y//4)%32))/255
            ridge = max(0, 1-abs(.5-v)*8)*p["VeinStrength"]
            field.append(round((u+v-1)*p["FlowStrength"]*70+ridge*34))
    def palette(mat):
        colours = [bytes.fromhex(mat["vector"][k]["Hex"]) for k in ("Color","VeinColor","GlowColor")]
        def rgba(i):
            # Tint the material's base with the original vein colour and
            # roll off to a pale glow at the bottom. White is the meniscus.
            t = min(1,i/80)
            white = max(0,(i-80)/47)
            packed = 0
            for base,vein,glow in zip(*colours):
                c=(base*.8+vein*.2)*(1-t)+glow*t
                packed=(packed<<4)|round((c+(255-c)*white)/17)
            return (packed<<4)|15
        return [rgba(i) for i in range(128)]
    def table(ctype, name, values):
        rows = [",".join(map(str,values[i:i+16])) for i in range(0,len(values),16)]
        return f"static const {ctype} {name}[]={{\n"+",\n".join(rows)+"\n};\n"
    falloff = [round(87*max(0,1-(i*p["H"]/127-p["GlowEnd"]) /
               (p["GlowStart"]-p["GlowEnd"]))**p["GlowPower"]) for i in range(128)]
    (out/"board_liquid.h").write_text(
        table("int8_t","flow_noise",field)+table("uint8_t","flow_glow",[min(90,x) for x in falloff])+
        table("uint16_t","flow_colours",palette(left)+palette(right))+
        table("uint8_t","flow_wave",[round(2+2*math.sin(i*math.pi/8)) for i in range(16)]),
        encoding="ascii")


def compile_board(root, lcd_output=None):
    props = Properties(root / "properties")
    assets = json.loads((root / "catalog.json").read_bytes())["assets"]
    report = json.loads((root / "scene/runtime-report.json").read_bytes())
    world = next(w["name"] for w in report["worlds"] if w["name"].endswith("/LV_Sandbox_MainGame_GamePlay"))
    component = next(o for o in props.package(world) if o["Name"] == "BoardWidget")
    board = props.inherited(component)
    actor = props.inherited(props.object(component["Outer"]))
    package = actor["WB Main Game Board Class"]["AssetPathName"].split(".")[0]
    doc = {o["Name"]: o for o in props.package(package)}
    score = {o["Name"]: o for o in props.package(package + "_Score")}
    parent = int(board["AttachParent"]["ObjectPath"].rsplit(".", 1)[1])
    mesh = next(a for a in report["instances"] if a["world"] == world and a["export"] == parent)
    require(not mesh["flags"] & 1 and props.package(world)[parent]["Name"] == "BoardMesh", "parent")
    require(board["RelativeRotation"] == {"Pitch": 0, "Yaw": 90, "Roll": 0}, "orientation")
    width, height = (board["DrawSize"][k] for k in "XY")
    require(board.get("Pivot", {"X": .5, "Y": .5}) == {"X": .5, "Y": .5}, "pivot")
    # Widget local right is -Y before the component's 90-degree yaw.
    scale = board["RelativeScale3D"]
    dx, dy = scale["Y"] / 100, -scale["Z"] / 100
    x, y, z = (board["RelativeLocation"][k] / 100 for k in "XZY")
    model = []
    for a, b, c, d in mesh["matrix"]:
        model.extend((a*dx, b*dy, 0, d + a*(x-dx*width/2) + b*(y-dy*height/2) + c*z))

    def slots(obj):
        for ref in obj["Properties"]["Slots"]:
            slot = props.object(ref)["Properties"]
            yield slot, props.object(slot["Content"])

    def file(path, suffix):
        return root / next(p for p in assets[path]["files"] if p.endswith(suffix))

    def font_for(block):
        style = block["Properties"]["Font"]
        font = props.object(style["FontObject"])["Properties"]["CompositeFont"]
        face = next(f for f in font["DefaultTypeface"]["Fonts"] if f["Name"] == style["TypefaceFontName"])
        path = package_path(face["Font"]["LocalFontFaceAsset"])
        # Slate stores point sizes at 96 DPI. Measure the full FreeType line,
        # independent of the placeholder digits in the designer TextBlock.
        pixels = round(style["Size"] * 96 / 72)
        fonts[block["Name"]] = {"source": path, "points": style["Size"], "pixels": pixels}
        return ImageFont.truetype(str(file(path, ".ttf")), pixels, index=face["Font"]["SubFaceIndex"])

    def brush(obj):
        return obj["Properties"]["Brush"]

    def draw_brush(obj, x, y, w, h):
        path = package_path(brush(obj)["ResourceObject"])
        with Image.open(file(path, ".png")) as image:
            layer = image.convert("RGBA").resize((round(w), round(h)), Image.Resampling.LANCZOS)
        canvas.alpha_composite(layer, (round(x), round(y)))

    require({"Status Player", "Status Bartender"} == {p["Name"] for p in doc["Initialize"]["ChildProperties"]},
            "status components")
    require({"OnUpdatedAlcohol_Event", "OnUpdatedAlcoholMax_Event", "TextBlock_Score", "TextBlock_MAX"} <= score.keys(),
            "drinker bindings")
    fonts = {}
    rows = []
    for slot, block in slots(score["VerticalBox"]):
        require("Size" not in slot and "HorizontalAlignment" not in slot, "vertical slot")
        face = font_for(block) if block["Type"] == "TextBlock" else None
        if face:
            require(block["Properties"]["Justification"].endswith("Center"), "text justification")
        line = face.font.height if face else brush(block)["ImageSize"]["Y"]
        rows.append((block, face, line, margin(slot.get("Padding"))))
    require([item[0]["Name"] for item in rows] ==
            ["TextBlock_Name", "TextBlock_Score", "Image_135", "TextBlock_MAX"], "score order")
    column_height = sum(line + pad[1] + pad[3] for _, _, line, pad in rows)
    parts = []
    for slot, item in slots(doc["HorizontalBox_65"]):
        p = item["Properties"]
        if item["Type"] == "SizeBox":
            require(p["bOverride_WidthOverride"] and slot["Size"]["SizeRule"].endswith("Fill"), "column width")
            (_, child), = slots(item)
            parts.append((child, p["WidthOverride"], column_height))
        else:
            size = p["Size"] if item["Type"] == "Spacer" else brush(item)["ImageSize"]
            parts.append((item, size["X"], size["Y"]))
    outer = doc["CanvasPanelSlot_1"]["Properties"]
    require(outer["bAutoSize"], "canvas sizing")
    bounds = (sum(w for _, w, _ in parts), max(h for _, _, h in parts))
    left, top, _, total_h = canvas_rect((0, 0, width, height), outer["LayoutData"], bounds, True)
    canvas = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(canvas)
    columns = {}
    for item, w, h in parts:
        if item["Type"] == "Image":
            draw_brush(item, left, top + (total_h-h)/2, w, h)
        elif item["Type"] != "Spacer":
            p = item["Properties"]
            ref = p["Name"]
            table = next(k for k in assets if k.endswith("/" + ref["TableId"]))
            label = json.loads(file(table, ".json").read_bytes())[ref["Key"]]["zh-hans"]
            tint = color(p["ForegroundColor"])
            require(color(p["Score Text Color"]) == tint == (255, 255, 255, 255), "text colour")
            column = {"label": label, "key": ref["Key"], "centre": left + w/2, "width": w}
            y = top
            for block, face, line, pad in rows:
                l, t, r, b = pad
                y += t
                column[block["Name"]] = y
                if block["Name"] == "TextBlock_Name":
                    if lcd_output:
                        # At the far camera the original 36px em falls below
                        # five pixels. Use the same Noto Serif face and centre
                        # the larger capitals above the score, not over it.
                        face=face.font_variant(size=44)
                        draw.text((left + (w+l-r)/2, y-9), label, font=face, fill=tint, anchor="ma")
                    else:
                        draw.text((left + (w+l-r)/2, y), label, font=face, fill=tint, anchor="ma")
                elif block["Type"] == "Image":
                    draw_brush(block, left+l, y, w-l-r, line)
                y += line + b
            columns[item["Name"]] = column
        left += w

    out = lcd_output or root / "ui/board"
    out.mkdir(parents=True, exist_ok=True)
    if lcd_output:
        liquid_tables(root,assets,report,out)
    images = []

    def emit(name, image):
        # Pre-filter near the projected glyph size. At 400px the texture
        # unit otherwise samples across transparent black mip boundaries.
        size = tuple(round(n*.20) if lcd_output else (n+1)//2 for n in image.size)
        sprite = image.resize(size, Image.Resampling.LANCZOS)
        if lcd_output:
            alpha = sprite.getchannel("A").point(lambda x:min(255,round(x*1.3)))
            if name != "static.png":
                sprite = Image.new("RGBA",size,"white")
            sprite.putalpha(alpha)
        sprite.save(out / name)
        images.append(name)

    emit("static.png", canvas)
    fam, player = columns["Score_Fam"], columns["Score_Player"]
    data = [*model, width, height, fam["centre"], player["centre"]]
    for block, face, line, _ in (rows[1], rows[3]):
        key = block["Name"]
        require(fam[key] == player[key], "row alignment")
        data.extend([fam[key], line])
        digits = "0123456789"
        require(all(face.getlength(a+b) == face.getlength(a)+face.getlength(b)
                    for a in digits for b in digits), "numeric kerning")
        for digit in digits:
            advance = face.getlength(digit)
            data.append(advance)
            glyph = Image.new("RGBA", (round(advance), line), (255, 255, 255, 0))
            ImageDraw.Draw(glyph).text((0, 0), digit, font=face, fill="white", anchor="la")
            emit(f"{key}_{digit}.png", glyph)
    (out / "board.bin").write_bytes(struct.pack("<8s44f", b"PGBOARD1", *data))
    mip = "" if lcd_output else "-m lanczos2 "
    (out / "board.t3s").write_text("--atlas -f rgba4 --border edge "+mip+"-z lzss\n" +
                                  "\n".join(images) + "\n", encoding="ascii")
    info = {"widget": package, "parent": parent, "size": [width, height], "fonts": fonts, "columns": columns}
    (out / "layout.json").write_text(json.dumps(info, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--lcd-output",type=Path)
    args=parser.parse_args()
    compile_board(args.assets,args.lcd_output)
