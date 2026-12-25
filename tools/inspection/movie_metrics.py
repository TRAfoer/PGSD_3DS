"""Local inspection only. Summarise movie samples without saving image or sound data.

Requires pak_inventory.py output, ffmpeg on PATH and numpy. Pass a game root or
Pak file. --temporal also decodes every frame in the Fam group for differences.
"""
import argparse
import csv
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2] / ".local"
OUT = ROOT / "metrics"


def records(name):
    with (ROOT / "pak" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def sample(pak, item, movie, temporal):
    start, size = int(item["data_offset"]), int(item["packed"])
    if item["method"] != "stored" or size != int(movie["bytes"]):
        raise ValueError(movie["path"])
    url = f"subfile,,start,{start},end,{start+size},,:{pak}"
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-threads", "1",
           "-filter_threads", "1", "-i", url]
    full = temporal and movie["group"] == "Fam"
    n = int(movie["frames"]) if full else 1
    data = subprocess.check_output(cmd + ["-v", "error", "-an", "-vf",
        "scale=160:90:flags=area", "-fps_mode", "passthrough", "-frames:v", str(n),
        "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"], timeout=90)
    a = np.frombuffer(data, dtype="u1").reshape(n, 90, 160, 3)
    corners = np.stack([a[:, :4, :4], a[:, :4, -4:], a[:, -4:, :4], a[:, -4:, -4:]], 1)
    med = np.median(corners, axis=(2, 3))
    def green(rgb):
        r, g, b = np.moveaxis(rgb, -1, 0)
        return (r <= 70) & (g >= 180) & (b <= 70)
    cover = green(a).mean(axis=(1, 2))
    peak = rms = "none"
    if movie["audio"] != "none":
        proc = subprocess.run(cmd + ["-vn", "-af",
            "astats=measure_perchannel=none:measure_overall=Peak_level+RMS_level",
            "-f", "null", "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            check=True, timeout=45)
        peak, rms = re.findall(r"(?:Peak|RMS) level dB: (\S+)", proc.stderr.decode(errors="replace"))
    mad = np.abs(np.diff(a.astype(np.int16), axis=0)).mean(axis=(1, 2, 3)) if n > 1 else np.empty(0)
    return dict(path=movie["path"], group=movie["group"], sampled=n,
        first_corner_medians=json.dumps(med[0].tolist(), separators=(",", ":")),
        first_green_corners=int(green(med[0]).sum()), first_green_fraction=round(cover[0], 5),
        all_green_corners_frames=int(green(med).all(axis=1).sum()),
        green_fraction_min=round(min(cover), 5), green_fraction_mean=round(cover.mean(), 5),
        peak_dbfs=peak, rms_dbfs=rms, pairs=n-1, identical=int((mad == 0).sum()),
        mad_below_0_5=int((mad < 0.5).sum()), mad_below_1=int((mad < 1).sum()))


def group_stats(rows):
    return dict(count=len(rows), first_green_4=sum(r["first_green_corners"]==4 for r in rows),
        first_green_ge3=sum(r["first_green_corners"]>=3 for r in rows),
        first_green_range=[f(r["first_green_fraction"] for r in rows) for f in (min,max)],
        no_audio=sum(r["peak_dbfs"]=="none" for r in rows),
        silent=sum(r["peak_dbfs"]=="-inf" for r in rows),
        peak_above_minus60=sum(r["peak_dbfs"]!="none" and float(r["peak_dbfs"])>-60 for r in rows),
        **{k: sum(r[k] for r in rows) for k in
           ("sampled","all_green_corners_frames","pairs","identical","mad_below_0_5","mad_below_1")})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--temporal", action="store_true")
    args = p.parse_args()
    pak = args.path.resolve()
    if pak.is_dir():
        pak, = pak.glob("*/Content/Paks/*.pak")
    items = {r["path"].split("/Movie/",1)[1]:r for r in records("files.tsv") if "/Movie/" in r["path"]}
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda m:sample(pak,items[m["path"]],m,args.temporal),records("movies.tsv")))
    stats = {g:group_stats([r for r in rows if r["group"]==g]) for g in sorted({r["group"] for r in rows})}
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/"movies.tsv").open("w",encoding="utf-8",newline="") as out:
        t = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t",lineterminator="\n")
        t.writeheader()
        t.writerows(rows)
    report = json.dumps(stats,indent=2)
    (OUT/"summary.json").write_text(report+"\n",encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
