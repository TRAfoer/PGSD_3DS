"""Reduce a new, private RomFS staging directory after verification."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import struct
import zlib
import lz4.block
from build import BUILD, OUT, ASSETS
from compact_audio import CACHE, records

OMIT={'Logo/T_PRERENDER_OP_EN.mp4','Logo/T_PRERENDER_OP_JP.mp4'}

def audio(folder):
    catalog=folder/'catalog.bin'
    raw=catalog.read_bytes()
    magic,version,num,default,stride=struct.unpack_from('<8s4I',raw)
    assert (magic,version,num,stride)==(b'PGSDAUD2',2,len(records),192)
    entries=[]
    files={}
    for r in records:
        i=r['id']
        clip=bytearray(raw[24+i*stride:24+(i+1)*stride])
        assert clip[32:].split(b'\0')[0].decode()==r['resource']
        pcm=folder/f'{i:04d}.pcm'
        if r['category']=='Movie' and r['export'] in OMIT:
            pcm.unlink()
            continue
        # Script sound IDs precede the movie-only tail. Movies are found by path.
        assert i==len(entries) or r['category']=='Movie'
        struct.pack_into('<I',clip,0,len(entries))
        packed=r['category'] in ('BGM','Voice')
        key=(packed,r['pcm_sha256'],r['channels'])
        slot=len(entries)
        storage=files.setdefault(key,slot)
        if packed:
            assert r['loop_start']==0
            clip[24]|=2
            if storage==slot:
                src=CACHE/f'{i:04d}.adp'
                stamp=json.loads(src.with_suffix('.json').read_bytes())
                assert stamp['pcm']==r['pcm_sha256'] and stamp['sha']==hashlib.sha256(src.read_bytes()).hexdigest()
                shutil.copyfile(src,folder/f'{storage:04d}.adp')
        if packed or storage!=slot:
            pcm.unlink()
        elif storage!=i:
            pcm.rename(folder/f'{storage:04d}.pcm')
        asset=folder/(f'{storage:04d}.adp' if packed else f'{storage:04d}.pcm')
        assert storage<=slot and asset.is_file()
        entries.append(clip+struct.pack('<I',storage))
    assert len(entries)==len(records)-2
    catalog.write_bytes(struct.pack('<8s4I',b'PGSDAUD3',3,len(entries),default,196)+b''.join(entries))
    print('Audio',len(entries),'entries,',len(files),'unique files',flush=True)

def portraits(folder):
    # Compare the exact packet table compiled into the ARM binary against
    # each source texture, including the mip chain, before dropping its .m3d.
    arm=BUILD/'arm'
    header=(arm/'portrait_packets.h').read_text()
    clips={k:(int(n),int(m)) for k,n,m in re.findall(r'\{"(\w+)",(\d+),(\d+)\}',header)}
    packets=[tuple(int(v,0) for v in row.split(',')) for row in
             re.findall(r'\{(\d+,\d+,\d+,0x[0-9a-f]+,[01])\}',header)]
    layouts={k:bytes(map(int,row.split(','))) for k,row in
             re.findall(r'\{"(\w+)",\{([\d,]+)\}\}',(arm/'movie_checks.h').read_text())}
    stream=(folder/'portrait.bin').read_bytes()
    movies=json.loads((ASSETS/'media/index.json').read_bytes())['clips']
    assert set(layouts)==set(clips)=={c['id'] for c in movies if c['group']=='Fam'}
    for item in movies:
        if item['group']!='Fam':
            continue
        path=folder/(item['id']+'.m3d')
        with path.open('rb') as f:
            assert f.read(48)==layouts[item['id']]
        first,count=clips[item['id']]
        assert count==item['frames']
        digest=hashlib.sha256()
        width,height=item['texture_size']
        size=2*width*height
        if struct.unpack_from('<I',layouts[item['id']],32)[0]==3:
            size+=size//4
        assert packets[first][4]
        for offset,n,work,crc,key in packets[first:first+count]:
            body=stream[offset:offset+n]
            assert zlib.crc32(body)==crc
            spans=lz4.block.decompress(body,uncompressed_size=work)
            if key:
                frame=bytearray(size)
            k=0
            while k<work:
                pos,length=struct.unpack_from('<II',spans,k)
                k+=8
                assert k+length<=work and pos+length<=size
                frame[pos:pos+length]=spans[k:k+length]
                k+=length
            digest.update(frame)
        assert digest.hexdigest()==item['decoded_rgba4_sha256'],item['source']
        path.unlink()
    print('Verified all',len(packets),'portrait frames from',len(clips),'clips',flush=True)
    catalog=folder/'catalog.bin'
    raw=catalog.read_bytes()
    assert raw[:8]==b'PGMED001' and len(raw)==12+248*len(movies)
    kept=[]
    for row in range(12,len(raw),248):
        entry=raw[row:row+248]
        name=entry[24:].split(b'\0')[0].decode()
        if name in OMIT:
            (folder/(entry[:24].split(b'\0')[0].decode()+'.m3d')).unlink()
        else:
            kept.append(entry)
    assert len(kept)==len(movies)-2
    catalog.write_bytes(struct.pack('<8sI',b'PGMED001',len(kept))+b''.join(kept))

def shared(root):
    # Keep loose scene resources only where the optimized copy differs.
    stream=(root/'scene-stream.bin').read_bytes()
    magic,count=struct.unpack_from('<8sI',stream)
    assert magic==b'PGSTR001'
    for i in range(count):
        key,pos,n=struct.unpack_from('<32sII',stream,12+40*i)
        key=key.rstrip(b'\0').decode()
        assert re.fullmatch(r'(mesh|texture)/[0-9a-f]{16}\.(p3m|pgt)',key)
        asset=root/'scene'/key
        if asset.exists() and asset.read_bytes()==stream[pos:pos+n]:
            asset.unlink()
    images=root/'original/ui/images'
    idx=images/'index.bin'
    raw=idx.read_bytes()
    mapping={}
    blobs={}
    for p in sorted(images.glob('*.pgi')):
        digest=hashlib.sha256(p.read_bytes()).digest()
        mapping[p.stem]=blobs.setdefault(digest,p.stem)
    entries=[]
    for code,name in struct.iter_unpack('<I24s',raw[12:]):
        key=name.rstrip(b'\0').decode()
        entries.append(struct.pack('<I24s',code,mapping[key].encode()))
    idx.write_bytes(raw[:12]+b''.join(entries))
    for key,target in mapping.items():
        if key!=target:
            (images/(key+'.pgi')).unlink()

BLOCK=32768

def texture_blocks(raw):
    if not 0<len(raw)<=16*BLOCK:
        raise ValueError("Invalid texture size")
    chunks=[]
    for start in range(0,len(raw),BLOCK):
        block=raw[start:start+BLOCK]
        if not block.strip(b'\0'):
            chunks.append(b'')
            continue
        data=lz4.block.compress(block,mode='high_compression',compression=4,store_size=False)
        chunks.append(data if len(data)<len(block) else block)
    return b'TXB1'+struct.pack(f'<{len(chunks)}H',*map(len,chunks))+b''.join(chunks)

def check_texture(data,raw):
    count=(len(raw)+BLOCK-1)//BLOCK
    lengths=struct.unpack_from(f'<{count}H',data,4)
    pos=4+2*count
    assert data[:4]==b'TXB1'
    for i,n in enumerate(lengths):
        src=data[pos:pos+n]
        pos+=n
        block=raw[i*BLOCK:(i+1)*BLOCK]
        if n==0:
            src=bytes(len(block))
        elif n<len(block):
            src=lz4.block.decompress(src,uncompressed_size=len(block))
        if src!=block:
            raise ValueError(f'Texture block {i} failed round-trip')
    assert pos==len(data)

def textures(root):
    for folder,suffix,offset in [('original/ui/images','pgi',28),('sprites/pages','pgt',8)]:
        files=list((root/folder).glob('*.'+suffix))
        assert files
        before=after=0
        for path in files:
            data=path.read_bytes()
            width,height=struct.unpack_from('<II',data,offset-12 if suffix=='pgi' else 0)
            raw=data[offset:]
            assert len(raw)==2*width*height
            if suffix=='pgi':
                assert data[:8]==b'PGIMG001' and struct.unpack_from('<I',data,24)[0]==len(raw)
            encoded=texture_blocks(raw)
            check_texture(encoded,raw)
            path.write_bytes(data[:offset]+encoded)
            before+=len(data)
            after+=offset+len(encoded)
        print('Verified',len(files),suffix,'textures,',before,'->',after,'bytes',flush=True)

def reduce_stage(work,compressed=False):
    target='compact512' if compressed else 'compact'
    assert work.resolve().parent==(OUT/target).resolve() and work.name.startswith('all-')
    root=work/'romfs'
    audio(root/'audio')
    portraits(root/'media')
    shared(root)
    if compressed:
        textures(root)
    print('Compact RomFS bytes',sum(p.stat().st_size for p in root.rglob('*') if p.is_file()),flush=True)
