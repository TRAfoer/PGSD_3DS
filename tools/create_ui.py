"""Build flat placeholder tiles and a pre-rasterized Chinese UI for Citro2D."""
from pathlib import Path
import os
import sys
import argparse

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "tools/asset-converters"))
from slots import load_tiles
from animations import load_animations, STATES

parser = argparse.ArgumentParser()
parser.add_argument("--assets", type=Path)
parser.add_argument("--output", type=Path)
parser.add_argument("--static-only", action="store_true")
args = parser.parse_args()
OUT = args.output or ROOT / ("build/custom/ui" if args.assets else "build/ui")
OUT.mkdir(parents=True, exist_ok=True)
FONT = Path(os.getenv("PGSD_FONT", "C:/Windows/Fonts/NotoSansSC-VF.ttf"))
names = []


def sprite(name, im):
    assert name not in names
    names.append(name)
    im.save(OUT / (name + ".png"))


# Inputs are optional. The default build never reads the local replacement folder.
tiles = load_tiles(args.assets)
for name, im in tiles.items():
    if not args.assets:
        assert len(im.getcolors()) == 1
    sprite("TILE_" + name, im)

clips = {}
for state, frame_ms, loop, frames in ([] if args.static_only else load_animations(args.assets)):
    first = len(names)
    for i, im in enumerate(frames):
        sprite(f"ANIM_{state}_{i:03d}", im)
    clips[state] = (first, len(frames), frame_ms, int(loop))


def label(name, text, px, weight=600, max_width=300):
    font = ImageFont.truetype(str(FONT), px)
    try:
        font.set_variation_by_axes([weight])
    except (OSError,ValueError):
        pass  # Original MiSans faces are separate static fonts.
    l, t, r, b = font.getbbox(text)
    width = r-l
    if width > max_width:
        raise ValueError(f"{name} needs {width}px for {text}")
    im = Image.new("RGBA", (width+2, b-t+2), (255, 255, 255, 0))
    ImageDraw.Draw(im).text((1-l, 1-t), text, font=font, fill="white")
    sprite(name, im)


# All changing text uses numbers or one of these fixed, local UI labels.
for name, text in {
    "YOUR": "你", "OPP": "对手", "COINS": "硬币", "HEAT": "热度",
    "ROUND": "回合", "PAUSE": "START  暂停", "EMPTY": "未选", "OPEN": "已查看",
    "YOU_PICK": "你的杯", "CPU_PICK": "对手的杯", "FOCUS": "已选中",
    "CUP1": "一号杯", "CUP2": "二号杯", "CUP3": "三号杯",
    "LOW": "低", "MID": "中", "HIGH": "高",
}.items():
    label(name, text, 13, 650, 92)

for name, text in {
    "RULES": "规则", "DEAL": "洗杯", "SWAP": "换组 −1", "BACK": "返回",
    "PEEK": "星镜卡", "USED": "已使用", "PICK": "选这杯", "SKIP": "跳过",
    "NEXT": "下一轮", "RESET": "再来一局", "EXIT": "退出", "RESUME": "继续",
    "MUTE": "静音", "UNMUTE": "开声音", "LOCKED": "已锁定", "NO_COINS": "无硬币",
    "HUB": "回大厅", "CYCLE": "换地点", "SHOP": "升级", "PLAY": "开局",
    "CLAIM": "领取", "TAKEN": "已领取", "FAR": "请靠近", "NEXT_UP": "换项目",
    "BUY": "购买", "MAX": "已满级", "POOR": "星点不足",
}.items():
    label("BTN_" + name, text, 14, 700, 63)

for name, text in {
    "GROUP": "本轮热度组合", "SELECT": "选一杯", "PEEKED": "星镜已揭开一杯",
    "REVEAL": "揭晓杯中热度", "RESULT": "本轮结算", "WIN": "你赢了",
    "LOSS": "对手获胜", "TIE": "平局", "HELP": "对局暂停",
}.items():
    label("TITLE_" + name, text, 18, 750)

for name, text in {
    "REVEAL": "我也选好了！", "SAFE": "这杯刚刚好。",
    "WARM": "这杯有点烫！", "WIN": "还是你更冷静。", "LOSS": "再比一局吗？",
    "TIE": "咱俩都到顶了！",
}.items():
    label("LINE_" + name, text, 14, 600, 120)

for name, text in {
    "GROUP": "洗杯后顺序随机，先到热度上限就输",
    "SELECT": "左右选杯，星镜卡可免费查看一杯",
    "PEEKED": "仍可选择任意杯，不能再更换组合",
    "TAPPED": "再点一次所选杯子即可确认",
    "REVEAL": "对手从另外两杯中随机选一杯",
    "TIE": "双方热度同时达到上限",
    "WIN": "对手的热度已达上限",
    "LOSS": "你的热度已达上限",
    "NEXT": "热度累计到下一轮，先到上限就输",
    "INFO1": "你先选一杯，对手再随机选一杯。",
    "INFO2": "把杯中数值加到各自的热度上。",
    "INFO3": "先到自身上限就输，同时达到则平局。",
    "INFO4": "洗杯前可花 1 枚硬币更换组合。",
    "INFO5": "每轮可用一次星镜卡，查看选中的杯。",
    "INFO6": "L 暂离对局。左右选杯，按 A 确认。",
}.items():
    label("TIP_" + name, text, 14, 540)

for name, text in {
    "CAFE": "夜间咖啡馆", "WORKSHOP": "升级工坊", "STARS": "星点", "WINS": "胜场",
    "NEW": "初次来访", "SAVED": "已保存", "UNSAVED": "未保存",
    "TABLE": "牌桌", "SHOP": "工坊", "GIFT": "礼盒",
    "CAMERA": "方向键调整视角", "MOVE": "圆盘移动", "TURN": "方向键左右转向",
    "MAP": "按 Y 切换地点",
    "IN_GAME": "对局已暂停，回到牌桌就能继续",
    "GET_GIFT": "已领取 3 星点", "NO_GIFT": "礼盒已领过", "NO_TARGET": "请靠近并面向互动点",
    "REWARD": "获得星点", "VISIT": "靠近地点按 A 互动", "LIMIT": "热度上限",
    "COINS_UP": "零钱袋", "COOL_UP": "隔热杯", "BONUS_UP": "纪念章",
    "COINS_DESC": "每级增加 1 枚开局硬币",
    "COOL_DESC": "每级提高 1 点热度上限",
    "BONUS_DESC": "每级增加 1 点终局奖励",
    "COST": "花费", "FULL": "满级", "DONE": "升级成功", "LACK": "星点不足，完成对局可获得星点",
    "TIMING": "硬币和上限从新一局开始生效", "IMMEDIATE": "结算时按当前等级发放额外星点",
    "MAXED": "这个项目已经满级", "EARNED": "对局结束，星点已到账",
    "H1": "圆盘移动，方向键左右转向、上下走。",
    "H2": "按 START 暂停，按 SELECT 切换声音。",
    "H3": "面向地点按 A 互动，按 Y 切换地点。",
    "H4": "从礼盒或完成对局获得星点。",
    "H5": "按 X 打开工坊，上下选项目，A 购买。",
    "H6": "星点与等级自动保存，未结束的对局不存档。",
}.items():
    label("HUB_" + name, text, 13, 620)

for key in "ABXY":
    label("KEY_" + key, key, 14, 850, 16)

for i in range(10):
    label(f"DIGIT_{i}", str(i), 16, 750)
    label(f"INDEX_{i}", str(i), 21, 800)
for n in range(-1, 6):
    value = f"+{n}" if n > 0 else ("−1" if n == -1 else "0")
    label(f"VALUE_{n+1}", value, 36, 800, 74)
    label(f"SMALL_{n+1}", value, 18, 760, 46)
label("QUESTION", "?", 38, 800)
label("SEPARATOR", "/", 14)

# The selected original slice fits one 1024-square RGBA atlas including borders.
# Fail clearly before tex3ds when a larger user animation set cannot fit at all.
with_images = [Image.open(OUT / (name + ".png")) for name in names]
try:
    if sum((im.width + 2) * (im.height + 2) for im in with_images) > 1024 * 1024:
        raise ValueError("UI atlas exceeds 1024x1024; use fewer animation frames")
finally:
    for im in with_images:
        im.close()

(OUT / "ui.t3s").write_text("--atlas -f " + ("rgba4" if os.getenv("PGSD_FULL")=="1" else "rgba8") + " --border transparent -z lzss\n" +
                            "\n".join(n + ".png" for n in names) + "\n", encoding="ascii", newline="\n")
(OUT / "ui_ids.h").write_text("#pragma once\n\ntypedef enum {\n    " +
                              ",\n    ".join("UI_"+n for n in names) +
                              ",\n    UI_COUNT\n} Sprite;\n", encoding="ascii")
(OUT / "ui_anim.h").write_text(
    "#pragma once\n"
    "typedef struct { unsigned first, count, frame_ms, loop; } UiAnimation;\n"
    "enum { ANIM_IDLE, ANIM_CHEERS, ANIM_WIN, ANIM_LOSE };\n"
    "static const UiAnimation ui_animation[4] = {\n" +
    "".join("    {%d, %d, %d, %d},\n" % clips.get(state, (0, 0, 83, 0)) for state in STATES) +
    "};\n", encoding="ascii")
print(f"UI: {len(tiles)} {'local' if args.assets else 'solid'} tiles, {sum(c[1] for c in clips.values())} animation frames")
