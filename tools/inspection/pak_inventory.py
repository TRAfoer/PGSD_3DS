"""Local, read-only inspection of this project's UE v12 Pak. No media extraction.

Run with the installed game directory or a direct .pak path. Requires ffprobe
and the decoder built by local_kraken.py. Saves metadata under .local/pak/.
"""

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from local_kraken import decompress


OUT = Path(__file__).resolve().parents[2] / ".local/pak"


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def take(f, size):
    data = f.read(size)
    check(len(data) == size, "Unexpected end of data")
    return data


def unpack(f, fmt):
    return struct.unpack("<" + fmt, take(f, struct.calcsize("<" + fmt)))


def name(f):
    length, = unpack(f, "i")
    check(0 <= length <= 65536, "Unsupported Pak string")
    return take(f, length).rstrip(b"\0").decode()


def checked_region(f, offset, length, expected):
    f.seek(offset)
    data = take(f, length)
    check(hashlib.sha1(data).digest() == expected, f"SHA1 mismatch at {offset}")
    return data


def inventory(f):
    # This release uses the v12 footer and a directory index with UTF-8 file names.
    f.seek(-221, 2)
    crypt, magic, version, offset, length, digest = unpack(f, "16xBIIQQ20s")
    check(not crypt and magic == 0x5A6F12E1 and version == 12, "Expected plain v12 Pak")
    methods = ["stored"] + [take(f, 32).rstrip(b"\0").decode() for _ in range(5)]
    index = io.BytesIO(checked_region(f, offset, length, digest))
    mount = name(index)
    count, _ = unpack(index, "IQ")
    sections = {}
    for section in ("path_hash", "directory"):
        present, = unpack(index, "I")
        check(present == 1, f"Missing {section} index")
        sections[section] = checked_region(f, *unpack(index, "QQ20s"))
    entries = take(index, unpack(index, "I")[0])
    check(unpack(index, "I")[0] == 0 and index.tell() == length, "Unsupported entries")
    dirs = io.BytesIO(sections["directory"])
    rows = []
    for _ in range(unpack(dirs, "I")[0]):
        parent = name(dirs)
        for _ in range(unpack(dirs, "I")[0]):
            file = parent + name(dirs)
            location, = unpack(dirs, "I")
            flags, start, raw = struct.unpack_from("<III", entries, location)
            check(flags >> 29 == 7 and not (flags & (1 << 22)), file)
            f.seek(start)
            _, packed, size, method, sha = unpack(f, "QQQI20s")
            check(raw == size and method == (flags >> 23) & 63, file)
            if method:
                blocks, = unpack(f, "I")
                check(blocks == (flags >> 6) & 0xFFFF, file)
                f.seek(blocks * 16, 1)
            else:
                check(packed == size, file)
            tag, _ = unpack(f, "BI")
            check(not tag and f.tell() + packed <= offset, file)
            rows.append(dict(path=file, offset=start, data_offset=f.tell(),
                             packed=packed, raw=raw, method=methods[method],
                             packed_sha1=sha.hex()))
    check(len(rows) == len({row["path"] for row in rows}) == count, "Entry count mismatch")
    check(dirs.tell() == len(sections["directory"]), "Trailing directory data")
    for row in sorted(rows, key=lambda r: r["offset"]):
        checked_region(f, row["data_offset"], row["packed"], bytes.fromhex(row["packed_sha1"]))
    return rows, dict(version=version, mount=mount, entries=count,
                      verified_payloads=count, index_sha1=digest.hex())


def load_metadata(f, row):
    """Read one config or registry in memory. Each Pak block is independent."""
    size = row["raw"]
    check(size <= 16 * 1024 * 1024, "Unexpectedly large metadata")
    if row["method"] == "stored":
        f.seek(row["data_offset"])
        return take(f, size)
    check(row["method"] == "Oodle", row["path"])
    start = row["offset"]
    f.seek(start + 48)
    blocks, = unpack(f, "I")
    ranges = [unpack(f, "QQ") for _ in range(blocks)]
    _, block_size = unpack(f, "BI")
    data = bytearray()
    for first, last in ranges:
        f.seek(start + first)
        expected = min(block_size, size - len(data))
        chunk = decompress(take(f, last - first), expected)
        check(len(chunk) == expected, row["path"])
        data.extend(chunk)
    check(len(data) == size, row["path"])
    return bytes(data)


def configuration(get):
    project = json.loads(get(".uproject").decode("utf-8-sig"))
    lines = []
    for file in ("/DefaultGame.ini", "/DefaultEngine.ini", "/DefaultUINavSettings.ini"):
        lines += get(file).decode("utf-8-sig").splitlines()
    # Restrict output to a few non-sensitive technical settings. Never dump configs.
    keys = {"GameDefaultMap", "TitleMap", "MainGameMap", "ProjectVersion", "MainGameRuleDataAsset",
            "DefaultContextClass", "DialogueCommandClass", "MaxNestedScriptDepth", "AssetTable",
            "DialogueVoiceDirectory", "NextInputAction", "ComicMediaPlayer", "ComicMediaTexture",
            "ComicChromaKeyMaterial", "EnhancedInputContext", "FullscreenMovieSoundClass",
            "MasterSoundClass", "BGMSoundClass", "SESoundClass", "VoiceSoundClass"}
    settings = {}
    languages = []
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() in keys:
            settings[key.strip()] = value.strip()
        if key.strip() == "+SupportedLanguages":
            languages.append(re.search(r'CultureName="([^"]+)"', value)[1])
    tags = get("/DefaultGameplayTags.ini").decode("utf-8-sig")
    idle = dict(re.findall(r'Tag="Bacchus\.Anim\.Fam\.MainGame\.Idle\.([^"]+)"[^\r\n]+'
                           r'\((DA_FamAnim_STANDBY_A_TYPEA_\w+)\)', tags))
    return dict(engine=project["EngineAssociation"], languages=languages,
                modules=[m["Name"] for m in project["Modules"] if m["Type"] == "Runtime" and
                         "Shipping" not in m.get("TargetConfigurationDenyList", [])],
                settings=settings, idle_tag_hints=idle)


def registry(data):
    """This build uses a v24 cooked asset registry with fixed tag pairs and numbered names."""
    f = io.BytesIO(data)
    version, cooked, name_count, byte_count = unpack(f, "16xIIII")
    check((version, cooked) == (24, 1), "Expected a v24 cooked registry")
    f.seek(8 * (name_count + 1), 1)  # hash algorithm and name hashes
    headers = take(f, name_count * 2)
    names = []
    for header, in struct.iter_unpack(">H", headers):
        wide = bool(header & 0x8000)
        raw = take(f, (header & 0x7FFF) * (2 if wide else 1))
        names.append(raw.decode("utf-16le" if wide else "utf8"))
    check(f.tell() == 40 + name_count * 10 + byte_count, "Invalid name batch")

    def align():
        f.seek((f.tell() + 15) & ~15)

    def skip(size):
        align()
        f.seek(size, 1)

    # Tag store. This build has no numbered key/value pairs and no numbered export paths.
    align()
    (magic, simple_names, other_names, paths, other_paths, _, strings, wide_strings,
     n_bytes, n_wide, pairs, other_pairs, text_size) = unpack(f, "13I")
    check(magic == 0x12345679 and not (other_names or other_paths or other_pairs),
          "Unexpected registry tag store")
    skip(text_size)
    align()
    simple = [names[i] for i, in struct.iter_unpack("<I", take(f, simple_names * 4))]
    align()
    exports = []
    for a, b, c, d in struct.iter_unpack("<4I", take(f, paths * 16)):
        exports.append(f"{names[a]}.{names[b]}'{names[d]}.{names[c]}'")
    skip(strings * 4)
    skip(wide_strings * 4)
    align()
    strings_data = take(f, n_bytes).decode("utf8").split("\0")
    check(len(strings_data) == strings + 1, "Invalid registry string table")
    align()
    wide_data = take(f, n_wide * 2).decode("utf-16le").split("\0")
    check(len(wide_data) == wide_strings + 1, "Invalid registry wide string table")
    align()
    tags = []
    for key, value in struct.iter_unpack("<II", take(f, pairs * 8)):
        kind, index = value & 7, value >> 3
        if kind == 6:  # Preserve the table index, never the localized text.
            result = {"text_index": index}
        elif names[key] == "MovieSceneMetaData_Author":
            result = None
        else:
            result = {0: strings_data, 1: wide_data, 2: simple, 4: exports}[kind][index]
        tags.append((names[key], result))
    terminator, count = unpack(f, "8xII")
    check(terminator == 0x87654321, "Invalid registry terminator")

    def fname():
        index, = unpack(f, "I")
        if index & 0x80000000:
            return names[index & 0x7FFFFFFF] + "_" + str(unpack(f, "I")[0] - 1)
        return names[index]

    records = []
    for _ in range(count):
        folder, script, cls, package, obj = [fname() for _ in range(5)]
        first, length, extra, chunks, chunk, _ = unpack(f, "6I")
        length &= 0xFFFF
        check(package.startswith(folder + "/") and (extra, chunks, chunk) == (0, 1, 0)
              and first + length <= len(tags), "Unexpected registry record")
        selected = dict(tags[first:first + length])
        records.append(dict(package=package, object=obj, script=script, cls=cls, tags=selected))
    check(unpack(f, "4I") == (4, 0, 0, 0) and f.tell() == len(data), "Trailing registry data")
    return records


def registry_stats(records, rows):
    game = [r for r in records if r["package"].startswith("/Game/Bacchus/")]

    def category(name):
        return [r for r in game if r["cls"] == name]

    def packages(group):
        return len({r["package"] for r in group})

    media = {r["tags"]["FilePath"].removeprefix("./") for r in category("FileMediaSource")}
    actual = {r["path"].split("/Content/")[1] for r in rows if r["path"].endswith(".mp4")}
    check(media == actual, "MP4 to FileMediaSource mismatch")
    sounds = category("SoundWave")
    sound_groups = {}
    for key in sorted({r["package"].split("/")[4] for r in sounds}):
        subset = [r["tags"] for r in sounds if r["package"].split("/")[4] == key]
        sound_groups[key] = dict(count=len(subset), seconds=round(sum(float(t["Duration"])
                                 for t in subset), 3), looping=sum(t["bLooping"] == "True" for t in subset),
                                 channels=Counter(t["NumChannels"] for t in subset),
                                 hz=Counter(t["SampleRate"] for t in subset))
    triangles = [int(r["tags"]["Triangles"]) for r in category("StaticMesh")]
    enabled = Counter(r["cls"] for r in game if r["tags"].get("bIsEnabled") == "True")
    return dict(version=24, records=len(records), packages=packages(records),
                prefix="/Game/Bacchus/", game_records=len(game), game_packages=packages(game),
                game_classes=Counter(r["cls"] for r in game), enabled=enabled,
                scripts=Counter(r["package"].split("/")[4] for r in category("CBS_ScriptAsset")),
                dimensions=Counter(r["tags"]["Dimensions"] for r in category("Texture2D")),
                total_triangles=sum(triangles), largest_mesh_triangles=max(triangles),
                audio=sound_groups, matched_mp4_paths=len(media))


def probe(pak, row):
    check(row["method"] == "stored", "Expected uncompressed MP4")
    start = row["data_offset"]
    url = f"subfile,,start,{start},end,{start+row['packed']},,:{pak}"
    # FFmpeg's subfile protocol presents exactly this byte range as a seekable MP4.
    keys = ("stream=codec_name,codec_type,width,height,avg_frame_rate,nb_frames,"
            "duration,channels,sample_rate,pix_fmt,start_time")
    result = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                      keys, "-of", "json", "-i", url], timeout=30)
    streams = json.loads(result)["streams"]
    video, = [s for s in streams if s["codec_type"] == "video"]
    sound = [s for s in streams if s["codec_type"] == "audio"]
    check(len(sound) <= 1, "Unexpected audio streams")
    audio = sound[0] if sound else {}
    relative = row["path"].split("/Movie/", 1)[1]
    return dict(path=relative, group=relative.split("/")[0], bytes=row["packed"],
                video=video["codec_name"], pixels=video["pix_fmt"],
                resolution=f"{video['width']}x{video['height']}", fps=video["avg_frame_rate"],
                frames=int(video["nb_frames"]), video_s=float(video["duration"]),
                video_start=video.get("start_time"), audio=audio.get("codec_name", "none"),
                hz=audio.get("sample_rate"), channels=audio.get("channels"),
                audio_s=audio.get("duration"), audio_start=audio.get("start_time"))


def movie_stats(movies):
    return dict(count=len(movies), bytes=sum(m["bytes"] for m in movies),
                video_s=round(sum(m["video_s"] for m in movies), 3),
                frames=sum(m["frames"] for m in movies),
                **{k: Counter(str(m[k]) for m in movies) for k in
                   ("resolution", "fps", "video", "pixels", "audio", "hz", "channels")})


def table(filename, rows):
    with (OUT / filename).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Game root or .pak file")
    args = parser.parse_args()
    pak = args.path.resolve()
    if pak.is_dir():
        pak, = pak.glob("*/Content/Paks/*.pak")
    with pak.open("rb") as f:
        rows, summary = inventory(f)
        def get(suffix):
            row, = (r for r in rows if r["path"].endswith(suffix))
            return load_metadata(f, row)

        summary["config"] = configuration(get)
        records = registry(get("/AssetRegistry.bin"))
        summary["registry"] = registry_stats(records, rows)
    project = [r for r in rows if not r["path"].startswith("Engine/")]
    summary.update(file=pak.name, bytes=pak.stat().st_size,
                   methods=Counter(r["method"] for r in rows))
    for key, entries in (("all", rows), ("project", project)):
        summary[key] = Counter(PurePosixPath(r["path"]).suffix.lower() for r in entries)
    summary["project_plugins"] = [PurePosixPath(r["path"]).stem for r in project
                                  if r["path"].endswith(".uplugin")]
    with ThreadPoolExecutor(4) as pool:
        movies = list(pool.map(lambda r: probe(pak, r),
                               [r for r in project if r["path"].endswith(".mp4")]))
    summary["movies"] = movie_stats(movies)
    summary["groups"] = {g: movie_stats([m for m in movies if m["group"] == g])
                         for g in sorted({m["group"] for m in movies})}
    OUT.mkdir(parents=True, exist_ok=True)
    table("files.tsv", rows)
    table("movies.tsv", movies)
    table("registry.tsv", [dict(r, tags=json.dumps(r["tags"], ensure_ascii=False))
                           for r in records])
    report = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    (OUT / "summary.json").write_text(report, encoding="utf-8")
    print(f"{len(rows)} Pak entries verified, {len(movies)} MP4 files probed. Report: {OUT}")


if __name__ == "__main__":
    main()
