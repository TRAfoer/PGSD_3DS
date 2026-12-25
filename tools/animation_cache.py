"""Embed lossless battle assets and preverify movie packets for full builds."""
import argparse
import json
from pathlib import Path
import re
import struct
import zlib


def write_header(path, index, payload):
    # String literals avoid millions of separate integer initializers in GCC.
    rows = ['static const unsigned char packed_pixels[] =']
    for start in range(0, len(payload), 64):
        rows.append('"' + ''.join(f'\\x{x:02x}' for x in payload[start:start+64]) + '"')
    path.write_text(index + '\n'.join(rows) + ';\n', encoding='ascii')


def cache_files(paths, output, header_size):
    payload = bytearray()
    entries = []
    for path in paths:
        if not re.fullmatch(r'[0-9a-f]{16}', path.stem):
            raise ValueError(path)
        raw = path.read_bytes()
        data = raw[:header_size] + zlib.compress(raw[header_size:], 9)
        entries.append(f'    {{"{path.stem}",{len(payload)},{len(data)}}},')
        payload.extend(data)
    write_header(output, 'static const CachedFile cached_files[] = {\n' +
                 '\n'.join(entries) + '\n};\n', payload)
    return len(payload)


def movie_checksums(folder, out):
    # Verify the existing per-frame CRC once here. At playback a CRC over
    # the same compressed packet is much cheaper on ARM11. zlib still
    # verifies the decompressed stream's Adler-32 on every decode.
    checks = set()
    portraits = []
    for path in sorted(folder.glob('*.m3d')):
        with path.open('rb') as stream:
            header = stream.read(40)
            magic, _, _, _, _, count, _, _, offset = struct.unpack('<8s8I', header)
            if magic not in (b'PGMOV001', b'PGMOV002') or not 0 < count <= 4096:
                raise ValueError(path)
            if magic == b'PGMOV002':
                if not re.fullmatch('[0-9a-f]{16}', path.stem):
                    raise ValueError(path)
                values = ','.join(map(str, header + stream.read(8)))
                portraits.append(f'    {{"{path.stem}",{{{values}}}}},')
            if stream.tell() != offset-count*16:
                raise ValueError(path)
            table = stream.read(count*16)
            if len(table) != count*16:
                raise ValueError(path)
            for pos, size, length, crc in struct.iter_unpack('<4I', table):
                stream.seek(pos)
                packet = stream.read(size)
                raw = zlib.decompress(packet)
                if len(packet) != size or len(raw) != length or zlib.crc32(raw) != crc:
                    raise ValueError(f'Bad movie frame {path} at {pos}')
                checks.add((crc, zlib.crc32(packet)))
    if not checks:
        raise ValueError('Missing movie frames')
    rows = ['static const struct { u32 raw,packed; } movie_checks[] = {']
    rows.extend(f'    {{0x{raw:08x},0x{packed:08x}}},' for raw, packed in sorted(checks))
    rows += ['};', 'static const struct { char id[17]; u8 header[48]; } portrait_headers[] = {']
    out.write_text('\n'.join(rows+portraits+['};', '']), encoding='ascii')
    print(f'Verified {len(checks):,} distinct movie frame checksums')


def build(root, out):
    sprites = bytearray()
    pages = []
    for path in sorted((root/'sprites/pages').glob('*.pgt')):
        page = int(path.stem)
        if not 0 <= page < 2048:
            raise ValueError(path)
        with path.open('rb') as f:
            if struct.unpack('<II', f.read(8)) != (128, 128):
                continue
            pixels = f.read()
        if len(pixels) != 128*128*2:
            raise ValueError(path)
        data = zlib.compress(pixels, 9)
        pages.append(f'    [{page}]={{{len(sprites)},{len(data)}}},')
        sprites.extend(data)

    hands = bytearray()
    slices = []
    for path in sorted((root/'player/frames').glob('*.pgp')):
        match = re.fullmatch(r'([0-9a-f]{16})_(\d{3})', path.stem)
        raw = path.read_bytes()
        if not match or raw[:28] != struct.pack('<8s5I', b'PGIMG001', 400, 225, 512, 256, 262144) or len(raw) != 262172:
            raise ValueError(path)
        # Skip empty 8x8 tiles. The remaining contiguous span keeps
        # exactly the same Morton order, padding and transparent RGB values.
        pixels = raw[28:]
        first = (len(pixels)-len(pixels.lstrip(b'\0'))) // 128 * 128
        end = (len(pixels.rstrip(b'\0'))+127) // 128 * 128
        if not end:
            first, end = 0, 128
        data = zlib.compress(pixels[first:end], 9)
        clip, frame = match.groups()
        slices.append(f'    {{"{clip}",{int(frame)},{len(hands)},{len(data)},{first},{end-first}}},')
        hands.extend(data)
    events = root/'events'
    index = (events/'index.bin').read_bytes()
    scripts = [events/'scripts'/(name[:16].decode('ascii')+'.evb')
               for _, name in struct.iter_unpack('<160s20s', index[16:])]
    images = root/'ui/images'
    entries = json.loads((images/'manifest.json').read_bytes())['entries']
    ribbons = [images/item['file'] for name, item in entries.items() if 'Hand_focus_obi_' in name]
    total = len(sprites) + len(hands)
    total += cache_files(scripts, out/'script_cache.h', 32)
    total += cache_files(ribbons, out/'ribbon_cache.h', 28)
    if not pages or not slices or total > 1536*1024:
        raise ValueError(f'Invalid animation cache size {total}')
    write_header(out/'sprite_cache.h', 'static const struct { unsigned offset,size; } small_pages[] = {\n'
                 + '\n'.join(pages) + '\n};\n', sprites)
    write_header(out/'hand_cache.h', 'static const struct { char id[24]; unsigned slice,offset,size,start,bytes; } hand_frames[] = {\n'
                 + '\n'.join(slices) + '\n};\n', hands)
    print(f'Animation cache: {len(pages)} sprite pages, {len(slices)} hands, '
          f'{len(scripts)} scripts and {len(ribbons)} ribbons, {total:,} bytes')
    movie_checksums(root/'media', out/'movie_checks.h')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.assets, args.output)
