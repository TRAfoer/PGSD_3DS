"""Separate large SD payloads from the touch build, retaining the small indexes."""
from pathlib import Path
import hashlib
import json
import struct
import sys


def pack_sheets(stage, root):
    ui = stage / 'original/ui'
    paths = sorted(f for f in ui.rglob('*.t3x') if f.name not in ('page_000.t3x','board.t3x'))
    assert 0 < len(paths) <= 256
    data = bytearray(struct.pack('<4sI', b'UI01', len(paths)) + bytes(12*len(paths)))
    seen = set()
    for i, f in enumerate(paths):
        key = 2166136261
        for b in f.relative_to(ui).as_posix().encode('ascii'):
            key = ((key ^ b) * 16777619) & 0xffffffff
        image = f.read_bytes()
        assert key not in seen and 0 < len(image) <= 524288
        seen.add(key)
        struct.pack_into('<III',data,8+12*i,key,len(data),len(image))
        data.extend(image)
    target = root / 'original/ui/sheets.bin'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(data)
    for f in paths:
        f.unlink()  # Staged copies only. The source atlases are retained.
    return hashlib.sha256(data).hexdigest()


def split(stage, root):
    files = {'original/ui/sheets.bin': pack_sheets(stage,root)}
    for item in sorted(stage.rglob('*')):
        name = item.relative_to(stage).as_posix()
        if name not in ('scene-stream.bin', 'media/portrait.bin') and not (
                name.startswith('original/ui/') and item.suffix in ('.t3x', '.bcfnt', '.pgf')):
            continue
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        files[name] = hashlib.sha256(item.read_bytes()).hexdigest()
        item.replace(dest)
    assert {'scene-stream.bin','media/portrait.bin','original/ui/font.pgf',
            'original/ui/page_000.t3x','original/ui/board.t3x'} <= files.keys()
    index = json.dumps(files, sort_keys=True, indent=2).encode()
    (root / 'files.json').write_bytes(index)
    stamp = 'PGSD-SD1-' + hashlib.sha256(index).hexdigest()
    (stage / 'runtime.id').write_text(stamp, encoding='ascii')
    (root / 'runtime.id').write_text(stamp, encoding='ascii')
    total = sum((root / name).stat().st_size for name in files)
    print(f'External runtime: {len(files)} payloads, {total:,} bytes')


if __name__ == '__main__':
    split(*map(Path, sys.argv[1:]))
