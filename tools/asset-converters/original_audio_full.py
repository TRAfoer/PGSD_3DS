"""Convert every original SoundWave to full-length, indexed PCM16 streams."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/inspection"))
from zen_inventory import IoStore, package as parse_package, require, script_map
from pak_inventory import inventory, load_metadata, registry
from audio_probe import streams

STREAM_RATE = 24000
SIGNATURE = b"PGSDAUD2"
ENTRY = struct.Struct("<8I160s")
HEADER = struct.Struct("<8s4I")
CATEGORIES = {"BGM": 0, "Voice": 1, "SE": 2, "ME": 3, "Movie": 4}
DEFAULT_MUSIC = "/Game/Bacchus/Audio/BGM/bgm020-1"


def catalog_bytes(records):
    require(records and len(records) <= 4096, "Invalid audio catalog count")
    default = next((r["id"] for r in records if r["package"] == DEFAULT_MUSIC), 0)
    result = bytearray(HEADER.pack(SIGNATURE, 2, len(records), default, ENTRY.size))
    for index, record in enumerate(records):
        name = record["resource"].encode("utf8")
        require(record["id"] == index and len(name) < 160, "Audio catalog identity")
        require(record["rate"] == STREAM_RATE and record["channels"] in (1, 2)
                and record["frames"] > 0, "Invalid catalog PCM format")
        result.extend(ENTRY.pack(index, record["rate"], record["channels"], record["frames"],
                                 0, record["frames"], int(record["loop"]),
                                 CATEGORIES[record["category"]], name))
    return bytes(result)


def decode_stream(exe, ffmpeg, source, target, channels, work):
    """Resample without trimming, normalizing, fading or folding stereo."""
    work.mkdir()
    encoded, decoded = work / "source.ueba", work / "decoded.wav"
    encoded.write_bytes(source)
    try:
        subprocess.run([str(exe), "-i", "-o", str(decoded), str(encoded)], cwd=work,
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=90)
        temporary = target.with_suffix(".tmp")
        subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(decoded), "-ar", str(STREAM_RATE),
                        "-ac", str(channels), "-f", "s16le", str(temporary)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=90)
        size = temporary.stat().st_size
        require(size > 0 and size % (channels * 2) == 0, "Decoded stream size mismatch")
        temporary.replace(target)
        frames = size // (channels * 2)
        digest = hashlib.sha256()
        with target.open("rb") as handle:
            for block in iter(lambda: handle.read(262144), b""):
                digest.update(block)
        return frames, digest.hexdigest()
    finally:
        encoded.unlink(missing_ok=True)
        decoded.unlink(missing_ok=True)
        work.rmdir()


def convert_all(game, out, archive, ffmpeg, workers=4):
    game, out = Path(game).resolve(), Path(out).resolve()
    audio = out / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    pak, = game.glob("*/Content/Paks/*.pak")
    with pak.open("rb") as handle:
        rows, pak_info = inventory(handle)
        reg, = (row for row in rows if row["path"].endswith("/AssetRegistry.bin"))
        sound_records = [r for r in registry(load_metadata(handle, reg))
                         if r["cls"] == "SoundWave" and r["package"].startswith("/Game/Bacchus/")]
    by_package = {}
    for record in sound_records:
        by_package.setdefault(record["package"], []).append(record)
    toc = game / game.name / "Content/Paks" / (game.name + "-Windows.utoc")
    store, global_store = IoStore(toc), IoStore(toc.with_name("global.utoc"))
    with global_store.ucas.open("rb") as handle:
        scripts = script_map(global_store.read(handle, 0))
    packages = {path.rsplit(".", 1)[0]: i for i, path in store.paths.items()
                if store.chunks[i][2][-1] == 1}
    bulk = {path.rsplit(".", 1)[0]: i for i, path in store.paths.items()
            if store.chunks[i][2][-1] == 2}
    records, jobs = [], []
    with TemporaryDirectory(prefix="audio-full-", dir=out) as temporary, store.ucas.open("rb") as source_file:
        scratch = Path(temporary)
        executable_folder = scratch / "decoder"
        executable_folder.mkdir()
        with ZipFile(archive) as packed:
            for name in packed.namelist():
                if Path(name).name == name and name.endswith((".exe", ".dll")):
                    packed.extract(name, executable_folder)
        exe = executable_folder / "vgmstream-cli.exe"
        require(exe.is_file(), "Missing vgmstream-cli.exe")
        for package in sorted(by_package):
            source_path = game.name + "/Content/" + package.removeprefix("/Game/")
            index = packages[source_path]
            chunk, payload = store.read(source_file, index), store.read(source_file, bulk[source_path])
            metadata = parse_package(chunk, scripts)
            require(metadata["name"] == package and metadata["class"] == "SoundWave", package)
            exports = [name for name, cls, _ in metadata["exports"] if cls == "SoundWave"]
            sources = list(streams(chunk, payload, metadata))
            require(len(exports) == len(sources) == len(by_package[package]), "Sound object count mismatch")
            tags_by_name = {record["object"]: record["tags"] for record in by_package[package]}
            for ordinal, (export, source) in enumerate(zip(exports, sources)):
                tags = tags_by_name[export]
                rate, frames = struct.unpack_from("<II", source, 8)
                channels, category = source[5], package.split("/")[4]
                require(category in CATEGORIES and channels in (1, 2), "Unknown audio category/format")
                require(int(tags["NumChannels"]) == channels, "Registry channel mismatch")
                resource = package if len(sources) == 1 else package + ":" + export
                record = dict(id=len(records), package=package, export=export, ordinal=ordinal,
                    source_type="SoundWave",
                    resource=resource, category=category, loop=tags["bLooping"] == "True",
                    source_rate=rate, source_frames=frames, source_channels=channels,
                    source_seconds=frames/rate, rate=STREAM_RATE, channels=channels,
                    package_blake3_160=store.chunks[index][3].hex(),
                    source_ueba_sha256=hashlib.sha256(source).hexdigest())
                record["file"] = f"{record['id']:04d}.pcm"
                records.append(record)
                jobs.append((record, bytes(source)))
        require(len(records) == len(sound_records), "Registry coverage mismatch")
        pending, completed = {}, 0
        with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
            for record, source in jobs:
                target = audio / record["file"]
                future = pool.submit(decode_stream, exe, ffmpeg, source, target,
                                     record["channels"], scratch / f"job-{record['id']:04d}")
                pending[future] = record
            for future in as_completed(pending):
                record = pending[future]
                frames, digest = future.result()
                # FFmpeg's rational resampler may round by one output sample.
                require(abs(frames/STREAM_RATE - record["source_seconds"]) <= 2/STREAM_RATE,
                        "Converted duration differs from source")
                record.update(frames=frames, seconds=frames/STREAM_RATE,
                              bytes=frames*record["channels"]*2, pcm_sha256=digest,
                              loop_start=0, loop_end=frames)
                completed += 1
                if completed % 25 == 0 or completed == len(records):
                    print(f"Original full audio: {completed}/{len(records)} objects", flush=True)
        records.extend(convert_movie_audio(game,out,ffmpeg,len(records),rows,pak))
        catalog = catalog_bytes(records)
        (audio / "catalog.bin").write_bytes(catalog)
        report = dict(format="PGSDAUD2", version=2, rate=STREAM_RATE, bits=16,
            total_objects=len(records), total_packages=len(by_package),
            total_soundwave_objects=len(sound_records), movie_audio_tracks=len(records)-len(sound_records),
            categories=dict(Counter(record["category"] for record in records)),
            looping=dict(Counter(record["category"] for record in records if record["loop"])),
            total_seconds=sum(record["seconds"] for record in records),
            pcm_bytes=sum(record["bytes"] for record in records),
            catalog_sha256=hashlib.sha256(catalog).hexdigest(),
            source_pak_index_sha1=pak_info["index_sha1"],
            source_utoc_sha256=hashlib.sha256(toc.read_bytes()).hexdigest(),
            default_music=DEFAULT_MUSIC, records=records,
            notes=["All SoundWave objects retain full duration and source channel count.",
                   "bLooping comes from the original asset registry; loops cover the full wave.",
                   "Only sample rate changes (24kHz); no normalization, trimming or excerpt crossfade."])
        (audio / "index.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(f"Full audio complete: {len(records)} objects, {report['total_seconds']:.3f}s, {report['pcm_bytes']:,} bytes", flush=True)
    return report


def convert_movie_audio(game,out,ffmpeg,first_id,rows=None,pak=None):
    """Keep the three audible logo AAC tracks separate from SoundWave coverage."""
    game,out=Path(game).resolve(),Path(out).resolve()
    if rows is None:
        pak,=game.glob("*/Content/Paks/*.pak")
        with pak.open("rb") as handle:rows,_=inventory(handle)
    media_path=out/'media/index.json'
    media=json.loads(media_path.read_bytes()) if media_path.is_file() else dict(clips=[
        dict(source=row['path'].split('/Movie/',1)[1],has_audible_movie_track=True)
        for row in rows if '/Movie/Logo/' in row['path'] and row['path'].endswith('.mp4')])
    result=[]
    for clip in media['clips']:
        if not clip.get('has_audible_movie_track'):continue
        row,=(row for row in rows if row['path'].endswith('/Movie/'+clip['source']))
        require(row['method']=='stored','Expected stored movie')
        url=f"subfile,,start,{row['data_offset']},end,{row['data_offset']+row['packed']},,:{pak}"
        probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
            'stream=codec_type,channels,sample_rate,duration','-of','json',url]))
        source,=(stream for stream in probe['streams'] if stream['codec_type']=='audio')
        channels=int(source['channels'])
        require(channels in (1,2),'Unsupported original movie channel count')
        target=out/'audio'/f'{first_id+len(result):04d}.pcm'
        subprocess.run([ffmpeg,'-v','error','-y','-i',url,'-map','0:a:0','-ar',str(STREAM_RATE),
                        '-ac',str(channels),'-f','s16le',str(target)],check=True,capture_output=True,timeout=90)
        size=target.stat().st_size
        require(size>0 and size%(channels*2)==0,'Movie PCM length')
        frames=size//(channels*2)
        result.append(dict(id=first_id+len(result),source_type='MovieAAC',package='/Movie/'+clip['source'],
            export=clip['source'],ordinal=0,resource='/Movie/'+clip['source'],category='Movie',loop=False,
            source_channels=channels,source_rate=int(source['sample_rate']),source_seconds=float(source['duration']),
            rate=STREAM_RATE,channels=channels,
            frames=frames,seconds=frames/STREAM_RATE,bytes=size,file=target.name,loop_start=0,loop_end=frames,
            source_movie_stored_sha1=row['packed_sha1'],pcm_sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
        print('Original movie audio:',clip['source'],f'{frames/STREAM_RATE:.3f}s',flush=True)
    require(len(result)==3,'Expected the three audible original logo tracks')
    return result


def append_movie_audio(game,out,ffmpeg):
    """Extend an already converted SoundWave set without re-decoding its 891 files."""
    out=Path(out).resolve()
    report=json.loads((out/'audio/index.json').read_bytes())
    records=[record for record in report['records'] if record.get('source_type','SoundWave')=='SoundWave']
    records.extend(convert_movie_audio(game,out,ffmpeg,len(records)))
    catalog=catalog_bytes(records)
    report.update(records=records,total_objects=len(records),total_soundwave_objects=891,movie_audio_tracks=3,
                  categories=dict(Counter(r['category'] for r in records)),
                  total_seconds=sum(r['seconds'] for r in records),pcm_bytes=sum(r['bytes'] for r in records),
                  catalog_sha256=hashlib.sha256(catalog).hexdigest())
    (out/'audio/catalog.bin').write_bytes(catalog)
    (out/'audio/index.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return report
