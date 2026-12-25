"""Continuous dual-LCD capture with a quiet, separately composited art panel."""
import subprocess,sys
from pathlib import Path
import numpy as np
import cv2 as cv
from PIL import Image, ImageFilter, ImageDraw, ImageFont, ImageEnhance
from demo import frames, fps, run, temp, out, display, shell
assets=Path('.local/original-full')
L=Image.Resampling.LANCZOS
def asset(key):
    return Image.open(assets/'textures'/(key+'.png')).convert('RGBA')
def smooth(a):
    t=np.clip(a,0,1)
    return t*t*(3-2*t)
y,x=np.ogrid[:1080,:1920]
def radial(x0,y0,a,b):
    return np.exp(-((x-x0)/a)**2-((y-y0)/b)**2)[:,:,None]
bg=np.float32([14,10,17])+radial(441,405,570,595)*[52,4,22]+radial(1310,400,830,710)*[31,6,17]
bg+=radial(1043,102,560,507)*[16,6,9]
bg+=np.random.default_rng(421).normal(0,.92,(1080,1920,1))
base=Image.fromarray(np.clip(bg,0,255).astype('uint8')).convert('RGBA')
def paste(bg,im,px,py):
    bg.alpha_composite(im,(int(px-im.width/2),int(py-im.height/2)))
def shadow(bg,im,px,py,blur,color):
    layer=Image.new('L',bg.size)
    layer.paste(im.getchannel('A'),(int(px-im.width/2),int(py-im.height/2)))
    bg.paste(color,(0,0,*bg.size),layer.filter(ImageFilter.GaussianBlur(blur)))
# Fixed graphite device with both screens held in the original hardware ratios.
center=1390
size=920
body=shell.resize((size,round(1.12*size)),L)
shadow(base,body,center,550,32,(6,3,9,255))
paste(base,body,center,540)
frame=cv.cvtColor(np.array(base),cv.COLOR_RGBA2BGR)
screen=[]
for cy,ns in [(276,5),(817,4)]:
    w=136*ns
    top=round(540+(cy-560)*.92-204)
    screen.append(frame[top:top+408,center-w//2:center+w//2])
# Art is confined to the left of the device. Only the artwork changes.
aw=922
xx,yy=np.meshgrid(np.arange(aw),np.arange(1080))
alpha=(1-smooth((xx-624)/298))*(1-smooth((yy-295)/342))
artbase=base.crop((0,0,aw,1080))
def poster(key,width,px,py,opacity=.83):
    am=artbase.copy()
    a=asset(key).resize((width,round(width*9/16)),L)
    a=ImageEnhance.Color(a).enhance(.87)
    l=Image.new('RGBA',am.size)
    paste(l,a,px,py)
    m=np.array(l.getchannel('A'))*alpha*opacity
    l.putalpha(Image.fromarray(m.astype('uint8')))
    am.alpha_composite(l)
    return am
def card_art():
    layer=poster('fb21720c00d908f1',1320,441,329,.20)
    for j in (-1,1,0):
        card=asset('6d318332d3d1d2d1' if j else '1623dde7de4eccfa')
        card.thumbnail((222 if j else 245,410),L)
        if j:card=ImageEnhance.Brightness(card).enhance(.72)
        card=card.rotate(-j*17,Image.Resampling.BICUBIC,expand=True)
        cx=460+j*166;cy=268+abs(j)*42
        shadow(layer,card,cx,cy+12,14,(13,3,10,255))
        paste(layer,card,cx,cy)
    return layer
def cups():
    layer=poster('fb21720c00d908f1',1312,451,330,.27)
    glass=asset('01bb659e6dd086cd')
    glass=glass.crop(glass.getbbox())
    glass.thumbnail((172,254),L)
    for j in (-1,1,0):
        cx=460+j*233
        cy=288 if j else 311
        shadow(layer,glass,cx,cy+12,22,(20,2,11,255))
        paste(layer,glass if j==0 else ImageEnhance.Brightness(glass).enhance(.78),cx,cy)
        ImageDraw.Draw(layer).text((cx,cy+3),'?' if j else '1',font=ImageFont.truetype('C:/Windows/Fonts/georgiab.ttf',84),anchor='mm',fill='#761938')
    return layer
logo=Image.open(next((assets/'ui-source').glob('*logo*'))).convert('RGBA')
logo=logo.crop(logo.getbbox())
logo.thumbnail((794,397),L)
logo=ImageEnhance.Brightness(logo).enhance(1.21)
def branding(a):
    shadow(a,logo,461,697,17,(10,2,7,255))
    paste(a,logo,461,689)
    draw=ImageDraw.Draw(a)
    font=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',42)
    txt='3DS 非官方移植'
    widths=[font.getlength(c) for c in txt]
    width=sum(widths)+(len(txt)-1)*5
    xx=461-width/2
    for c,w in zip(txt,widths):
        draw.text((xx,956),c,font=font,anchor='lm',fill='#f3ddd5')
        xx+=w+5
    for j in (-1,1):
        u=461+j*(width/2+30)
        v=u+j*92
        draw.line((u,955,v,955),fill='#98576a',width=2)
        draw.polygon([(v-5,955),(v,948),(v+5,955),(v,962)],fill='#df9c91')
    return cv.cvtColor(np.array(a),cv.COLOR_RGBA2BGR)
panels=[branding(poster('616a0b38dc84302c',1180,457,327,.83)),
        branding(card_art()),branding(cups()),
        branding(poster('a908ba0259067ce3',1170,404,321,.77)),
        branding(poster('fb21720c00d908f1',1312,453,338,.85))]
def render(i):
    tick=frames[i]
    # Cross-dissolve the side illustration on the corresponding in-game event.
    stage=panels[0]
    for k,at in enumerate([821,1502,1861,2388]):
        if tick<at-12:break
        if tick>at+20:
            stage=panels[k+1]
        else:
            p=float(smooth((tick-at+12)/32))
            stage=cv.addWeighted(panels[k],1-p,panels[k+1],p,0)
    frame[:,:aw]=stage
    shot=cv.imread(str(run/f'frame_{tick:05}.png'))
    assert shot.shape==(480,400,3)
    return display((frame,screen),shot)
def export():
    path=out/'PGSD_3DS_Trailer_v4.mp4'
    cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s','1920x1080','-r',str(fps),'-i','pipe:0','-i',str(out/'PGSD_3DS_Demo_16x9.mp4'),'-map','0:v:0','-map','1:a:0','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-c:v','libx264','-crf','15','-preset','fast','-c:a','copy','-movflags','+faststart','-metadata','title=酒鬼女神的酒诡 | 3DS 非官方移植 · Azahar 双屏演示',str(path)]
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as p:
        for i in range(len(frames)):
            m=render(i)
            if i==265:cv.imwrite(str(out/'PGSD_3DS_Cover_v4.jpg'),m,[cv.IMWRITE_JPEG_QUALITY,98])
            p.stdin.write(memoryview(m))
        p.stdin.close()
        assert p.wait()==0
if __name__=='__main__':
    if '--export' in sys.argv:export()
    else:
        shots=[cv.resize(render(i),(800,450),interpolation=cv.INTER_AREA) for i in (53,246,482,823,978,1253)]
        cv.imwrite('promo/work/mix_review.jpg',np.vstack([np.hstack(shots[i:i+2]) for i in range(0,6,2)]),[cv.IMWRITE_JPEG_QUALITY,95])
