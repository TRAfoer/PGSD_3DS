"""Compile WB_Choise hand and label tracks into small, GPU-independent C curves."""
import json
from pathlib import Path
import sys


MODES = ("FadeIn", "Yes", "No", "FadeOut", "Focus_HandLeft", "Focus_HandRight", "No_Loop")
HANDS = ("Hand_L", "Hand_R")
LABELS = ("Root_Hand_Left_text", "Root_Hand_text_Right")
FOCUS_ROOTS = ("Root_Hand_Left", "Root_Hand_Right")


def curve(channel, baseline):
    """Read the original zero-tangent cubic keys, in milliseconds."""
    rate = channel["TickResolution"]
    times = channel["Times"]
    values = channel["Values"]
    if not times or len(times) != len(values):
        raise ValueError("Missing WB_Choise keys")
    result = []
    for time, key in zip(times, values):
        if key["InterpMode"] != 2 or any(key["Tangent"].values()):
            raise ValueError("WB_Choise requires a different interpolation mode")
        ms, remainder = divmod(time["Value"] * 1000 * rate["Denominator"], rate["Numerator"])
        if remainder or (result and ms <= result[-1][0]):
            raise ValueError("Expected ordered, millisecond-aligned WB_Choise keys")
        result.append((ms, key["Value"] - baseline))
    return result


def expression(keys):
    """Use one segment per interval, holding the endpoints past the last key."""
    result = f"{float(keys[-1][1])}f"
    for (begin, a), (end, b) in reversed(list(zip(keys, keys[1:]))):
        segment = f"hand_motion_cubic(ms,{begin},{end},{float(a)}f,{float(b)}f)"
        result = segment if end == keys[-1][0] else f"ms<{end} ? {segment} :\n            {result}"
    return result


def generate(root):
    folder = Path(root) / "properties"
    index = json.loads((folder / "index.json").read_bytes())
    entry, = [v for k, v in index.items() if k.endswith("/UI/Choice/WB_Choise.uasset")]
    objects = json.loads((folder / entry["file"]).read_bytes())
    animations = {o["Properties"]["DisplayLabel"]: o["Properties"] for o in objects
                  if o["Type"] == "WidgetAnimation"}
    widgets = {o["Name"]: o.get("Properties", {}) for o in objects}

    def resolve(ref):
        return objects[int(ref["ObjectPath"].rsplit(".", 1)[1])]["Properties"]

    def function(name, labels):
        targets = LABELS if labels else HANDS
        lines = [f"static inline void {name}(unsigned mode,unsigned ms,unsigned side,",
                 "                               float *x,float *y,float *alpha)",
                 "{", "    *x=0; *y=0; *alpha=1;", "    switch (mode) {"]
        for mode, label in enumerate(MODES):
            anim = animations[label]
            scene = resolve(anim["MovieScene"])
            bindings = {b["AnimationGuid"]: b for b in anim["AnimationBindings"]}
            lines.append(f"    case {mode}: /* {label} */")
            start = len(lines)
            for group in scene["ObjectBindings"]:
                binding = bindings[group["ObjectGuid"]]
                widget = binding["WidgetName"]
                if binding["bIsRootWidget"] or widget == "CanvasPanel_12":
                    condition = ""
                elif widget in targets:
                    condition = f"if (side=={targets.index(widget)}) "
                elif labels and widget in FOCUS_ROOTS:
                    condition = f"if (side=={FOCUS_ROOTS.index(widget)}) "
                else:
                    continue
                for ref in group["Tracks"]:
                    track = resolve(ref)
                    section_ref, = track["Sections"]
                    section = resolve(section_ref)
                    prop = track["PropertyBinding"]["PropertyName"]
                    if prop == "RenderOpacity":
                        channels = [("alpha", "FloatCurve", 0)]
                    elif prop == "RenderTransform":
                        mask = section["TransformMask"]["Mask"]
                        if mask & ~3:
                            raise ValueError("Unexpected non-translation hand transform")
                        base = widgets[widget].get("RenderTransform", {}).get("Translation", {})
                        channels = [(axis, key, base.get(axis.upper(), 0))
                                    for bit, axis, key in ((1, "x", "Translation"), (2, "y", "Translation[1]"))
                                    if mask & bit]
                    else:
                        raise ValueError(f"Unexpected hand property {prop}")
                    for axis, key, base in channels:
                        keys = curve(section[key], base)
                        if axis != "alpha" and all(value == 0 for _, value in keys):
                            continue
                        op = "*=" if axis == "alpha" else "+="
                        lines.append(f"        {condition}*{axis} {op} {expression(keys)};")
            # No_Loop only has a caption transform. Its hand animation
            # comes from T2DArray_Choise_No, not a UMG translation.
            if len(lines) == start and not (label == "No_Loop" and not labels):
                raise ValueError(f"No {name} track for {label}")
            lines.append("        break;")
        lines.extend(["    }", "}", ""])
        return "\n".join(lines)

    return """/* Generated from WB_Choise. Offsets use the native 1920x1080 canvas. */
#pragma once
static inline float hand_motion_cubic(unsigned ms,unsigned start,unsigned end,float a,float b)
{
    if (ms<=start) return a;
    if (ms>=end) return b;
    float t=(float)(ms-start)/(end-start);
    return a+(b-a)*t*t*(3-2*t);
}
""" + function("hand_motion", False) + function("hand_text_motion", True)


if __name__ == "__main__":
    source, output = map(Path, sys.argv[1:])
    output.write_text(generate(source), encoding="ascii")
