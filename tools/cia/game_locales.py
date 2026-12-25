"""Pack original UI and subtitle tables for the dual-touch build. Only one is resident."""
from pathlib import Path
import json
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT/'.local/original-full'
LANGUAGES = 'zh-hans zh-hant ja en ko fr de pl ru pt-br es es-419 it tr th'.split()


def compile_locales(dest):
    sys.path.insert(0, str(ROOT/'tools/asset-converters'))
    import pixel_font as pf
    from ui_strings import extend
    dest.mkdir(exist_ok=True, parents=True)
    rows = {}
    for path in sorted((ASSETS/'texts').glob('*.json')):
        for key, values in json.loads(path.read_text('utf8')).items():
            assert key not in rows
            rows[key] = {k.lower():v for k,v in values.items()}
    assert rows
    points = set()
    for idx, lang in enumerate(LANGUAGES[1:], 1):
        mapping = {}
        for key, values in rows.items():
            text = values[lang]
            assert text and '\0' not in text
            points.update(map(ord, text))
            mapping[key] = text
            mapping.setdefault(values['zh-hans'], text)
        extend(mapping,rows,LANGUAGES,idx)
        entries, strings, offsets = {}, bytearray(), {}
        for key, text in mapping.items():
            points.update(map(ord,text))
            if text not in offsets:
                offsets[text] = len(strings)
                strings += text.encode('utf8') + b'\0'
            code = zlib.crc32(key.encode('utf8'))
            assert code not in entries
            entries[code] = offsets[text]
        data = b''.join(struct.pack('<II', *e) for e in sorted(entries.items())) + strings
        assert len(data) <= 256*1024
        (dest/f'{idx}.bin').write_bytes(struct.pack('<8sIII', b'PGLOC001', len(entries),
                                                   len(data), zlib.crc32(data)) + data)
    for path in (ROOT/'source').glob('settings*.inc'):
        points.update(map(ord,path.read_text('utf8')))
    points.update(map(ord,(ROOT/'source/story_visuals.inc').read_text('utf8')))
    base = (ASSETS/'runtime/original/ui/font.pgf').read_bytes()
    points.difference_update(g[0] for g in pf.GLYPH.iter_unpack(base[24:-524288]))
    need = {cp for cp in points if cp >= 32}
    paths = {}
    for name in ('MiSans-Demibold','1ba9c','76314','af9b8','72aef','a971f','d62de','8473f'):
        path = next((ASSETS/'fonts').glob(name+'*.ttf'))
        with pf.TTFont(path) as font:
            for cp in sorted(need.intersection(font.getBestCmap())):
                paths.setdefault(cp,path)
    if need - paths.keys():
        raise ValueError('Missing glyphs: '+repr(sorted(need-paths.keys())))
    pf.pack([(cp,13,*pf.raster(path,cp,13)) for cp,path in paths.items()],dest/'extra.pgf',256)
    print('UI and subtitles:',len(rows),'keys in',len(LANGUAGES),'languages')


if __name__ == '__main__':
    compile_locales(Path(sys.argv[1]))
