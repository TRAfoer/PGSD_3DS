"""Convert the installed game's coin emblem into a 48-pixel launcher icon.

This adapter targets the inspected plain UE 5.8 IoStore v8 build. It reads only
the selected texture and its top mip, verifies the container chunk hashes, and
writes local PNG output plus provenance. It does not require cached reports.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from PIL import Image, ImageOps
import texture2ddecoder as decoder

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from zen_inventory import IoStore, names, require
from content_checks import bulk_table, texture

ICON_PACKAGE = (
    "/Game/Bacchus/Art/UI/Daialogue/Bacchus_GUI_10_CoinFlip_psd/"
    "Bacchus_GUI_10_CoinFlip_coin_back"
)


def decode_texture(chunk, payload, info):
    """Decode one checked top mip to straight RGBA, including its source alpha."""
    fmt, width, height, levels, location = texture(chunk, payload, info)
    body = chunk[info["header"]:]
    offset, size, flags = bulk_table(chunk)[0]
    raw = (body if flags & 0x40 else payload)[offset:offset + size]
    codecs = {
        "PF_BC7": decoder.decode_bc7,
        "PF_DXT5": decoder.decode_bc3,
        "PF_DXT1": decoder.decode_bc1,
        "PF_BC5": decoder.decode_bc5,
    }
    if fmt in codecs:
        pixels = codecs[fmt](raw, width, height)
        image = Image.frombytes("RGBA", (width, height), pixels, "raw", "BGRA")
    elif fmt == "PF_B8G8R8A8":
        image = Image.frombytes("RGBA", (width, height), raw, "raw", "BGRA")
    elif fmt == "PF_G8":
        image = Image.frombytes("L", (width, height), raw).convert("RGBA")
    else:
        raise ValueError(f"Unsupported texture format: {fmt}")
    return image, {"format": fmt, "size": [width, height],
                   "mips": levels, "top_mip": location}


def launcher_icon(image):
    """Fit visible art inside 48x48 without stretching or flattening alpha."""
    rgba = image.convert("RGBA")
    bounds = rgba.getchannel("A").getbbox()
    require(bounds is not None, "Empty launcher art")
    artwork = ImageOps.contain(rgba.crop(bounds), (48, 48), Image.Resampling.LANCZOS)
    icon = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    icon.alpha_composite(artwork, ((48 - artwork.width) // 2,
                                 (48 - artwork.height) // 2))
    return icon, list(bounds)


def convert(game, out, package=ICON_PACKAGE):
    game, out = Path(game).resolve(), Path(out).resolve()
    require(package.startswith("/Game/") and ".." not in package.split("/"),
            "Expected a /Game package path")
    toc = game / game.name / "Content/Paks" / (game.name + "-Windows.utoc")
    store = IoStore(toc)
    source = game.name + "/Content/" + package.removeprefix("/Game/")
    matches = [index for index, path in store.paths.items()
               if path == source + ".uasset" and store.chunks[index][2][-1] == 1]
    require(len(matches) == 1, f"Texture package not found: {package}")
    index, = matches
    with store.ucas.open("rb") as stream:
        chunk = store.read(stream, index)
        header = struct.unpack_from("<15I", chunk)
        require(not header[0] and 60 <= header[8] <= header[9] <= header[12]
                <= header[1] <= len(chunk), "Unsupported Zen package")
        pool, _ = names(chunk, 60)
        require(package in pool and header[3] == 0 and pool[header[2]] == package,
                "Unexpected texture package name")
        info = {"header": header[1], "name": package, "names": pool}
        bulk_matches = [i for i, path in store.paths.items()
                        if path.rsplit(".", 1)[0] == source
                        and store.chunks[i][2][-1] == 2]
        require(len(bulk_matches) <= 1, "Ambiguous bulk texture data")
        payload = store.read(stream, bulk_matches[0]) if bulk_matches else b""
    image, description = decode_texture(chunk, payload, info)
    icon, bounds = launcher_icon(image)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "ICON.png"
    icon.save(target)
    report = {
        "adapter": "UE5.8-IoStore-v8-coin-icon-v1",
        "package": package,
        "container": toc.name,
        "utoc_sha256": hashlib.sha256(toc.read_bytes()).hexdigest(),
        "package_chunk_blake3_20": store.chunks[index][3].hex(),
        "package_sha256": hashlib.sha256(chunk).hexdigest(),
        "bulk_sha256": hashlib.sha256(payload).hexdigest() if payload else None,
        "source": description,
        "alpha_crop": bounds,
        "output": {"file": target.name, "size": list(icon.size),
                   "sha256": hashlib.sha256(target.read_bytes()).hexdigest()},
    }
    (out / "texture-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"ICON.png: {description['format']} {image.width}x{image.height} -> 48x48")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="Steam game installation directory")
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-assets")
    parser.add_argument("--package", default=ICON_PACKAGE,
                        help="A /Game Texture2D package; the coin emblem is the default")
    args = parser.parse_args()
    convert(args.game, args.out, args.package)


if __name__ == "__main__":
    main()
