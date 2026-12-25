"""Cache and verify DSP ADPCM streams without modifying the original bank."""
import ctypes as ct
import hashlib
import json
import math
import subprocess
from pathlib import Path
from build import ASSETS, OUT, ROOT, TOOLS
from concurrent.futures import ThreadPoolExecutor

BANK=ASSETS/'audio'
CACHE=OUT/'compact/audio-cache'
records=json.loads((BANK/'index.json').read_bytes())['records']

def convert():
    CACHE.mkdir(parents=True,exist_ok=True)
    source=Path(__file__).with_name('encode.c')
    encoder=TOOLS/'audio/grok.c'
    includes=ROOT/'source'
    key=hashlib.sha256(source.read_bytes()+encoder.read_bytes()+(includes/'audio_adpcm.h').read_bytes()).hexdigest()
    dll=CACHE/'encode.dll'
    subprocess.run(['gcc','-shared','-O3','-fwrapv','-I',str(includes),str(source),str(encoder),
                    '-o',str(dll),'-lm'],check=True)
    encode=ct.CDLL(str(dll)).encode
    encode.argtypes=[ct.c_char_p,ct.c_uint,ct.c_uint,ct.c_char_p,ct.POINTER(ct.c_double)]
    def one(r):
        data=(BANK/r['file']).read_bytes()
        assert len(data)==2*r['frames']*r['channels']
        assert hashlib.sha256(data).hexdigest()==r['pcm_sha256']
        dst=CACHE/('%04d.adp'%r['id'])
        stamp=dst.with_suffix('.json')
        if stamp.is_file() and dst.is_file():
            prev=json.loads(stamp.read_bytes())
            if prev['codec']==key and prev['pcm']==r['pcm_sha256'] and prev['sha']==hashlib.sha256(dst.read_bytes()).hexdigest():
                return prev
        stats=(ct.c_double*2)()
        status=encode(data,r['frames'],r['channels'],str(dst).encode(),stats)
        if status: raise ValueError((r['file'],status))
        assert dst.stat().st_size==(32+8*((r['frames']+13)//14))*r['channels']
        row=dict(codec=key,pcm=r['pcm_sha256'],sha=hashlib.sha256(dst.read_bytes()).hexdigest(),
                 energy=stats[0],error=stats[1],bytes=dst.stat().st_size)
        stamp.write_text(json.dumps(row))
        return row
    items=[r for r in records if r['category'] in ('BGM','Voice')]
    with ThreadPoolExecutor(3) as pool:
        rows=list(pool.map(one,items))
    for category in ['BGM','Voice']:
        values=[s for r,s in zip(items,rows) if r['category']==category]
        snr=10*math.log10(sum(x['energy'] for x in values)/sum(x['error'] for x in values))
        print(category,len(values),'streams',sum(x['bytes'] for x in values),'bytes, SNR %.2f dB'%snr,flush=True)

if __name__=='__main__':
    convert()
