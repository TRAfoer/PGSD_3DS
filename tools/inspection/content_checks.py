"""Cross-check local survey results without saving text, decoded pixels or media."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import struct

from zen_inventory import IoStore, ROOT, names, require
import texture2ddecoder as decoder

BASE = ROOT / '.local'
OUT = BASE / 'zen'


def table(data):
    """Read this build's LocalizeTextData structure. Never assume a fixed language index."""
    require(data.startswith(b'\x01\x05'), 'Unknown localization header')
    pos = 2

    def integer():
        nonlocal pos
        value, = struct.unpack_from('<i', data, pos)
        pos += 4
        return value

    def string():
        nonlocal pos
        count = integer()
        size = count if count >= 0 else -2 * count
        raw = data[pos:pos+size]
        pos += size
        text = raw.decode('utf-8' if count >= 0 else 'utf-16-le')
        require(not size or text.endswith('\0'), 'Unterminated FString')
        return text.rstrip('\0')

    languages = [string() for _ in range(integer())]
    result = []
    for _ in range(integer()):
        require(data[pos:pos+2] == b'\x00\x05', 'Unknown row header')
        pos += 2
        key = string()
        cells = [string() for _ in range(integer())]
        require(len(cells) == len(languages), 'Column count mismatch')
        result.append((key, cells))
    require(data[pos:] == b'\x00\x00\x00\x00\xc1\x83\x2a\x9e', 'Table trailer mismatch')
    return languages, result


def bulk_table(chunk):
    _, pos = names(chunk, 60)
    skip, = struct.unpack_from('<Q', chunk, pos)
    pos += 8 + skip
    count_bytes, = struct.unpack_from('<Q', chunk, pos)
    pos += 8
    require(pos + count_bytes == struct.unpack_from('<I', chunk, 24)[0], 'Bulk map length')
    return list(struct.iter_unpack('<Q8xQI4x', chunk[pos:pos+count_bytes]))


def check_audio(chunk, payload, info, sound):
    """Count samples from UEBA packet headers without decoding or writing any audio."""
    body = chunk[info['header']:]
    heads = [m.start() for m in re.finditer(b'ABEU', body)]
    count = sum(cls == 'SoundWave' for _, cls, _ in info['exports'])
    require(len(heads) == count and 'BINKA' in info['names'], info['name'])
    index, total, target = 0, 0, 0
    for at, size, flags in bulk_table(chunk):
        if flags & 0x40:
            # A package may contain two exports. Locate each header in serialized order.
            require(total == target and size == 28, 'UEBA header layout')
            start = heads[index]
            index += 1
            rate, target = struct.unpack_from('<II', body, start+8)
            require(rate in (44100, 48000) and body[start+5] in (1, 2), 'UEBA format')
            total = 0
            continue
        data = payload[at:at+size]
        require(data[:4] == b'SEEK' and len(data) == size, 'Missing seek data')
        packets, = struct.unpack_from('<I', data, 11)
        offset = 15 + 2*packets
        for _ in range(packets):
            marker, length = struct.unpack_from('<HH', data, offset)
            require(marker == 0x9999, 'UEBA packet marker')
            offset += 4
            duration = 1920
            if length == 0xffff:
                length, duration = struct.unpack_from('<HH', data, offset)
                offset += 4
            require(0 < duration <= 1920, 'UEBA packet samples')
            total += duration
            offset += length
        require(offset == len(data), 'UEBA packet alignment')
        sound['seek_chunks'] += 1
        sound['packets'] += packets
    require(index == count and total == target, info['name'])
    sound['packages'] += 1
    sound['sample_count_matches'] += count
    sound['objects'] += count


def texture(chunk, payload, info):
    """Match top mip dimensions to cooked byte counts and the matching bulk record."""
    fmt, = [s for s in info['names'] if s.startswith('PF_')]
    body = chunk[info['header']:]
    target = fmt.encode()+b'\0'
    pos = body.index(target)
    w, h, depth, length = struct.unpack_from('<IIII', body, pos-16)
    require(length == len(target) and depth == 1 and 0 < w <= 8192 and 0 < h <= 8192, info['name'])
    first, levels, index = struct.unpack_from('<III', body, pos+length)
    require(first == 0 and levels > 0 and index == 0, 'Unexpected mip index')
    at, size, flags = bulk_table(chunk)[index]
    inline = flags & 0x40
    top = (body if inline else payload)[at:at+size]
    tail = at+size if inline else pos+length+12
    require(struct.unpack_from('<III', body, tail) == (w, h, 1), 'Mismatched dimensions')
    decoders = {'PF_BC7': decoder.decode_bc7, 'PF_DXT5': decoder.decode_bc3,
                'PF_DXT1': decoder.decode_bc1, 'PF_BC5': decoder.decode_bc5}
    if fmt in decoders:
        expected = ((w+3)//4)*((h+3)//4)*(8 if fmt == 'PF_DXT1' else 16)
        require(len(top) == size == expected, 'BC length mismatch')
        pixels = decoders[fmt](top, w, h)
        require(len(pixels) == w*h*4, 'Texture decode mismatch')
    else:
        require(len(top) == size == w*h*{'PF_B8G8R8A8': 4, 'PF_G8': 1}[fmt], 'Raw length mismatch')
    return fmt, w, h, levels, 'inline' if inline else 'bulk'


def main(game):
    items = json.loads((OUT/'packages.json').read_bytes())
    with (BASE/'pak/registry.tsv').open(encoding='utf8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    require({r['package'] for r in rows} == set(items), 'Registry and Zen package sets differ')
    project = {k: v for k, v in items.items() if k.startswith('/Game/Bacchus/')}
    tags = {r['package']: json.loads(r['tags']) for r in rows if r['cls'] == 'Texture2D'}
    store = IoStore(game/game.name/'Content/Paks'/(game.name+'-Windows.utoc'))
    bulk = {p.rsplit('.', 1)[0]: i for i, p in store.paths.items() if store.chunks[i][2][-1] == 2}
    texture_rows, locales, script_types, states = [], {}, Counter(), {}
    chars = defaultdict(set)
    missing, non_ascii = Counter(), Counter()
    text_keys = set()
    voice_names = {k.rsplit('/', 1)[-1].casefold() for k, v in project.items()
                   if '/Audio/Voice/' in k and v['class'] == 'SoundWave'}
    anim_sources = []
    sound = Counter()
    with store.ucas.open('rb') as f:
        for name, v in sorted(project.items()):
            cls = v['class']
            stem = name.rsplit('/', 1)[-1]
            if stem.startswith('GA_MainGameState_'):
                states[stem] = [p.rsplit('/', 1)[-1] for p in v['imports'] if '/GA_MainGameState_' in p]
            if cls == 'CBS_ScriptAsset':
                script_types.update(e[1] for e in v['exports'])
            if cls == 'BCS_FamAnimationDataAsset':
                anim_sources.extend(x for x in v['imports'] if items[x]['class'] == 'FileMediaSource')
            if cls not in ('LocalizeTextData', 'Texture2D', 'SoundWave'):
                continue
            chunk = store.read(f, v['index'])
            require(store.chunks[v['index']][3].hex() == v['hash'], 'Stale survey')
            body = chunk[v['header']:]
            if cls == 'Texture2D':
                external = store.read(f, bulk[v['file'].rsplit('.', 1)[0]]) if v['bulk'] else b''
                fmt, w, h, mips, source = texture(chunk, external, v)
                texture_rows.append((name, tags[name]['Dimensions'], fmt, w, h, mips, source))
            elif cls == 'LocalizeTextData':
                languages, data = table(body)
                require(len(set(key for key, _ in data)) == len(data), 'Duplicate table key')
                keys = {k.casefold() for k, _ in data}
                text_keys.update(keys)
                locales[stem] = {'languages': languages, 'rows': len(data),
                                 'voice_candidates': len(keys & voice_names)}
                normalized = [s.casefold() if s.casefold() != 'es' else 'es-es' for s in languages]
                require(len(set(normalized)) == len(languages), 'Duplicate language')
                for _, values in data:
                    for lang, value in zip(normalized, values):
                        chars[lang].update(value)
                        if not value.strip():
                            missing[lang] += 1
                        if not value.isascii():
                            non_ascii[lang] += 1
            else:
                payload = store.read(f, bulk[v['file'].rsplit('.', 1)[0]])
                check_audio(chunk, payload, v, sound)
    with (OUT/'textures.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('package', 'registry_dimensions', 'format', 'cooked_w', 'cooked_h', 'mips', 'top_mip'))
        writer.writerows(texture_rows)
    textures = {
        'checked': len(texture_rows), 'formats': Counter(r[2] for r in texture_rows),
        'location': Counter(r[6] for r in texture_rows),
        'different_dimensions': sum(wh != f'{w}x{h}' for _, wh, _, w, h, _, _ in texture_rows),
        'above_1024': sum(max(r[3:5]) > 1024 for r in texture_rows),
        'base_pixels': sum(r[3]*r[4] for r in texture_rows),
    }
    with (OUT/'dependencies.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(('source', 'reference', 'target', 'class'))
        for name, v in sorted(project.items()):
            hard = set(v['imports'])
            possible = {k for k in v['names'] if k in items and k != name} - hard
            for kind, targets in (('import', hard), ('name_only', possible)):
                for target in sorted(targets):
                    writer.writerow((name, kind, target, items.get(target, {}).get('class', '')))
    report = {'matched_packages': len(items), 'project_packages': len(project), 'textures': textures,
              'text_keys': len(text_keys), 'voice_candidates': len(voice_names & text_keys),
              'unmatched_voice_names': sorted(voice_names-text_keys),
              'text_tables': locales, 'text_rows': sum(d['rows'] for d in locales.values()),
              'blank_cells': missing, 'non_ascii_cells': non_ascii,
              'unique_codepoints': {lang: len(values) for lang, values in chars.items()},
              'script_exports': script_types, 'state_imports': states, 'sound': sound,
              'animation_media_imports': len(anim_sources), 'unique_animation_media': len(set(anim_sources))}
    (OUT/'checks.json').write_text(json.dumps(report, sort_keys=True, indent=2)+'\n', encoding='utf8')
    print(textures, sound, 'text rows', report['text_rows'], 'characters', report['unique_codepoints'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    main(parser.parse_args().game)
