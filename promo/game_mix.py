"""Only local game audio. Every ID is the original audio catalog key."""
from pathlib import Path
import json,hashlib
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from functools import lru_cache
def mixdown():
    root=Path('.local/original-full/audio')
    lookup=json.loads((root/'index.json').read_bytes())['records']
    rate=24000
    @lru_cache(None)
    def sound(n):
        r=lookup[n]
        raw=(root/r['file']).read_bytes()
        assert r['rate']==rate and r['id']==n and hashlib.sha256(raw).hexdigest()==r['pcm_sha256']
        return np.frombuffer(raw,dtype='<i2').reshape(-1,r['channels'])/32768.
    # Use the unbroken last section of the battle track, including its ending.
    track=np.zeros((36*rate,2))
    music=track.copy()
    music[round(1.44*rate):]=sound(1)[round(61.44*rate):]*2.3
    music[round(1.44*rate):round(1.44*rate)+720]*=np.linspace(0,1,720)[:,None]
    cues=[]
    def cue(n,t,peak=.3):
        v=sound(n)
        start=round(rate*t)
        out=track[start:start+len(v)]
        out+=v[:len(out)]*peak/np.max(np.abs(v))
        cues.append((round(t,3),n,lookup[n]['export']))
    cue(124,.06,.33)
    cue(78,.52,.27)
    cue(68,1.37,.33)
    cue(109,3.36,.26)
    cue(141,5.32,.21)
    cue(135,7.2,.26)
    # Map the logged event ticks to the same cuts used for both LCDs.
    for tick,n,p in [(771,71,.23),(788,73,.20),(819,110,.16),(849,134,.24),(896,134,.21),(919,134,.24)]:
        cue(n,7.2+(tick-660)*3.84/264,p)
    for tick in [1051,1087,1123,1251]:
        cue(101 if tick!=1251 else 142,11.04+(tick-924)*3.84/328,.27)
    cue(68,15.35,.42)
    cue(497,15.39,.5)
    cue(80,17.51,.31)
    for tick,n in [(1746,112),(1748,51),(1761,52),(1775,53),(1789,54),(1804,55),(1830,112),(1832,51)]:
        cue(n,18.72+(tick-1746)*1.92/186,.23 if n==112 else .15)
    cue(163,20.64,.23)
    for tick,n,p in [(1421,69,.23),(1631,69,.23),(1636,176,.29),(1833,168,.25),(1836,600,.40)]:
        cue(n,20.64+(tick-1292)*5.76/684,p)
    cue(66,26.40,.27)
    cue(68,30.16,.35)
    cue(109,31.22,.2)
    ts=np.arange(len(track))/rate
    duck=np.interp(ts,[0,15.22,15.46,17.36,17.67,25.04,25.3,26.21,26.56,36],[1,1,.59,.59,1,1,.61,.61,1,1])
    track+=music*duck[:,None]
    track[-8000:]*=np.linspace(1,0,8000)[:,None]
    track=resample_poly(track,2,1,axis=0)
    track*=.85/np.max(abs(track))
    wavfile.write('promo/work/game_mix.wav',48000,np.rint(track*32767).astype('int16'))
    Path('promo/work/game_audio_cues.json').write_text(json.dumps(dict(music=lookup[1]['export'],start=61.44,cues=cues),indent=2))
if __name__=='__main__':mixdown()
