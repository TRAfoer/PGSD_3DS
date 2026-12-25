"""Package the dual-touch ELF, the exact matching RomFS and HOME assets."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
BUILD=ROOT/'build/full/checks/dual-touch'
ASSETS=ROOT/'.local/original-full'
OUT=BUILD/'cia'
SDK=Path(os.environ.get('CTR_SDK_ROOT','C:/devkitPro/3ds'))
TOOLS=SDK/'cia-tools'
APP='PGSD_3DS'
TITLE='酒鬼女神的酒诡'
PORT='PGSD_3DS（非官方移植）'
TITLE_ID=0x000400000D7A5100

def integer(b,off,size=4):
    return int.from_bytes(b[off:off+size],'little')

def romfs(work):
    # 3dsxtool stores the plain level-3 filesystem. makerom adds IVFC.
    app=(BUILD/(APP+'.3dsx')).read_bytes()
    assert app[:4]==b'3DSX' and integer(app,4,2)>=44
    fs=app[integer(app,40):]
    assert integer(fs,0)==40
    dirs,files,data=[integer(fs,i) for i in (12,28,36)]
    def component(pos):
        n=integer(fs,pos)
        name=fs[pos+4:pos+4+n].decode('utf-16le')
        assert name and not set('/\\:').intersection(name) and name not in ('.','..')
        return name
    def directory(entry,folder):
        folder.mkdir()
        child=integer(fs,entry+8)
        while child!=0xffffffff:
            node=dirs+child
            directory(node,folder/component(node+20))
            child=integer(fs,node+4)
        index=integer(fs,entry+12)
        while index!=0xffffffff:
            node=files+index
            pos=data+integer(fs,node+8,8)
            size=integer(fs,node+16,8)
            assert pos+size<=len(fs)
            (folder/component(node+28)).write_bytes(fs[pos:pos+size])
            index=integer(fs,node+4)
    directory(dirs,work/'romfs')
    assert (work/'romfs/runtime.id').read_bytes()==(ASSETS/'runtime/runtime.id').read_bytes()
    # Retain the project's SMDH icon, region mask and flags, replacing prototype labels.
    smdh=bytearray(app[integer(app,32):integer(app,32)+integer(app,36)])
    assert smdh[:4]==b'SMDH' and len(smdh)==0x36c0
    for slot in range(16):
        offset=8+slot*0x200
        for name,length in [(TITLE,128),(TITLE+'\n原作 Alliance Arts / WHO YOU\n'+PORT,256),(PORT,128)]:
            assert len(name.encode('utf-16le')) < length
            smdh[offset:offset+length]=name.encode('utf-16le').ljust(length,b'\0')
            offset+=length
    (work/'icon.smdh').write_bytes(smdh)

def model(work):
    # The HOME camera looks down -Z, at Y=1, with a 40x24 field at Z=0.
    src=ASSETS/'textures/eefbfab15312b3c7.png'
    shutil.copyfile(src,work/'logo.png')
    geo=bytearray()
    views=[]
    access=[]
    def add(values,fmt,typ,**ext):
        blob=struct.pack('<'+str(len(values))+fmt,*values)
        i=len(views)
        views.append(dict(buffer=0,byteOffset=len(geo),byteLength=len(blob)))
        access.append(dict(bufferView=i,componentType=5126 if fmt=='f' else 5123,
                           count=len(values)//dict(VEC3=3,VEC2=2,VEC4=4,SCALAR=1)[typ],type=typ,**ext))
        geo.extend(blob)
        return i
    x,y=15.5,15.5*9/16
    pos=add([-x,1-y,0,x,1-y,0,x,1+y,0,-x,1+y,0],'f','VEC3',
            min=[-x,1-y,0],max=[x,1+y,0])
    norm=add([0,0,1]*4,'f','VEC3')
    uv=add([0,1,1,1,1,0,0,0],'f','VEC2')
    indices=add([0,1,2,0,2,3],'H','SCALAR')
    # An explicit stationary track replaces the HOME default motion.
    times=add([0,1],'f','SCALAR',min=[0],max=[1])
    rotation=add([0,0,0,1]*2,'f','VEC4')
    (work/'mesh.bin').write_bytes(geo)
    doc=dict(asset=dict(version="2.0"),scene=0,scenes=[dict(nodes=[0])],nodes=[dict(name="PGSD",mesh=0)],
             animations=[dict(name="COMMON",samplers=[dict(input=times,output=rotation,interpolation="LINEAR")],
                              channels=[dict(sampler=0,target=dict(node=0,path="rotation"))])],
             accessors=access,bufferViews=views,buffers=[dict(uri='mesh.bin',byteLength=len(geo))],
             images=[dict(uri='logo.png',name="Logo")],textures=[dict(source=0,sampler=0)],
             samplers=[dict(wrapS=33071,wrapT=33071,magFilter=9729,minFilter=9729)],
             materials=[dict(name='Title',alphaMode='BLEND',doubleSided=True,
                        pbrMetallicRoughness=dict(baseColorTexture=dict(index=0),metallicFactor=0,roughnessFactor=1))],
             meshes=[dict(name="Logo",primitives=[dict(indices=indices,material=0,mode=4,
                        attributes=dict(POSITION=pos,NORMAL=norm,TEXCOORD_0=uv))])])
    (work/'banner.gltf').write_text(json.dumps(doc),encoding='utf8')
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('title_banner.py'))],cwd=work,
                   env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(TOOLS/'pycgfx-main'),str(TOOLS/'python')])),check=True)
    raw=(work/'banner.cgfx').read_bytes()
    assert raw[:4]==b'CGFX' and len(raw)<=0x80000
    return raw

def sound():
    # BCWAV with two planar PCM16 channels, no loop.
    catalog=json.loads((ASSETS/'audio/index.json').read_bytes())
    item=next(r for r in catalog['records'] if r['export']=='RoundStart')
    samples=(ASSETS/'audio'/item['file']).read_bytes()
    assert item['channels']==2 and len(samples)==item['frames']*4
    info=bytearray(0x60)
    struct.pack_into('<4sIBBHIIIII',info,0,b'INFO',len(info),1,0,0,item['rate'],0,item['frames'],0,2)
    data=bytearray(32)
    for ch in range(2):
        entry=0x30+ch*20
        struct.pack_into('<HHI',info,0x20+ch*8,0x7100,0,entry-0x1c)
        struct.pack_into('<5I',info,entry,0x1f00,len(data)-8,0,0xffffffff,0)
        data.extend(memoryview(samples).cast('h')[ch::2].tobytes())
        data.extend(bytes(-len(data)%32))
    struct.pack_into('<4sI',data,0,b'DATA',len(data))
    header=bytearray(64)
    struct.pack_into('<4sHHIIHH',header,0,b'CWAV',0xfeff,64,0x02010000,64+len(info)+len(data),2,0)
    struct.pack_into('<III',header,20,0x7000,64,len(info))
    struct.pack_into('<III',header,32,0x7001,64+len(info),len(data))
    return header+info+data

def banner(work):
    cgfx=model(work)
    # LZ11 literal blocks for the small static logo.
    data=bytearray(0x88)
    struct.pack_into('<4sII',data,0,b'CBMD',0,0x88)
    data.extend(struct.pack('<I',len(cgfx)<<8|0x11))
    for i in range(0,len(cgfx),8):
        data.append(0)
        data.extend(cgfx[i:i+8])
    data.extend(bytes(-len(data)%16))
    struct.pack_into('<I',data,0x84,len(data))
    data.extend(sound())
    (work/'banner.bnr').write_bytes(data)

def build():
    OUT.mkdir(exist_ok=True)
    w=Path(tempfile.mkdtemp(prefix='home-',dir=OUT))
    print('Staging',w,flush=True)
    romfs(w)
    banner(w)
    shutil.copyfile(Path(__file__).with_name('pgsd.rsf'),w/'pgsd.rsf')
    subprocess.run([str(TOOLS/'makerom.exe'),'-f','cia','-target','t','-rsf','pgsd.rsf',
                    '-elf','../../PGSD_3DS.elf','-icon','icon.smdh','-banner','banner.bnr',
                    '-exefslogo','-DAPP_ROMFS=romfs','-o','game.cia'],cwd=w,check=True)
    cia=(w/'game.cia').read_bytes()
    assert integer(cia,0)==0x2020
    offset=(integer(cia,0)+63)&~63
    for i in [8,12,16]:
        offset+=(integer(cia,i)+63)&~63
    cxi=cia[offset:offset+integer(cia,24,8)]
    assert cxi[256:260]==b'NCCH' and len(cxi)==integer(cxi,260)*512
    assert integer(cxi,0x118,8)==TITLE_ID
    (w/'game.cxi').write_bytes(cxi)
    (OUT/'stage.txt').write_text(w.name)
    print('Packaged',len(cia),'bytes',hashlib.sha256(cia).hexdigest())

if __name__=='__main__':
    build()
