"""Bind WB_TrickList to the current save format (no learned tricks yet)."""
from copy import deepcopy
import json

from menu_bindings import _MenuWidgets, _props
from original_widgets import color, package_ref


def _selectable(folder):
    props = folder / "properties"
    index = json.loads((props / "index.json").read_bytes())
    ids = []
    for name, item in index.items():
        if "/MainGame/SkillItem/DA_SkillItemV2_" not in name:
            continue
        card = json.loads((props / item["file"]).read_bytes())[0]["Properties"]
        # Temporary status cards (101..104 and 201..204) cannot be selected.
        if card.get("bCanSelect", True):
            ids.append(card["SkillItemID"])
    return sorted(ids)


def _populate(page, path, card_ref, row_name, ids):
    # TopRow and BottomRow are empty HBoxes populated by BCS_TrickListWidget.
    # Append to the private document so the original slot references remain valid.
    row = _props(page, row_name)
    row["Slots"] = []
    for skill_id in ids:
        slot = {"ObjectPath": f"{path}.{len(page)}"}
        card = {"ObjectPath": f"{path}.{len(page)+1}"}
        row["Slots"].append(slot)
        page.append({"Name": f"Slot_{skill_id}", "Type": "HorizontalBoxSlot",
                     "Properties": {"Content": card}})
        page.append({"Name": f"Card_{skill_id}", "Type": "WB_TrickList_Card_C",
                     "Class": card_ref, "Properties": {"Slot": slot}})


def _focus(items, index, style):
    # The generic Slate renderer handles image brushes but not this button's
    # outline. Its 4 native units become a single pixel on the upper screen.
    cards = [item for item in items if item["source_widget"] == "CardImage"]
    if len(cards) != 10:
        raise ValueError("Expected ten original trick backs")
    item = cards[index]
    x, y, w, h = item["rect"]
    pad = style["NormalPadding"]
    x -= pad["Left"]
    y -= pad["Top"]
    w += pad["Left"] + pad["Right"]
    h += pad["Top"] + pad["Bottom"]
    hover = style["Hovered"]
    edge = hover["OutlineSettings"]
    width = edge["Width"]
    def rect(bounds, tint):
        return {"kind": "rect", "source_widget": "NavButton", "source": item["source"],
                "rect": list(bounds), "tint": color(tint)}
    background = [rect((x, y, w, h), hover["TintColor"])]
    for strip in ((x, y, w, width), (x, y+h-width, w, width),
                  (x, y+width, width, h-2*width), (x+w-width, y+width, width, h-2*width)):
        background.append(rect(strip, edge["Color"]))
    i = items.index(item)
    return items[:i] + background + items[i:]


def trick_layers(w, emit):
    """Indices 0..4 and 5..9 follow the two rows. Index 10 is BackButton."""
    menus = _MenuWidgets(w, False)
    path = next(key for key in menus.widgets if key.endswith("/WB_TrickList"))
    page = menus.widgets[path] = deepcopy(menus.widgets[path])
    defaults = menus.defaults[path]
    card_path = package_ref(defaults["CardClass"])
    card = menus.widgets[card_path] = deepcopy(menus.widgets[card_path])
    back = _props(card, "CardImage")["Brush"]["ResourceObject"]
    if package_ref(back) != package_ref(defaults["CardBackTexture"]["AssetPathName"]):
        raise ValueError("WB_TrickList_Card does not show CardBackTexture")
    _props(card, "NewBadge")["Visibility"] = "ESlateVisibility::Collapsed"
    _props(page, "RankDialogDim")["Visibility"] = "ESlateVisibility::Collapsed"
    dim = _props(page, "Dim")
    dim["Brush"]["DrawAs"] = "ESlateBrushDrawType::Image"
    dim["RenderOpacity"] = dim["ColorAndOpacity"]["A"]
    style = _props(card, "NavButton")["WidgetStyle"]
    _props(card, "ButtonSlot_0")["Padding"] = style["NormalPadding"]
    ids = _selectable(w.folder)
    # TopRowCount is a native default omitted from the cooked template. Split
    # the ten selectable IDs evenly for D-pad navigation on the two source rows.
    count = defaults.get("TopRowCount", len(ids)//2)
    if count != 5 or len(ids) != 10:
        raise ValueError("Trick list and 3DS navigation grid disagree")
    _populate(page, path, defaults["CardClass"], "TopRow", ids[:count])
    _populate(page, path, defaults["CardClass"], "BottomRow", ids[count:])
    items = menus.page("WB_TrickList")
    for i in range(len(ids)):
        emit(f"trick_{i}", _focus(items, i, style))
    menus.focus = "BackButton"
    emit("trick_10", menus.page("WB_TrickList"))
