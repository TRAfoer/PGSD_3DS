"""Build seekable, lossless portrait packets from the exported GPU textures."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

import lz4.block
import numpy as np


def spans(src, previous):
    # Compare contiguous groups in GPU storage order, including the mip level.
    # Merge single unchanged groups to keep the copy loop short on ARM11.
    blocks = np.frombuffer(src, dtype='V16')
    dirty = blocks != np.frombuffer(previous, dtype='V16')
    dirty[1:-1] |= dirty[:-2] & dirty[2:]
    limits = np.flatnonzero(np.diff(dirty, prepend=False, append=False)) * 16
    out = bytearray()
    for start, end in limits.reshape(-1, 2).tolist():
        out.extend(struct.pack('<II', start, end-start))
        out.extend(src[start:end])
    return bytes(out)


def pack(data):
    return lz4.block.compress(data, mode='high_compression', compression=4, store_size=False)


def build(folder, binary, header):
    catalogue = json.loads((folder/'index.json').read_bytes())
    clips = [c for c in catalogue['clips'] if c['group'] == 'Fam']
    records, packets = [], []
    max_packet = max_work = keys = 0
    with binary.open('wb') as output:
        for clip in clips:
            data = (folder/clip['file']).read_bytes()
            magic, w, h, tw, th, count, step, flags, first = struct.unpack_from('<8s8I', data)
            if (magic != b'PGMOV002' or first != 48+16*count or count != clip['frames'] or
                    step != clip['step_120hz'] or [w, h] != clip['display_size']):
                raise ValueError(clip['file'])
            records.append(f'    {{"{clip["id"]}",{len(packets)},{count}}},')
            digest = hashlib.sha256()
            zero = bytes(tw*th*2 + (tw*th//2 if flags == 3 else 0))
            previous = zero
            for i, (pos, n, size, crc) in enumerate(struct.iter_unpack('<4I', data[48:first])):
                raw = zlib.decompress(data[pos:pos+n])
                if len(raw) != size or size != len(zero) or zlib.crc32(raw) != crc:
                    raise ValueError((clip['file'], i))
                digest.update(raw)
                key = i % 12 == 0
                changes = spans(raw, zero if key else previous)
                encoded = pack(changes)
                if not key and len(encoded) > 32768:
                    full = spans(raw, zero)
                    candidate = pack(full)
                    if len(candidate) <= len(encoded):
                        changes, encoded, key = full, candidate, True
                # Round-trip every packet, including repeated and blank frames.
                check = bytearray(zero if key else previous)
                decoded = lz4.block.decompress(encoded, uncompressed_size=len(changes))
                at = 0
                while at < len(decoded):
                    start, length = struct.unpack_from('<II', decoded, at)
                    at += 8
                    check[start:start+length] = decoded[at:at+length]
                    at += length
                if at != len(decoded) or check != raw:
                    raise ValueError(f'Packet mismatch {clip["file"]} frame {i}')
                packets.append(f'    {{{output.tell()},{len(encoded)},{len(changes)},0x{zlib.crc32(encoded):08x},{int(key)}}},')
                output.write(encoded)
                max_packet = max(max_packet, len(encoded))
                max_work = max(max_work, len(changes))
                keys += key
                previous = raw
            if digest.hexdigest() != clip['decoded_rgba4_sha256']:
                raise ValueError(f'Pixel mismatch {clip["file"]}')
    lines = [f'enum {{ MAX_PACKET={max_packet}, MAX_SPANS={max_work} }};',
             'static const PortraitClip portrait_clips[] = {', *records, '};',
             'static const PortraitPacket portrait_packets[] = {', *packets, '};']
    header.write_text('\n'.join(lines)+'\n', encoding='ascii')
    print(f'Portrait stream: {len(clips)} clips, {len(packets)} frames ({keys} keys), '
          f'{binary.stat().st_size:,} bytes, scratch {max_packet+max_work:,} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('binary', type=Path)
    parser.add_argument('header', type=Path)
    args = parser.parse_args()
    build(args.media, args.binary, args.header)
