"""Read-only local metadata survey of the UE 5.8 Windows IoStore build.

Reads the directory tree, export types and package imports, not property values
or executable code. All payloads are discarded after in-memory inspection.
"""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '.local/py'))
from blake3 import blake3
from local_kraken import decompress


def require(test, info):
    if not test:
        raise ValueError(info)


def names(data, at):
    count, = struct.unpack_from('<I', data, at)
    if count == 0:
        return [], at + 4
    size, = struct.unpack_from('<I', data, at + 4)
    heads = at + 16 + 8 * count
    pos = heads + 2 * count
    end = pos + size
    require(end <= len(data), 'Name batch outside chunk')
    result = []
    for (descriptor,) in struct.iter_unpack('>H', data[heads:pos]):
        wide = descriptor >> 15
        length = (descriptor & 0x7fff) << wide
        result.append(data[pos:pos+length].decode('utf-16-le' if wide else 'utf8'))
        pos += length
    require(pos == end, 'Name size mismatch')
    return result, end


def indexed(pool, idx, number):
    return pool[idx & 0x3fffffff] + (f'_{number-1}' if number else '')


def script_map(data):
    pool, end = names(data, 0)
    count, = struct.unpack_from('<I', data, end)
    require(end+4+32*count == len(data), 'Script entry layout')
    entries = {}
    for idx, num, key, outer, _ in struct.iter_unpack('<IIQQQ', data[end+4:]):
        entries[key] = (indexed(pool, idx, num), outer)
    return entries


def directory(buf):
    pos = 0

    def u32():
        nonlocal pos
        value, = struct.unpack_from('<I', buf, pos)
        pos += 4
        return value

    def string():
        nonlocal pos
        length, = struct.unpack_from('<i', buf, pos)
        pos += 4
        size = length if length > 0 else -length*2
        result = buf[pos:pos+size].decode('utf8' if length > 0 else 'utf-16-le')
        pos += size
        return result.rstrip('\0')

    mount = string()
    require(mount == '../../../', 'Unexpected mount')
    dirs = [(u32(), u32(), u32(), u32()) for _ in range(u32())]
    files = [(u32(), u32(), u32()) for _ in range(u32())]
    strings = [string() for _ in range(u32())]
    require(pos == len(buf), 'Directory layout')
    queue, paths = [(0, '')], {}
    seen = set()
    while queue:
        i, prefix = queue.pop()
        require(i not in seen, 'Repeated directory')
        seen.add(i)
        label, child, sibling, file = dirs[i]
        if sibling != 0xffffffff:
            queue.append((sibling, prefix))
        if label != 0xffffffff:
            prefix += strings[label] + '/'
        if child != 0xffffffff:
            queue.append((child, prefix))
        while file != 0xffffffff:
            name, file, ix = files[file]
            require(ix not in paths, 'Repeated file')
            paths[ix] = prefix + strings[name]
    require(len(paths) == len(files) and len(seen) == len(dirs), 'Incomplete tree')
    return paths


class IoStore:
    def __init__(self, toc):
        data = toc.read_bytes()
        require(data[:17] == b'-==--==--==--==-\x08', 'Need UTOC v8')
        h, n, c, stride, nm, width, self.block_size, idx, parts = struct.unpack_from('<9I', data, 20)
        flags, seeds = struct.unpack_from('<II', data, 80)
        overflow, = struct.unpack_from('<I', data, 96)
        require(h == 144 and parts == 1 and stride == 12 and not flags & ~9,
                'Unsupported container flags or layout')
        begin = h + n*22 + 4*(seeds+overflow)
        end = begin + stride*c
        require(data[end:end+width*nm].rstrip(b'\0') in (b'', b'Oodle'), 'Codec')
        start = end + width*nm
        meta = start + idx
        require(meta + 24*n == len(data), 'TOC length')
        self.paths = directory(data[start:meta]) if idx else {}
        self.blocks = []
        for at in range(begin, end, stride):
            row = data[at:at+stride]
            self.blocks.append((int.from_bytes(row[:5], 'little'), int.from_bytes(row[5:8], 'little'),
                                int.from_bytes(row[8:11], 'little'), row[11]))
        self.chunks = []
        for i in range(n):
            key = data[h+i*12:h+i*12+12]
            at = h + 12*n + 10*i
            offset = int.from_bytes(data[at:at+5], 'big')
            size = int.from_bytes(data[at+5:at+10], 'big')
            checksum = data[meta+24*i:meta+24*i+20]
            self.chunks.append((offset, size, key, checksum))
        self.ucas = toc.with_suffix('.ucas')

    def read(self, f, index):
        offset, size, _, checksum = self.chunks[index]
        step = self.block_size
        out = bytearray()
        for i in range(offset//step, (offset+size+step-1)//step):
            at, packed, unpacked, codec = self.blocks[i]
            require(codec in (0, 1) and 0 < packed <= step and 0 < unpacked <= step, 'Block layout')
            f.seek(at)
            piece = f.read(packed)
            require(len(piece) == packed, 'Short read')
            decoded = decompress(piece, unpacked) if codec else piece
            require(len(decoded) == unpacked, 'Bad decoded size')
            out.extend(decoded)
        content = bytes(out[offset%step:offset%step+size])
        require(len(content) == size and blake3(content).digest(20) == checksum, f'Chunk {index} mismatch')
        return content


def package(raw, scripts):
    header = struct.unpack_from('<15I', raw)
    versioned, size, name, num = header[:4]
    require(not versioned and 60 <= header[8] <= header[9] <= header[12] <= size <= len(raw), 'Zen header')
    pool, _ = names(raw, 60)
    imports, end = names(raw, header[12])
    require(end + 4*len(imports) == size, 'Import names')
    numbers = struct.unpack_from(f'<{len(imports)}I', raw, end)
    imports = [indexed(imports, i, value) for i, value in enumerate(numbers)]
    path = indexed(pool, name, num)
    exports = []
    for offset, nbytes, idx, number, outer, cls in struct.iter_unpack('<QQIIQQ32x', raw[header[8]:header[9]]):
        require(size+offset+nbytes <= len(raw), 'Export crosses chunk')
        if cls in scripts:
            label = scripts[cls][0]
        elif cls >> 62 == 2:
            label = imports[(cls >> 32) & 0x3fffffff].rsplit('/', 1)[-1] + '_C'
        elif cls >> 62 == 0:
            cid, cn = struct.unpack_from('<II', raw, header[8]+72*cls+16)
            label = indexed(pool, cid, cn)
        else:
            label = 'unresolved'
        exports.append((indexed(pool, idx, number), label, nbytes))
    stem = path.rsplit('/', 1)[-1]
    main = next((c for obj, c, _ in exports if obj == stem), None)
    if main is None:
        main = next((c for obj, c, _ in exports if obj == stem+'_C'), None)
    return {'name': path, 'class': main or 'unmatched', 'imports': imports, 'exports': exports,
            'names': pool, 'header': size}


def inspect(game, out):
    base = game/game.name/'Content/Paks'
    main = IoStore(base/(game.name+'-Windows.utoc'))
    shared = IoStore(base/'global.utoc')
    with shared.ucas.open('rb') as f:
        scripts = script_map(shared.read(f, 0))
    out.mkdir(parents=True, exist_ok=True)
    items, counts, totals = {}, collections.Counter(), collections.Counter()
    with main.ucas.open('rb') as f:
        for i in sorted(range(len(main.chunks)), key=lambda x: main.chunks[x][0]):
            _, length, key, checksum = main.chunks[i]
            kind = key[11]
            buf = main.read(f, i)
            totals[kind] += length
            counts[kind] += 1
            if kind == 1:
                entry = package(buf, scripts)
                path = main.paths[i]
                stem = path.rsplit('/', 1)[-1].rsplit('.', 1)[0]
                require(stem == entry['name'].rsplit('/', 1)[-1], path)
                entry.update(index=i, file=path, size=length, bulk=0, hash=checksum.hex())
                require(entry['name'] not in items, 'Duplicate package')
                items[entry['name']] = entry
    by_file = {v['file'].rsplit('.', 1)[0]: v for v in items.values()}
    for i, (_, length, key, _) in enumerate(main.chunks):
        if key[11] == 2:
            by_file[main.paths[i].rsplit('.', 1)[0]]['bulk'] += length

    def save(name, obj):
        (out/name).write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)+'\n', encoding='utf8')

    save('packages.json', items)
    with (out/'inventory.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('package', 'class', 'package_bytes', 'bulk_bytes', 'exports', 'imports', 'toc_index'))
        for name, v in sorted(items.items()):
            writer.writerow((name, v['class'], v['size'], v['bulk'], len(v['exports']), len(v['imports']), v['index']))
    summary = {'main_chunks_verified': len(main.chunks), 'script_objects': len(scripts),
               'files': len(main.paths), 'block_count': len(main.blocks), 'counts_by_type': counts,
               'bytes_by_type': totals, 'blocks_by_codec': collections.Counter(b[3] for b in main.blocks)}
    for prefix in ('/', '/Game/', '/Game/Bacchus/'):
        values = [v for k, v in items.items() if k.startswith(prefix)]
        sizes = collections.Counter()
        for v in values:
            sizes[v['class']] += v['size'] + v['bulk']
        summary[prefix] = {'count': len(values), 'types': collections.Counter(v['class'] for v in values),
                           'logical_bytes': sizes}
    summary['files_sha256'] = {}
    for path in sorted(base.iterdir()):
        if path.is_file():
            with path.open('rb') as stream:
                summary['files_sha256'][path.name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    save('summary.json', summary)
    print('Verified chunks', counts, 'global scripts', len(scripts))
    print('Main project classes', summary['/Game/']['types'].most_common(45))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('game', type=Path, help='Steam installation directory')
    inspect(cli.parse_args().game, ROOT/'.local/zen')
