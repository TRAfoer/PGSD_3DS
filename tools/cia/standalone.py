"""Build one installable CIA. No ZIP, SD asset directory or 3DSX needed at runtime."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'asset-converters'))

from build import ASSETS, BUILD, OUT, TITLE_ID, TOOLS, banner, integer, romfs
from package import verify

DEST=OUT/'standalone'
PREFIX='3ds/PGSD_3DS/assets/'
FINAL=DEST/'PGSD_3DS_Standalone.cia'

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def location(key):
    folder,tail=key.split('/',1)
    if folder=='runtime':
        return tail
    if folder in ('environment','events','player','ui'):
        return 'original/'+key
    if folder not in ('audio','drinks','media','scene','sprites'):
        raise ValueError(key)
    return key

def pack_story_keys(folder):
    """Use the original alpha bounds for both the palm and the receipt."""
    import struct
    from original_ui import key_hash, prepare_image, tile_rgba4
    from PIL import Image
    manifest=json.loads((ASSETS/'ui/manifest.json').read_bytes())['entries']
    index=folder/'index.bin'
    data=index.read_bytes()
    magic,count=struct.unpack_from('<8sI',data)
    records=dict(struct.iter_unpack('<I24s',data[12:]))
    assert magic==b'PGSDIM01' and len(records)==count
    for name,art in manifest.items():
        if '/Art/Prop/Key/T_KEY_I_' not in name:
            continue
        # Draw at LCD resolution, not at the atlas thumbnail resolution.
        src=records[key_hash(name)].rstrip(b'\0').decode()
        with Image.open(ASSETS/'textures'/(src+'.png')) as image:
            for height in (204,100):
                label=f'{name}@{height}'
                code=key_hash(label)
                assert code not in records
                texture,_=prepare_image(image,(128,height))
                w,h=texture.size
                tw,th=(1<<(v-1).bit_length() for v in (w,h))
                pixels=tile_rgba4(texture,tw,th)
                filename=hashlib.sha256(label.encode()).hexdigest()[:16]
                records[code]=filename.encode()
                (folder/(filename+'.pgi')).write_bytes(
                    struct.pack('<8s5I',b'PGIMG001',w,h,tw,th,len(pixels))+pixels)
    assert len(records)==count+6
    index.write_bytes(struct.pack('<8sI',magic,len(records))+
                      b''.join(struct.pack('<I24s',k,v) for k,v in sorted(records.items())))


def pack_battle_sheet(folder,source):
    """Refresh one member of the UI01 archive made by split_runtime.pack_sheets."""
    import struct
    from original_ui import key_hash
    layers=json.loads((BUILD/'widgets/layouts.json').read_bytes())['layers']
    name=Path(layers['draw_sources']['file']).with_suffix('.t3x').name
    target=key_hash('widgets/'+name)
    archive=folder/'sheets.bin'
    old=archive.read_bytes()
    magic,count=struct.unpack_from('<4sI',old)
    assert magic==b'UI01' and 0<count<=256
    data=bytearray(old[:8+12*count])
    matches=0
    for i in range(count):
        pos=8+12*i
        key,offset,size=struct.unpack_from('<III',old,pos)
        assert offset+size<=len(old)
        if key==target:
            image=source.read_bytes()
            matches+=1
        else:
            image=old[offset:offset+size]
        assert 0<len(image)<=524288
        struct.pack_into('<III',data,pos,key,len(data),len(image))
        data.extend(image)
    assert matches==1
    archive.write_bytes(data)


def stage(work):
    manifest=json.loads((BUILD/'asset-manifest.json').read_bytes())
    assert digest(BUILD/'PGSD_3DS.3dsx')==manifest['3ds/PGSD_3DS/PGSD_3DS.3dsx']['sha256']
    romfs(work)
    root=work/'romfs'
    total=0
    for name,meta in manifest.items():
        if not name.startswith(PREFIX):
            continue
        key=name[len(PREFIX):]
        assert '..' not in Path(key).parts and not Path(key).is_absolute()
        dest=root/location(key)
        if not dest.exists():
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ASSETS/key,dest)
        # The base contains some of the same catalogs. Do not replace a
        # release index with an unrelated version or store it twice.
        if dest.stat().st_size!=meta['size'] or digest(dest)!=meta['sha256']:
            raise ValueError('Asset mismatch: '+key)
        total+=1
    assert total==json.loads((BUILD/'manifest.json').read_bytes())['runtime_assets']['files']
    print('Matched',total,'assets in RomFS',flush=True)
    banner(work)
    rsf=Path(__file__).with_name('pgsd.rsf').read_text()
    (work/'standalone.rsf').write_text(rsf.replace('RemasterVersion: 1','RemasterVersion: 2'))

def extract_content(work):
    # Keep the large content off the Python heap. The emulator accepts CXI.
    cia=work/'game.cia'
    with cia.open('rb') as src:
        hdr=src.read(32)
        assert integer(hdr,0)==0x2020
        offset=sum((integer(hdr,i)+63)&~63 for i in (0,8,12,16))
        size=integer(hdr,24,8)
        assert size>0 and offset+size+integer(hdr,20)<=cia.stat().st_size
        src.seek(offset)
        head=src.read(512)
        assert head[256:260]==b'NCCH' and integer(head,0x118,8)==TITLE_ID
        assert size==integer(head,260)*512
        src.seek(offset)
        with (work/'game.cxi').open('wb') as dst:
            while size:
                chunk=src.read(min(size,4*1024*1024))
                if not chunk:
                    raise EOFError('Truncated content')
                dst.write(chunk)
                size-=len(chunk)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    variant=parser.add_mutually_exclusive_group()
    variant.add_argument("--compact",action="store_true")
    variant.add_argument("--compact512",action="store_true")
    args=parser.parse_args()
    compact=args.compact or args.compact512
    version=1045 if args.compact512 else 1026 if compact else 1025
    dest=OUT/"compact512" if args.compact512 else OUT/"compact" if compact else DEST
    elf=dest/"arm/standalone.elf"
    final=dest/"PGSD_3DS_Compact.cia" if compact else FINAL
    if args.compact512:
        final=dest/"PGSD_3DS_Compact512.cia"
    dest.mkdir(exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='all-',dir=dest))
    print('Staging',work,flush=True)
    stage(work)
    pack_story_keys(work/'romfs/original/ui/images')
    pack_battle_sheet(work/'romfs/original/ui',elf.parent/'draw_sources.t3x')
    from game_locales import compile_locales
    compile_locales(work/'romfs/locale')
    neutral = sorted((BUILD/'neutral').glob('*.t3x'))
    assert len(neutral)==42, 'Rebuild the dual-touch target to generate the unlabelled menu layers'
    for layer in neutral:
        shutil.copyfile(layer,work/'romfs/locale'/layer.name)
    if compact:
        from compact_romfs import reduce_stage
        reduce_stage(work,args.compact512)
        rsf=work/'standalone.rsf'
        rsf.write_text(rsf.read_text().replace('RemasterVersion: 2',f'RemasterVersion: {version-1023}'))
    if b'sdmc:/3ds/PGSD_3DS/assets/' in elf.read_bytes():
        raise ValueError('Found external resource paths in standalone executable')
    subprocess.run([str(TOOLS/'makerom.exe'),'-f','cia','-target','t','-rsf','standalone.rsf',
                    '-elf','../arm/standalone.elf','-icon','icon.smdh','-banner','banner.bnr',
                    '-exefslogo','-DAPP_ROMFS=romfs','-ver',str(version),'-o','game.cia'],cwd=work,check=True)
    if args.compact512 and (work/'game.cia').stat().st_size>512_000_000:
        raise ValueError('CIA exceeds 512 MB')
    extract_content(work)
    print('Packed', (work/'game.cia').stat().st_size, 'bytes. Verifying...',flush=True)
    verify(work,elf)
    output=work/'game.cia'
    report=dict(title_id=f'{TITLE_ID:016X}',bytes=output.stat().st_size,
                sha256=digest(output),cxi=digest(work/'game.cxi'),stage=work.name)
    output.replace(final)
    (dest/'verified.json').write_text(json.dumps(report,indent=2))
    print(final,report,flush=True)

if __name__=='__main__':
    main()
