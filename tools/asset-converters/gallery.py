"""Index the installed streams. No extra movie or audio copies."""
import json
import re
from collections import defaultdict
from pathlib import Path

# Order matches the on-device category selector.
MOTION = [
    ("待机", "STANDBY_A_TYPEA"), ("待机变化", "STANDBY_A_TYPEB STANDBY_A_TYPEC"),
    ("干杯", "CHEERS"), ("喝酒", "DRINK"), ("反应", "RESULT WIN"),
    ("梵诡", "SUGGEST YES RULE"), ("超醉", "PUKE"), ("其他", "BOW SHUFFLE"),
]
VOICE = [
    ("选酒", "BATTLE_BOTTLE"), ("选酒回应", "BATTLE_B-"),
    ("干杯", "BATTLE_CHEERS"), ("饮酒反应", "BATTLE_D-"),
    ("酒诡", "BATTLE_TRICK"), ("梵诡", "BATTLE_F-TRICK"),
    ("对战结果", "BATTLE_WIN BATTLE_DRAW"), ("吧台", "BAR_F"),
    ("挑战交谈", "BAR_TALK_CHALLENGE"), ("酒馆交谈", "BAR_TALK"),
    ("系统", "SYS_"), ("回忆", "PAST_"), ("结局", "END_ EVE_END EPILOGUE"),
    ("剧情", "EVE_"),
]
NAMES = {"STANDBY":"待机", "CHEERS":"干杯", "DRINK":"喝酒", "RESULT":"结算",
         "WIN":"胜利", "PUKE":"超醉", "BOW":"鞠躬", "SHUFFLE":"分酒", "RULE":"梵诡演出",
         "YES":"接受梵诡", "SUGGEST":"提出规则"}
SYSTEM = {"CONTINUE":"继续游戏", "EXIT":"退出游戏", "NEWGAME":"新游戏", "POSE":"暂停",
          "SETTINGS":"设置", "STARTUP":"启动", "WINDOW":"标题"}

def index(folder):
    lines = {}
    for path in sorted((folder/"texts").glob("*.json")):
        for key, locales in json.loads(path.read_bytes()).items():
            if isinstance(locales, dict) and locales.get("zh-hans"):
                lines[key] = locales["zh-hans"]
    for groups, items in [
        (MOTION, json.loads((folder/"media/index.json").read_bytes())["clips"]),
        (VOICE, json.loads((folder/"audio/index.json").read_bytes())["records"]),
    ]:
        rows = defaultdict(list)
        for item in items:
            if groups is MOTION:
                if item["group"] != "Fam":
                    continue
                name = Path(item["source"]).stem.removeprefix("T_FAM_")
                action, *detail = name.split("_")
                label = NAMES[action]
                if detail[0]=="A":
                    detail.pop(0)
                elif action=="DRINK" and detail[0]=="B":
                    detail = ["B", detail[-1]]
                if action not in ("BOW","RULE","SHUFFLE"):
                    label += "  " + " ".join(detail).replace("TYPE","").replace("MABATAKI","眨眼").replace("CLOSE","闭眼").replace("Still","静止").replace("KEY","钥匙")
                locator = item["source"]
                ms = round(item["duration_120hz"]*1000/120)
            else:
                if item["category"] != "Voice":
                    continue
                name = item["export"]
                locator = item["resource"].split("/Voice/")[1]
                label = lines.get(name, lines.get(name.rstrip("_"), ""))
                if name.startswith("SYS_"):
                    label = SYSTEM[name.split("_")[1]]
                label = " ".join(re.sub("<[^>]*>", "", label).split())
                ms = round(item["seconds"]*1000)
            group = next(g for g, prefixes in groups if name.startswith(tuple(prefixes.split())))
            rows[group].append((locator, label, ms))
        yield [(g, rows[g]) for g, _ in groups]

def characters(folder):
    letters = set("鉴赏立绘动态语音试听返回重播暂停播放读取失败上一页下一页停止静音切换")
    for groups in index(folder):
        for group, items in groups:
            letters.update(group)
            for _, label, _ in items:
                letters.update(label)
    return {ord(c) for c in letters if ord(c)>127}

def write_gallery(folder, output):
    def string(s):
        return json.dumps(s, ensure_ascii=False)
    data = []
    for name, groups in zip(("motions","voices"), index(folder)):
        rows, categories = [], []
        for label, items in groups:
            assert items and len(items) < 256
            categories.append(f"    {{{string(label)},{len(rows)},{len(items)}}},")
            for key, text, ms in items:
                assert 0 < ms < 65536
                rows.append(f"    {{{string(key)},{string(text)},{ms}}},")
        data += ["static const GalleryItem "+name+"[]={", *rows, "};",
                 "static const GalleryGroup "+name+"_groups[]={", *categories, "};"]
    output.write_text("\n".join(data)+"\n", encoding="utf8")
