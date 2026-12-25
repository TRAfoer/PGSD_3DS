"""Generate compact warp samples and localized ending data from the shipped tables."""
from pathlib import Path
import json
import sys

from PIL import Image

root, out = map(Path, sys.argv[1:])
props = root / "properties"
index = json.loads((props / "index.json").read_bytes())


def asset(name):
    entry, = [v for k, v in index.items() if k.endswith("/" + name + ".uasset")]
    return json.loads((props / entry["file"]).read_bytes())[0]


def quoted(text):
    return json.dumps(text, ensure_ascii=False)


strings = json.loads((root / "events/text-zh-hans.json").read_bytes())
rows = asset("DT_StaffRoll_Ending")["Rows"]
with (out / "ending_data.h").open("w", encoding="utf8") as f:
    f.write("static const char *const item_labels[][4]={\n")
    for i in range(1, 4):
        fields = []
        for suffix in ("00", "01"):
            key = f"SYS_00KEY_{i:02}_{suffix}"
            fields.extend((key, strings["DA_LocalizeTextData_Item:" + key]))
        f.write("{" + ",".join(map(quoted, fields)) + "},\n")
    f.write("};\n")
    for key in ("EVE_240_CHOICE_CLOSE", "EVE_240_CHOICE_CONTINUE"):
        f.write(f"#define {key} " + quoted(strings["DA_LocalizeTextData_Event:" + key]) + "\n")
    f.write("static const struct { const char *name,*voice; } endings[]={\n")
    for i in range(11):
        k = f"DA_LocalizeTextData_EndingCall:END_{10*i:03}"
        f.write("{" + quoted(strings[k]) + "," + quoted(strings[k+"_VOICE"]) + "},\n")
    f.write("};\nstatic const char *const credits[][3]={\n")
    for r in rows.values():
        f.write("{" + ",".join(quoted(r[k]) for k in ("Left","Center","Right")) + "},\n")
    f.write("};\n")

catalog = json.loads((root / "catalog.json").read_bytes())["assets"]
normal, = [v for k,v in catalog.items() if k.endswith("/T_WaterNormal")]
with Image.open(root / normal["files"][0]) as im:
    pixels = im.resize((32,32), Image.Resampling.BOX)
    with (out / "water_normal.h").open("w") as f:
        f.write("static const signed char water[32][32][2]={\n")
        for y in range(32):
            f.write("{" + ",".join("{%d,%d}" % (pixels.getpixel((x,y))[0]-128,
                                                  pixels.getpixel((x,y))[1]-128)
                                    for x in range(32)) + "},\n")
        f.write("};\n")
