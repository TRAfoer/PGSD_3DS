"""Convert every original movie, preserving frames/timing in streamable GPU format."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from pak_inventory import inventory, probe
from original import key_green

MAGIC = b"PGMOV001"
PORTRAIT = b"PGMOV002"
HEADER = struct.Struct("<8s8I")
ENTRY = struct.Struct("<4I")
WINDOW = struct.Struct("<II")


@lru_cache(maxsize=12)
def morton_order(tw,th):
    y,x=np.indices((th,tw),dtype=np.uint32)
    bits=(x&1)|((y&1)<<1)|((x&2)<<1)|((y&2)<<2)|((x&4)<<2)|((y&4)<<3)
    return (((y>>3)*(tw>>3)+(x>>3))*64+bits).ravel()


def tile_rgba4(image, tw, th):
    """PICA200 Morton tiled, bottom-origin RGBA4 texture bytes."""
    pixels = np.zeros((th, tw, 4), np.uint8)
    rgba = np.asarray(image.convert("RGBA"))
    height, width = rgba.shape[:2]
    pixels[th-height:, :width] = rgba[::-1]
    p = pixels.astype(np.uint16) >> 4
    values = (p[..., 0] << 12) | (p[..., 1] << 8) | (p[..., 2] << 4) | p[..., 3]
    out = np.empty(tw * th, dtype="<u2")
    out[morton_order(tw,th)] = values.ravel()
    return out.tobytes()


def portrait_window(frames,width):
    """A single source-space X window per clip. Never trim a visible pixel."""
    boxes=[box for frame in frames if (box:=frame.getbbox())]
    if width<=512 or not boxes:return (0,min(width,512))
    lo=min(box[0] for box in boxes)
    hi=max(box[2] for box in boxes)
    if hi-lo+4>512:return (0,width)
    left=max(0,min(width-512,(hi+lo-512)//2))
    return (left,512)


def source_id(path):
    return hashlib.sha256(path.encode("utf8")).hexdigest()[:16]


def convert_movie(pak, row, out):
    metadata = probe(pak, row)
    relative = metadata["path"]
    ident = source_id(relative)
    destination = out / (ident + ".m3d")
    source_w, source_h = map(int, metadata["resolution"].split("x"))
    portrait=metadata["group"]=="Fam"
    scale = min(800 / source_w, 450 / source_h) if portrait else min(400 / source_w, 240 / source_h)
    width, height = round(source_w * scale), round(source_h * scale)
    tw, th = (max(8, 1 << (size-1).bit_length()) for size in (width, height))
    num, den = map(int, metadata["fps"].split("/"))
    step = 120 * den // num
    if num * step != 120 * den:
        raise ValueError(f"Unsupported non-integral 120Hz timing: {relative}")
    alpha = metadata["group"] in ("Fam", "Player")
    count = metadata["frames"]
    data_offset = HEADER.size + ENTRY.size * count + (WINDOW.size if portrait else 0)
    start, size = row["data_offset"], row["packed"]
    url = f"subfile,,start,{start},end,{start+size},,:{pak}"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-filter_threads", "1",
               "-i", url, "-an", "-vf", f"scale={width}:{height}:flags=lanczos",
               "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    temporary = destination.with_suffix(".tmp")
    entries, decoded_hash = [], hashlib.sha256()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    def read_image(frame):
        raw=process.stdout.read(width*height*3)
        if len(raw)!=width*height*3:
            raise ValueError(f"Missing frame {frame}/{count}: {relative}")
        rgb=np.frombuffer(raw,np.uint8).reshape(height,width,3)
        return key_green(rgb) if alpha else Image.fromarray(rgb).convert("RGBA")
    left,stored_width=0,width
    try:
        with temporary.open("w+b") as stream:
            if portrait:
                # Decode once from the original stream. A fixed window keeps
                # successive poses registered to the same world-space plane.
                images=[read_image(i) for i in range(count)]
                left,stored_width=portrait_window(images,width)
                tw=max(8,1<<(stored_width-1).bit_length())
            # Include a prefiltered level for the ordinary 512-wide portrait
            # pages. Wide action clips keep their existing 1 MiB decode cap.
            mip=portrait and tw==512
            stream.write(HEADER.pack(PORTRAIT if portrait else MAGIC, width, height, tw, th, count, step, int(alpha)|(int(mip)<<1), data_offset))
            if portrait:stream.write(WINDOW.pack(left,stored_width))
            stream.write(bytes(ENTRY.size * count))
            for frame in range(count):
                image=images[frame].crop((left,0,left+stored_width,height)) if portrait else read_image(frame)
                pixels = tile_rgba4(image, tw, th)
                if mip:
                    half=image.resize((stored_width//2,height//2),Image.Resampling.LANCZOS)
                    pixels+=tile_rgba4(half,tw//2,th//2)
                decoded_hash.update(pixels)
                compressed = zlib.compress(pixels, 6)
                entries.append((stream.tell(), len(compressed), len(pixels), zlib.crc32(pixels)))
                stream.write(compressed)
            if process.stdout.read(1):
                raise ValueError(f"Unexpected extra frames: {relative}")
            error = process.stderr.read()
            if process.wait(timeout=20):
                raise RuntimeError(error.decode(errors="replace"))
            stream.seek(data_offset-ENTRY.size*count)
            for entry in entries:
                stream.write(ENTRY.pack(*entry))
        temporary.replace(destination)
    except BaseException:
        process.kill()
        process.wait()
        temporary.unlink(missing_ok=True)
        raise
    maximum = max(entry[1] for entry in entries)
    result = dict(id=ident, source=relative, file=destination.name, group=metadata["group"],
        frames=count, source_size=[source_w, source_h], display_size=[width, height],
        texture_size=[tw, th], step_120hz=step, duration_120hz=count*step, alpha=alpha,
        source_stored_sha1=row["packed_sha1"], decoded_rgba4_sha256=decoded_hash.hexdigest(),
        file_sha256=hashlib.sha256(destination.read_bytes()).hexdigest(),
        file_bytes=destination.stat().st_size, largest_frame_bytes=maximum,
        source_fps=metadata["fps"], has_audible_movie_track=metadata["group"] == "Logo")
    if portrait:
        result["source_window"]=[left,0,stored_width,height]
        result["levels"]=1+int(mip)
    print(f"Media {relative}: {count} frames, {width}x{height}, {destination.stat().st_size:,} B", flush=True)
    return result


def convert(game, out, jobs=3, portraits_only=False):
    pak, = game.glob("*/Content/Paks/*.pak")
    with pak.open("rb") as stream:
        rows, info = inventory(stream)
    movies = [row for row in rows if "/Movie/" in row["path"] and row["path"].endswith(".mp4")]
    out.mkdir(parents=True, exist_ok=True)
    retained=[]
    if portraits_only:
        previous=json.loads((out/"index.json").read_bytes())
        if info["index_sha1"]!=previous["pak_index_sha1"]:
            raise ValueError("Original movie catalogue changed. Cannot mix source revisions.")
        retained=[clip for clip in previous["clips"] if clip["group"]!="Fam"]
        movies=[row for row in movies if "/Movie/Fam/" in row["path"]]
        if {row["packed_sha1"] for row in movies}!={clip["source_stored_sha1"] for clip in previous["clips"] if clip["group"]=="Fam"}:
            raise ValueError("Portrait movie identity mismatch")
    with ThreadPoolExecutor(jobs) as pool:
        clips = list(pool.map(lambda row: convert_movie(pak, row, out), movies))
    clips.extend(retained)
    clips.sort(key=lambda row: row["source"])
    report = dict(format="PGMOV001+PGMOV002", clock_hz=120, pak_index_sha1=info["index_sha1"],
                  source_movies=len(clips), converted_movies=len(clips),
                  frames=sum(row["frames"] for row in clips),
                  file_bytes=sum(row["file_bytes"] for row in clips), clips=clips)
    (out / "index.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    # Fixed, bounded binary source-name catalogue for the 3DS runtime.
    with (out / "catalog.bin").open("wb") as stream:
        stream.write(struct.pack("<8sI", b"PGMED001", len(clips)))
        for clip in clips:
            path = clip["source"].encode("utf8")
            if len(path) >= 224:
                raise ValueError("Movie source path exceeds runtime catalogue field")
            stream.write(clip["id"].encode("ascii")+bytes(8)+path+bytes(224-len(path)))
    print(f"All media: {len(clips)} movies, {report['frames']} frames, {report['file_bytes']:,} bytes", flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-full/media")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--portraits-only",action="store_true")
    args = parser.parse_args()
    convert(args.game.resolve(), args.out.resolve(), args.jobs,args.portraits_only)


if __name__ == "__main__":
    main()
