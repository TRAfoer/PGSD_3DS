"""Load the project's ordered sprite slots from optional local PNG overrides."""
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat

from PIL import Image

MANIFEST = Path(__file__).with_name("slots.json")
MAX_BYTES = 1024 * 1024


def _png(path, spec):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"{path.name}: expected a regular file, links are not allowed")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError(f"{path.name}: file changed during open")
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{path.name}: PNG exceeds 1 MiB")

    # Check header dimensions before raster decoding. verify() consumes the
    # stream, so decode the same bounded bytes through a second in-memory view.
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        if image.n_frames != 1:
            raise ValueError(f"{path.name}: expected a single frame")
        if "exact" in spec:
            if image.size != tuple(spec["exact"]):
                raise ValueError(f"{path.name}: expected exactly {spec['exact']} pixels")
        else:
            width, height = spec["max"]
            if image.width > width or image.height > height:
                raise ValueError(f"{path.name}: maximum size is {width}x{height} pixels")
        image.verify()
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        pixels = image.convert("RGBA")
        pixels.info.clear()
        return pixels


def load_tiles(folder=None):
    """Return ordered, independent RGBA images. Missing files use local defaults."""
    specs = json.loads(MANIFEST.read_text(encoding="utf8"))
    base = Path(folder) if folder is not None else None
    if base is not None and not base.is_dir():
        raise ValueError(f"Missing asset directory: {base}")
    tiles = {}
    for name, slot in specs.items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            raise ValueError(f"Invalid sprite name in slots.json: {name}")
        fallback = slot.get("fallback")
        spec = specs[fallback] if fallback else slot
        image = None
        if base is not None:
            try:
                image = _png(base / f"{name}.png", spec)
            except (OSError, SyntaxError, Image.DecompressionBombError) as error:
                raise ValueError(f"{name}.png: invalid or unreadable PNG ({error})") from error
        if image is None:
            if fallback:
                image = tiles[fallback].copy()
            else:
                image = Image.new("RGBA", tuple(spec.get("exact", (16, 16))), spec["color"])
        tiles[name] = image
    return tiles
