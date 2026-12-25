"""Dual-screen edit using frame and audio clocks from each isolated emulator run."""
from pathlib import Path
import json,sys,subprocess
import numpy as np
from scipy.signal import resample_poly
from scipy.io import wavfile
from hybrid import (frame,screen,display,aw,cv,branding,asset,shadow,paste,poster,panels,Image,ImageEnhance,L,smooth,out)
work=out/'work/montage'
def find_recording(name):
    d=out/'work/continuous' if name=='battle' else work/name
    return Path((d/'capture.log').read_text().splitlines()[0][11:])
class Capture:
    def __init__(self,name):
        self.path=find_recording(name)
        a=np.array(json.loads((self.path/'mix.json').read_bytes()))
        self.ticks,ix=np.unique(a[:,0],return_index=True)
        self.pts=a[ix,1]/32728
        src=np.fromfile(self.path/'mix.pcm',dtype='<i2').reshape(-1,2)
        self.sound=resample_poly(src.astype(np.float32),6000,4091,axis=0)
    def segment(self,begin,end,gain):
        a,b=np.interp([begin,end],self.ticks,self.pts)
        frames=round((b-a)*30)
        ticks=np.rint(np.interp(a+np.arange(frames)/30,self.pts,self.ticks)/2).astype(int)*2
        paths=[self.path/f'frame_{t:05}.png' for t in ticks]
        assert all(f.exists() for f in paths)
        start=round(a*48000)
        return paths,self.sound[start:start+1600*frames].copy()*gain
def discovery():
    lay=poster('fb21720c00d908f1',1320,441,329,.21)
    for key,size,x,y,deg in [('547c67de5c5f12ad',360,394,260,23),('e8dd2ad1363ed62b',226,625,354,-13)]:
        obj=asset(key)
        obj=obj.crop(obj.getbbox())
        obj=obj.resize((round(size*obj.width/obj.height),size),L).rotate(deg,Image.Resampling.BICUBIC,expand=True)
        shadow(lay,obj,x,y+11,18,(17,4,17,255))
        paste(lay,obj,x,y)
    return branding(lay)
panels=panels+[discovery(),branding(poster('8fc3d200f7c2e12d',1260,468,343,.83))]
# First and last ticks refer to the original recordings. No time scaling.
edits=[
    ('intro',54,208,0,1.8),
    ('intro',2212,2394,0,1.95),
    ('intro',2570,3146,4,1),
    ('explore',880,1054,5,1.38),
    ('explore',1162,1554,5,1.38),
    ('story',1066,1400,0,1),
    ('story',1640,1884,0,1.4),
    ('battle',1028,1500,1,1),
    ('battle',1500,1890,2,1),
    ('last',146,440,6,1.7),
    ('last',530,797,6,1),
    ('last',916,1098,6,1),
    ('last',1346,1592,3,1)]
def sequence():
    sequence=[];sections=[];parts=[]
    sources={k:Capture(k) for k in dict.fromkeys(e[0] for e in edits)}
    for j,(name,start,end,art,gain) in enumerate(edits):
        paths,pcm=sources[name].segment(start,end,gain)
        sections.append((len(sequence),art))
        print(round(len(sequence)/30,2),name,start,end,round(len(paths)/30,2))
        if j==0:pcm[:1100]*=np.linspace(0,1,1100)[:,None]
        if j and (name,start)!=(edits[j-1][0],edits[j-1][2]):
            # Short fades at cuts, leaving dialogue at its on-screen position.
            n=3200
            parts[-1][-n:]*=np.linspace(1,0,n)[:,None]
            pcm[:n]*=np.linspace(0,1,n)[:,None]
        sequence.extend(paths)
        parts.append(pcm)
    mix=np.concatenate(parts)
    assert len(mix)==1600*len(sequence)
    mix[-25000:]*=np.linspace(1,0,25000)[:,None]
    print('Peak',np.max(abs(mix)), 'Frames',len(sequence))
    mix*=min(1,28300/np.max(abs(mix)))
    wavfile.write(work/'edit.wav',48000,np.rint(mix).astype('<i2'))
    return sequence,sections
sequence,sections=sequence()
def render(i):
    k=max(j for j,(p,_) in enumerate(sections) if i>=p)
    start,art=sections[k]
    panel=panels[art]
    if k and sections[k-1][1]!=art and i-start<13:
        p=float(smooth((i-start+1)/13))
        panel=cv.addWeighted(panels[sections[k-1][1]],1-p,panel,p,0)
    frame[:,:aw]=panel
    shot=cv.imread(str(sequence[i]))
    assert shot.shape==(480,400,3)
    return display((frame,screen),shot)
if __name__=='__main__':
    if '--export' in sys.argv:
        path=out/'PGSD_3DS_Trailer_v5.mp4'
        marks=[(0,'标题菜单'),(1,'酒馆探索'),(2,'初次见面'),(3,'兔子与笔记'),(5,'剧情选项'),(7,'出牌与选杯'),(9,'地狱的99场对决')]
        ch=[';FFMETADATA1']
        for j,(part,title) in enumerate(marks):
            start=sections[part][0]
            end=sections[marks[j+1][0]][0] if j+1<len(marks) else len(sequence)
            ch.extend(['[CHAPTER]','TIMEBASE=1/30',f'START={start}',f'END={end}',f'title={title}'])
        (work/'chapters.txt').write_text('\n'.join(ch)+'\n',encoding='utf-8')
        cmd=['ffmpeg' ,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1920x1080','-r','30','-i','pipe:0','-i',str(work/'edit.wav'),'-f','ffmetadata','-i',str(work/'chapters.txt'),'-map','0:v','-map','1:a','-map_chapters','2','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-c:v','libx264','-crf','15','-preset','fast','-c:a','aac','-b:a','256k','-movflags','+faststart','-metadata','title=酒鬼女神的酒诡 | 3DS 非官方移植 · Azahar 双屏演示',str(path)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as encoder:
            for i in range(len(sequence)):
                shot=render(i)
                if i==sections[6][0]+49:cv.imwrite(str(out/'PGSD_3DS_Cover_v5.jpg'),shot,[cv.IMWRITE_JPEG_QUALITY,98])
                encoder.stdin.write(memoryview(shot))
            encoder.stdin.close()
            assert encoder.wait()==0
    else:
        grid=[cv.resize(render(i+min(45,((sections[j+1][0] if j+1<len(sections) else len(sequence))-i)//2)),(520,292),interpolation=cv.INTER_AREA) for j,(i,a) in enumerate(sections)]
        cv.imwrite(str(work.parent/'montage_review.jpg'),np.vstack([np.hstack(grid[n:n+3]) for n in range(0,12,3)]),[cv.IMWRITE_JPEG_QUALITY,94])
