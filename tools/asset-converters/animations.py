"""Read bounded, local sprite animation clips for the 3DS UI atlas."""
import json
from pathlib import Path
import re

from slots import _png

STATES = ("IDLE", "CHEERS", "WIN", "LOSE")
SIZE = (120, 108)


def load_animations(folder=None):
    """Return ordered (state, frame_ms, loop, images) clips, or no override."""
    if folder is None:
        return []
    base = Path(folder)
    manifest = base / "animations.json"
    if not manifest.exists():
        return []
    if manifest.is_symlink() or manifest.stat().st_size > 16384:
        raise ValueError("animations.json: expected a small regular manifest")
    data = json.loads(manifest.read_text(encoding="utf8"))
    if data.get("version") != 1 or set(data.get("clips", {})) != set(STATES):
        raise ValueError("animations.json: expected version 1 and IDLE/CHEERS/WIN/LOSE")
    result, total = [], 0
    for state in STATES:
        clip = data["clips"][state]
        ms, loop, files = clip.get("frame_ms"), clip.get("loop"), clip.get("frames")
        if type(ms) is not int or not 40 <= ms <= 1000 or type(loop) is not bool:
            raise ValueError(f"{state}: invalid frame timing")
        if not isinstance(files, list) or not 1 <= len(files) <= 32:
            raise ValueError(f"{state}: expected 1..32 frames")
        total += len(files)
        if total > 64:
            raise ValueError("Animation atlas is limited to 64 frames")
        images = []
        for filename in files:
            if not isinstance(filename, str) or not re.fullmatch(r"ANIM_[A-Z]+_[0-9]{3}\.png", filename):
                raise ValueError(f"{state}: invalid frame filename")
            image = _png(base / filename, {"exact": SIZE})
            if image is None:
                raise ValueError(f"{state}: missing frame {filename}")
            images.append(image)
        result.append((state, ms, loop, images))
    return result
