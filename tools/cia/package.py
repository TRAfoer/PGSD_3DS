"""Verify the CIA against its release build and assemble the matching SD bundle."""
import hashlib
from pathlib import Path
import json
import shutil
import subprocess
import zipfile
from build import APP, BUILD, OUT, TITLE_ID, TOOLS, integer

def sha(data):
    return hashlib.sha256(data).hexdigest()

def verify(w,executable=None):
    log=w/'verify.log'
    tool=TOOLS/'ctrtool'
    linux='/mnt/'+tool.drive[0].lower()+tool.as_posix()[2:]
    with log.open('wb') as stream:
        result=subprocess.run(['wsl.exe','-d','Ubuntu','-e',linux,'-y','--exefsdir=verify-exefs',
                        '--romfsdir=verify-romfs','game.cia'],cwd=w,stdout=stream,
                       stderr=subprocess.PIPE,check=True)
        stream.write(b'\n'+result.stderr)
    text=log.read_text(errors='replace')
    # The homebrew test target does not carry Nintendo production signatures.
    for line in text.splitlines():
        if '(FAIL)' in line or ' ERROR]' in line:
            assert 'Signature' in line,line
    for key in ('RomFS hash: (GOOD)','ExeFS hash: (GOOD)','Exheader hash: (GOOD)'):
        assert key in text
    assert text.count('Section hash: (GOOD)')==4
    def tree(name):
        base=w/name
        return {path.relative_to(base):sha(path.read_bytes()) for path in base.rglob('*') if path.is_file()}
    assert tree('romfs')==tree('verify-romfs')
    for target,source in [('banner.bin','banner.bnr'),('icon.bin','icon.smdh')]:
        assert (w/'verify-exefs'/target).read_bytes()==(w/source).read_bytes()
    code=(w/'verify-exefs/code.bin').read_bytes()
    elf=(executable or BUILD/(APP+'.elf')).read_bytes()
    assert elf[:5]==b'\x7fELF\x01' and integer(elf,24)==0x100000
    start=integer(elf,28)
    for i in range(integer(elf,44,2)):
        pos=start+i*integer(elf,42,2)
        if integer(elf,pos)!=1:
            continue
        offset=integer(elf,pos+4)
        address=integer(elf,pos+8)-0x100000
        length=integer(elf,pos+16)
        assert code[address:address+length]==elf[offset:offset+length]
    if executable is not None:
        return
    data=(w/'game.cia').read_bytes()
    cxi=(w/'game.cxi').read_bytes()
    assert data.count(cxi)==1 and integer(cxi,0x118,8)==TITLE_ID
    print('Verified ELF, executable content, icon, banner and RomFS. Homebrew test signatures.',flush=True)
    return data

def package():
    w=OUT/(OUT/'stage.txt').read_text().strip()
    assert w.resolve().parent==OUT.resolve()
    cia=verify(w)
    prefix='3ds/PGSD_3DS/'
    entry='cias/PGSD_3DS.cia'
    archive=OUT/'PGSD_3DS_CIA_SD.zip'
    tmp=archive.with_suffix('.zip.tmp')
    with zipfile.ZipFile(BUILD/'PGSD_3DS_Dual_Touch_SD.zip') as sd:
        manifest=json.loads(sd.read(prefix+'asset-manifest.json'))
        assert sha((BUILD/'PGSD_3DS.3dsx').read_bytes())==manifest[prefix+'PGSD_3DS.3dsx']['sha256']
        assert sd.read(prefix+'assets/runtime/runtime.id')==(w/'romfs/runtime.id').read_bytes()
        assets={n:v['sha256'] for n,v in manifest.items() if n.startswith(prefix+'assets/')}
        assert assets and all('..' not in Path(n).parts for n in assets)
        with zipfile.ZipFile(tmp,'w') as out:
            out.writestr(entry,cia,compress_type=zipfile.ZIP_DEFLATED)
            for n in sorted(assets):
                info=sd.getinfo(n)
                out.writestr(n,sd.read(n),compress_type=info.compress_type)
    with zipfile.ZipFile(tmp) as package:
        assert len(package.infolist())==1+len(assets) and set(package.namelist())==set(assets)|{entry}
        assert package.read(entry)==cia
        for n,h in assets.items():
            assert sha(package.read(n))==h,n
    tmp.replace(archive)
    shutil.copyfile(w/'game.cia',OUT/(APP+'.cia'))
    report={'title_id':f'{TITLE_ID:016X}','assets':len(assets),'cia':sha(cia),'cxi':sha((w/'game.cxi').read_bytes())}
    with archive.open('rb') as f:
        report['zip']=hashlib.file_digest(f,'sha256').hexdigest()
    (OUT/'verified.json').write_text(json.dumps(report,indent=2))
    print('Verified',len(assets),'assets and CIA. ZIP bytes',archive.stat().st_size)

if __name__=='__main__':
    package()
