"""Convert a small local original-asset slice; never changes the installed game."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from pak_inventory import inventory, load_metadata
from animations import SIZE

# Same costume and camera family. End clips describe Fam's result, not the player.
MOVIES = {
    "IDLE": "Fam/STANDBY_A_TYPEA_20261014/T_FAM_STANDBY_A_TYPEA_01/T_FAM_STANDBY_A_TYPEA_01.mp4",
    "CHEERS": "Fam/T_FAM_CHEERS_A_TYPEA.mp4",
    "WIN": "Fam/T_FAM_WIN_A_TYPEB.mp4",
    "LOSE": "Fam/T_FAM_RESULT_A_TYPEA_02.mp4",
}
WIDTH, HEIGHT, FPS = 640, 360, 12


def key_green(rgb):
    """Soft green matte plus despill, before resizing transparent character edges."""
    pixels = rgb.astype(np.float32)
    red, green, blue = (pixels[..., i] for i in range(3))
    excess = green - np.maximum(red, blue)
    removal = np.clip((excess - 20) / 60, 0, 1) * np.clip((green - 50) / 30, 0, 1)
    alpha = np.rint((1 - removal) * 255).astype(np.uint8)
    pixels[..., 1] = np.minimum(green, np.maximum(red, blue) + 20)
    out = np.dstack((pixels.astype(np.uint8), alpha))
    out[alpha == 0, :3] = 0
    return Image.fromarray(out)


def decode_movie(data, temporary):
    movie = temporary / "clip.mp4"
    movie.write_bytes(data)
    run = subprocess.run([
        "ffmpeg", "-v", "error", "-threads", "1", "-i", str(movie), "-an",
        "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=lanczos", "-f", "rawvideo",
        "-pix_fmt", "rgb24", "pipe:1"], capture_output=True, check=True, timeout=60)
    count, remainder = divmod(len(run.stdout), WIDTH * HEIGHT * 3)
    if remainder or not 1 <= count <= 32:
        raise ValueError(f"Unexpected decoded frame count: {count}")
    pixels = np.frombuffer(run.stdout, np.uint8).reshape(count, HEIGHT, WIDTH, 3)
    return [key_green(frame) for frame in pixels]


def convert(game, out):
    pak, = game.glob("*/Content/Paks/*.pak")
    clips, provenance = {}, []
    out.mkdir(parents=True, exist_ok=True)
    with pak.open("rb") as stream, tempfile.TemporaryDirectory(prefix="movie-", dir=out) as scratch:
        rows, info = inventory(stream)
        for state, suffix in MOVIES.items():
            row, = (r for r in rows if r["path"].endswith("/Movie/" + suffix))
            data = load_metadata(stream, row)
            frames = decode_movie(data, Path(scratch))
            clips[state] = frames
            provenance.append({"state": state, "source": row["path"],
                               "source_sha256": hashlib.sha256(data).hexdigest(),
                               "frames": len(frames), "source_stored_sha1": row["packed_sha1"]})
    # One common crop across every clip preserves character scale and position.
    boxes = [im.getchannel("A").point(lambda x: 255 if x > 192 else 0).getbbox()
             for frames in clips.values() for im in frames]
    if any(box is None for box in boxes):
        raise ValueError("An empty character frame was decoded")
    box = (max(0, min(b[0] for b in boxes)-2), max(0, min(b[1] for b in boxes)-2),
           min(WIDTH, max(b[2] for b in boxes)+2), min(HEIGHT, max(b[3] for b in boxes)+2))
    scale = min(SIZE[0] / (box[2]-box[0]), SIZE[1] / (box[3]-box[1]))
    target = (round((box[2]-box[0])*scale), round((box[3]-box[1])*scale))
    manifest = {"version": 1, "clips": {}}
    outputs = {}
    for state, frames in clips.items():
        filenames = []
        for i, frame in enumerate(frames):
            canvas = Image.new("RGBA", SIZE)
            reduced = frame.crop(box).resize(target, Image.Resampling.LANCZOS)
            canvas.paste(reduced, ((SIZE[0]-target[0])//2, SIZE[1]-target[1]))
            filename = f"ANIM_{state}_{i:03d}.png"
            canvas.save(out / filename)
            outputs[filename] = hashlib.sha256((out / filename).read_bytes()).hexdigest()
            filenames.append(filename)
        manifest["clips"][state] = {"frame_ms": 83, "loop": state == "IDLE", "frames": filenames}
    (out / "animations.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf8")
    # Retain the previous PNG-only consumer path as a static fallback.
    for state, name in (("IDLE", "PORTRAIT_IDLE"), ("CHEERS", "PORTRAIT_ACTION"), ("LOSE", "PORTRAIT_END")):
        with Image.open(out / manifest["clips"][state]["frames"][0]) as im:
            im.resize((88, 78), Image.Resampling.LANCZOS).save(out / (name+".png"))
    report = {"format": "local-original-slice-1", "pak_index_sha1": info["index_sha1"],
              "sources": provenance, "decode_size": [WIDTH, HEIGHT], "common_crop": box,
              "frame_size": SIZE, "fps": FPS, "outputs_sha256": outputs,
              "notes": ["Green-screen video converted offline to transparent RGBA sprite frames.",
                        "Clip selection is a prototype mapping, not recovered original event timing."]}
    (out / "character-report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    print(f"Original Fam: {sum(len(x) for x in clips.values())} frames, crop {box}, size {SIZE}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-assets")
    parser.add_argument("--characters-only", action="store_true")
    args = parser.parse_args()
    convert(args.game.resolve(), args.out.resolve())
    if not args.characters_only:
        for tool in ("original_audio.py", "original_textures.py"):
            subprocess.run([sys.executable, "-B", str(Path(__file__).with_name(tool)),
                            str(args.game.resolve()), "--out", str(args.out.resolve())], check=True)


if __name__ == "__main__":
    main()
