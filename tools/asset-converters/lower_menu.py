"""Reflow original menu brushes in UMG coordinates for the native lower LCD."""
from itertools import pairwise

CANVAS = (1536, 1152)
LCD = (320, 240)
DX, DY = -192, 36
COIN, ROUND, STATS = 55, -360, -30
ROW_X, ROW_STEP = 166, 614
VALUE, TRACK, LENGTH = 258, 292, 248
CONFIRM = ("challenge_confirm_", "title_quit_", "pause_quit_", "pause_title_")


def table_layers(panel, export):
    """Reuse the counter's own UV island and the full mat on the lower LCD."""
    textures="/Game/Bacchus/Art/Enviroment/Prop/Texture/"
    # The tabletop occupies the centre-left island. Exclude the edge bleed
    # of the UV atlas. Tint both pieces to match the shaded counter upstairs.
    wood=dict(kind="image",source_widget="Table",resource=textures+"T_Table01_C",
              rect=(0,0,1280,960),source_rect=(226,270,506,480),tint=(136,98,119,255))
    mat=dict(kind="image",source_widget="Mat",resource=textures+"T_MAT_BASE",
             rect=(32,210,1216,446),tint=(157,145,177,255))
    export("lcd_table",[wood,mat],(1280,960),LCD)

    # Extract only the original DrinkDeckBonus plate and its brush stroke.
    # Static text was typeset at a much smaller scale for the upper LCD.
    parts={p["source_widget"]:p for p in panel}
    plate=dict(parts["DialogueBox"],rect=(184,186,912,270))
    obi=dict(parts["DialogueBox_Obi"],rect=(360,208,560,54))
    export("lcd_bonus_plate",[plate,obi],(1280,960),LCD)


def menu_alias(name):
    return name.startswith(("title_", "pause_", "volume_", "trick_", "challenge_confirm_")) or \
        name in ("choice", "choice_focus")


def frame(item):
    # The four corners AND four mid-edge carvings are fixed. Only the two
    # plain rails between each adjacent pair can change length.
    assert item["resource"].endswith("/T_MainGame_RunSkillFrame")
    assert tuple(item["rect"]) == (0, 0, 1920, 1080)
    xs = (0, 390, 672, 1248, 1530, 1920)
    ys = (0, 340, 416, 664, 740, 1080)
    tx = (0, 390, 480, 1056, 1146, CANVAS[0])
    ty = (0, 340, 452, 700, 812, CANVAS[1])
    for (x, r), (u, a) in zip(pairwise(tx), pairwise(xs)):
        for (y, b), (v, c) in zip(pairwise(ty), pairwise(ys)):
            yield dict(item, rect=(x, y, r-x, b-y), source_rect=(u, v, a, c))


def confirmation(items):
    """Use the original brushes and fonts at the full new material resolution."""
    row = 0
    for p in items:
        name = p["source_widget"]
        if name == "Dim":
            yield dict(p, rect=(0, 0, *CANVAS))
        elif name == "MessageBorder":
            yield dict(p, rect=(120, 180, 1296, 360))
        elif name == "MessageText":
            lines = p["text"].splitlines()
            assert 1 <= len(lines) <= 2
            for i, line in enumerate(lines):
                centre = 360 + (i-(len(lines)-1)/2)*110
                yield dict(p, text=line, size=58, rect=(180, centre-58, 1176, 116))
        elif name == "NavButton":
            yield dict(p, rect=(288, 576+206*row, 960, 168))
        elif name == "NavText":
            yield dict(p, size=60, rect=(288, 596+206*row, 960, 128))
            row += 1
        else:
            raise ValueError(f"Unbound confirmation control: {name}")
    assert row == 2


def adjust(alias, p):
    name = p["source_widget"]
    x, y, w, h = p["rect"]
    # Fixed-size components share the centre of the new safe area by default.
    if name in ("Dim", "InputBlocker"):
        return (0, 0, *CANVAS)
    if name in ("HeadingFrameImage", "HeadingTextBlock"):
        return x+DX, y, w, h
    if name == "BackgroundImage":
        return x+DX, y+DY, w, h
    if alias in ("choice", "choice_focus"):
        return 240, 484, 1056, 184
    if name in ("NavButton", "NavText") and y >= 860:  # bottom row
        return x+(-400 if x > 1400 else DX), y+DY, w, h
    if alias.startswith("pause_"):
        dx = COIN if name == "CoinBand" else ROUND if name == "RoundBand" else \
            -160 if name in ("NavButton", "NavText") else STATS
        return x+dx, y+DY, w, h
    if alias.startswith("volume_"):
        if p["source"].endswith("/WB_Setting_VolumeRow"):
            left = ROW_X + (ROW_STEP if x >= 980 else 0)
            # Column is determined from the owning row, not the glyph:
            # right arrow of the left column ends at design x=922.
            if name == "NavButton":
                return left, y+DY, 590, h
            if name == "Slider":
                return left+TRACK, y+DY, LENGTH, h
            shift = {"Label": 16, "LeftArrowText": 262, "RightArrowText": 546}[name]
            return left+shift, y+DY, w, h
        if name in ("SectionButton", "SelectedImage", "Label"):
            col = round((x+w/2-426.6667)/(1600/3))
            left = 166+408*col
            if name == "Label":
                return left+(388-w)/2, y+DY, w, h
            return left, y+DY, 388, h
        if name in ("NavButton", "NavText"):  # default volume
            return x-400, y+DY, w, h
    return x+DX, y+DY, w, h


def gallery_title(items, focus):
    # Reuse the title's own two brush states, including their text colors.
    pairs = [(p,q) for p,q in pairwise(items) if p["source_widget"]=="NavButton"
             and q["source_widget"]=="NavText" and abs(p["rect"][0]+p["rect"][2]/2-960)<1]
    assert len(pairs)==5
    labels = [q["text"] for p,q in pairs]
    labels.insert(4, "鉴赏")
    styles = {p["resource"].endswith("Hovered_"):(p,q) for p,q in pairs}
    for item in items:
        if item["source_widget"]=="Frame":
            yield from frame(item)
    for row,label in enumerate(labels):
        p,q = styles[row==focus]
        y = 120 + row*156
        yield dict(p,rect=(360,y,816,124))
        yield dict(q,text=label,size=56,rect=(360,y+2,816,108))


def title_menu(items):
    # Five live WB_Title commands, in D-pad order. The upper LCD owns Logozn.
    # The desktop-only external links and delete control have no 3DS actions.
    row = 0
    for p in items:
        name = p["source_widget"]
        x, _, w, _ = p["rect"]
        if name == "Frame":
            yield from frame(p)
        elif name == "©Alliance Arts Inc.":
            yield dict(p, rect=(1086, 962, 318, 24), size=19)
        elif abs(x+w/2-960) < 1:
            y = 144 + row*180
            if name == "NavButton":
                yield dict(p, rect=(360, y, 816, 144))
            elif name == "NavText":
                yield dict(p, size=59, rect=(360, y+8, 816, 116))
                row += 1
    assert row == 5


def reflow(alias, items):
    if alias.startswith(CONFIRM):
        return list(confirmation(items))
    if alias.startswith("title_"):
        return list(title_menu(items))
    result = []
    for item in items:
        if item["source_widget"] == "Frame":
            result.extend(frame(item))
        else:
            result.append(dict(item, rect=adjust(alias, item)))
    return result


def write_touch_regions(path, layers):
    """Use the same reflowed UMG brushes as the lower screen textures."""
    def rects(layer, name="NavButton"):
        return [p["rect"] for p in layers["lcd_"+layer]["primitives"]
                if p["source_widget"] == name]

    def by_row(items):
        return sorted(items, key=lambda r: (r[1], r[0]))

    title = [r for r in rects("title_0") if abs(r[0]+r[2]/2-CANVAS[0]/2) < 1]
    pause = by_row(rects("pause_0"))
    confirm = rects("challenge_confirm_0")
    assert all(rects(alias+"0") == confirm for alias in CONFIRM)
    reset, *rows, ok, back = rects("volume_0")
    # Runtime order is master, effects, music, voice, OK, back, reset.
    groups = [("title_hits", sorted(title, key=lambda r:r[1]), 6),
              ("pause_hits", pause, 5), ("confirm_hits", confirm, 2),
              ("sound_hits", by_row(rows)+[ok, back, reset], 7),
              ("tracks", by_row(rects("volume_0", "Slider")), 4),
              ("choice_hit", rects("choice"), 1)]
    out = ["/* Generated lower LCD button rectangles in pixels. */"]
    for name, items, count in groups:
        assert len(items) == count, name
        out.append(f"static const MenuRect {name}[] = {{")
        for x, y, w, h in items:
            coords = (x, y, x+w, y+h)
            pixels = [round(c*LCD[i%2]/CANVAS[i%2]) for i,c in enumerate(coords)]
            out.append("    {"+",".join(map(str,pixels))+"},")
        out.append("};")
    path.write_text("\n".join(out)+"\n", encoding="ascii")


def write_header(path):
    # Values drawn in C (coins, hit points, turn, volume handles) move with
    # the exported backing brushes. Keep the two transforms in sync.
    path.write_text(f"""/* Generated by lower_menu.py. Native UMG units except output viewport. */
static const MenuLayout lower_layout={{
    .prefix="lcd_", .width={LCD[0]}, .height={LCD[1]}, .top=0, .offset_y={DY},
    .coin={COIN}, .round={ROUND}, .stats={STATS},
    .row_x={ROW_X}, .row_step={ROW_STEP}, .value={VALUE}, .track={TRACK}, .length={LENGTH}
}};
""", encoding="ascii")
