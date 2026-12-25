"""Fixed matte shell, native paired screens, one continuous run and its own audio."""
from pathlib import Path
import json, os, sys, subprocess
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from PIL import Image
import cv2 as cv
from device import device
os.chdir(Path(__file__).resolve().parents[1])
out=Path('promo'); temp=out/'work/continuous'
run=Path((temp/'capture.log').read_text().splitlines()[0][11:])
cv.setNumThreads(2)
offsets=np.array(json.loads((run/'mix.json').read_bytes()))
ticks,indices=np.unique(offsets[:,0],return_index=True)
samples=offsets[indices,1]
audio=np.fromfile(run/'mix.pcm',dtype='<i2').reshape(-1,2)
first=54
start=int(np.interp(first,ticks,samples))
fps=30
count=int((len(audio)-start)*fps/32728)
timeline=start+np.arange(count)*32728/fps
frames=(np.rint(np.interp(timeline,samples,ticks)/2)*2).astype(int)
audio=resample_poly(audio[start:].astype(float),6000,4091,axis=0)[:count*1600]
audio[:960]*=np.linspace(0,1,960)[:,None]
audio[-21600:]*=np.linspace(1,0,21600)[:,None]
audio*=min(1,28900/np.max(abs(audio)))
wavfile.write(temp/'console.wav',48000,np.rint(audio).astype('<i2'))
print(count,frames[0],frames[-1],audio.shape)
# Matte graphite plastic, with the hardware indicator lights kept in color.
orig=np.array(device())
luma=cv.cvtColor(orig,cv.COLOR_RGBA2GRAY).astype('float32')
rgb=np.clip(luma[:,:,None]*[.88,.92,.99]+[5,6,7],0,255).astype('uint8')
for x,y,w,h in [(853,1096,50,6),(928,541,32,6),(913,125,40,18)]:
    rgb[y:y+h,x:x+w]=orig[y:y+h,x:x+w,:3]
shell=Image.fromarray(rgb)
shell.putalpha(Image.fromarray(orig[:,:,3]))
def layout(w,h,scale):
    width,height=round(scale*1000),round(scale*1120)
    base=Image.new('RGB',(w,h),(16,17,20))
    shape=shell.resize((width,height),Image.Resampling.LANCZOS)
    x,y=(w-width)//2,(h-height)//2
    base.paste(shape,(x,y),shape)
    arr=cv.cvtColor(np.array(base),cv.COLOR_RGB2BGR)
    coords=[]
    for sy,sw in [(54,740),(595,592)]:
        # All dimensions share one scale, preserving 5:3 and 4:3.
        unit=round(scale*148)
        lx=w//2-(unit*(5 if sw==740 else 4))//2
        ly=round(y+(sy+222)*scale-1.5*unit)
        coords.append(arr[ly:ly+3*unit,lx:lx+unit*(5 if sw==740 else 4)])
    return arr,coords
def display(data,shot):
    canvas,boxes=data
    for src,dst in zip((shot[:240,:400],shot[240:,40:360]),boxes):
        cv.resize(src,(dst.shape[1],dst.shape[0]),dst=dst,interpolation=cv.INTER_CUBIC)
    return canvas
targets=[('PGSD_3DS_Demo',1080,1350,1.02),('PGSD_3DS_Demo_16x9',1920,1080,.90)]
def export():
    jobs=[]
    for name,w,h,s in targets:
        arg=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','30','-i','pipe:0','-i',str(temp/'console.wav'),'-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-c:v','libx264','-preset','fast','-threads','6','-crf','15','-c:a','aac','-b:a','256k','-movflags','+faststart','-metadata','title=酒鬼女神的酒诡 | 3DS 非官方移植 · Azahar 双屏演示',str(out/(name+'.mp4'))]
        jobs.append((layout(w,h,s),subprocess.Popen(arg,stdin=subprocess.PIPE)))
    try:
        for i,t in enumerate(frames):
            f=cv.imread(str(run/f'frame_{t:05}.png'))
            assert f.shape==(480,400,3)
            for view,enc in jobs:
                enc.stdin.write(memoryview(display(view,f)))
            if i%300==0:print(i,flush=True)
    finally:
        for _,enc in jobs:enc.stdin.close()
        for _,enc in jobs:assert enc.wait()==0
if __name__=='__main__':
    if '--export' in sys.argv:export()
    else:
        for name,w,h,s in targets:
            f=cv.imread(str(run/'frame_01044.png'))
            preview=display(layout(w,h,s),f)
            cv.imwrite(str(out/'work'/(name+'.jpg')),cv.resize(preview,(int(w*.65),int(h*.65)),interpolation=cv.INTER_AREA),[cv.IMWRITE_JPEG_QUALITY,96])
