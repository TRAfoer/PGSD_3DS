"""36-second PGSD teaser. Run capture.py, then film.py from the project root."""
from pathlib import Path
from functools import lru_cache
import os,sys,math,subprocess,json
import numpy as np,cv2 as cv
from PIL import Image,ImageDraw,ImageFont,ImageFilter,ImageEnhance
from device import device
os.chdir(Path(__file__).resolve().parents[1])
cv.setNumThreads(5)
D=Path('promo'); W=D/'work'; ROOT=Path('.local/original-full')
src=W/json.loads((W/'source.json').read_text())['stage']
streams={k.stem:Path(k.read_text().splitlines()[0][11:]) for k in src.glob('*.log')}
def shot(k,t):
    path=streams[k]/f'frame_{2*round(t/2):05}.png'
    im=cv.imread(str(path))
    if im is None:raise IOError(path)
    return im
def art(code):
    return Image.open(ROOT/'textures'/(code+'.png')).convert('RGBA')
def bgr(im):return cv.cvtColor(np.array(im),cv.COLOR_RGBA2BGR)
def rgba(im):return cv.cvtColor(np.array(im),cv.COLOR_RGBA2BGRA)
scene=[bgr(art(k)) for k in ('616a0b38dc84302c','a908ba0259067ce3','8fc3d200f7c2e12d','fb21720c00d908f1')]
shell=rgba(device())
logo=Image.open(next((ROOT/'ui-source').glob('*logo*'))).convert('RGBA')
logo=ImageEnhance.Brightness(logo.crop(logo.getbbox())).enhance(1.24)
logo.thumbnail((1040,540),Image.Resampling.LANCZOS)
logo=rgba(logo)
cards=[rgba(art(k).resize((210,372),Image.Resampling.LANCZOS)) for k in ['3cc74ec3148d22a2','1623dde7de4eccfa','9bbb15e09ff92a4d']]
cup=art('01bb659e6dd086cd')
cup=rgba(cup.crop(cup.getbbox()).resize((143,203),Image.Resampling.LANCZOS))
def sat(x):return min(1.,max(0.,x))
def ease(x):return 1-(1-sat(x))**4
def smooth(x):x=sat(x);return x*x*(3-2*x)
def mix(a,b,t):return a+(b-a)*t
def over(bg,im,x,y,alpha=1):
    h,w=im.shape[:2]; H,B=bg.shape[:2];x=round(x);y=round(y)
    if x>=B or y>=H or x+w<=0 or y+h<=0 or alpha<=0:return
    obj=im[max(-y,0):min(h,H-y),max(-x,0):min(w,B-x)]
    dst=bg[max(y,0):min(H,y+h),max(x,0):min(B,x+w)]
    a=cv.cvtColor(obj[:,:,3],cv.COLOR_GRAY2BGR)
    if alpha<1:a=cv.convertScaleAbs(a,alpha=alpha)
    dst[:]=cv.add(cv.multiply(obj[:,:,:3],a,scale=1/255),cv.multiply(dst,cv.bitwise_not(a),scale=1/255))
def put(bg,im,x,y,s=1,ang=0,a=1):
    if a<=0 or s<=0:return
    h,w=im.shape[:2]
    if ang:
        m=cv.getRotationMatrix2D((w/2,h/2),ang,s)
        bw,bh=math.ceil(abs(m[0,0])*w+abs(m[0,1])*h),math.ceil(abs(m[0,1])*w+abs(m[0,0])*h)
        m[:,2]+=[(bw-w)/2,(bh-h)/2]
        im=cv.warpAffine(im,m,(bw,bh))
    elif s!=1:im=cv.resize(im,(max(1,round(w*s)),max(1,round(h*s))),interpolation=cv.INTER_LINEAR)
    over(bg,im,x-im.shape[1]/2,y-im.shape[0]/2,a)
def crop(im,cx,cy,w):
    z=1920/w
    return cv.warpAffine(im,np.float32([[z,0,960-z*cx],[0,z,540-z*cy]]),(1920,1080),flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
cream='#ffead3';gold='#ffcb90';pink='#ff457c'
ser='STZHONGS.TTF';bold='YouSheBiaoTiHei-2.ttf';eng='GARA.TTF';sans='msyhbd.ttc'
@lru_cache(None)
def txt(label,size,face=ser,col=cream,spacing=0,stroke=0):
    font=ImageFont.truetype('C:/Windows/Fonts/'+face,size)
    ls=list(label) if spacing else [label]
    widths=[font.getlength(ch) for ch in ls]
    im=Image.new('RGBA',(int(sum(widths)+abs(spacing)*len(ls)+size*2),size*3))
    g=ImageDraw.Draw(im);x=size
    for ch,w in zip(ls,widths):
        g.text((x,size*1.4),ch,font=font,fill=col,anchor='lm',stroke_width=stroke,stroke_fill=col)
        x+=w+spacing
    im=im.crop(im.getbbox())
    pad=22
    bg=Image.new('RGBA',(im.width+pad*2,im.height+pad*2))
    shadow=Image.new('RGBA',im.size,'#1b0114')
    shadow.putalpha(im.getchannel('A'))
    bg.alpha_composite(shadow,(pad,pad+6))
    bg=bg.filter(ImageFilter.GaussianBlur(6))
    bg.alpha_composite(im,(pad,pad))
    return rgba(bg)
def line(b,x,y,word,size,face=ser,color=cream,track=0,enter=1,stroke=0):
    q=ease(enter)
    if q>0:put(b,txt(word,size,face,color,track,stroke),x,y+(1-q)*42,a=q)
def decor(b,x,y,w,word,sz=33):
    t=txt(word,sz,sans,gold,6)
    for sign in [-1,1]:
        u=int(x+sign*(t.shape[1]/2+6));v=int(x+sign*w/2)
        cv.line(b,(u,y),(v,y),(113,153,215),1,16)
        cv.fillConvexPoly(b,np.int32([(v-6,y),(v,y-8),(v+6,y),(v,y+8)]),(155,197,245),16)
    put(b,t,x,y)
rng=np.random.default_rng(185)
yy,xx=np.ogrid[:1080,:1920]
def mask(arr):return cv.cvtColor(np.clip(arr*255,0,255).astype('uint8'),cv.COLOR_GRAY2BGR)
back=np.zeros((1080,1920,3),np.float32)
def field(x,y,w,h):return np.exp(-((xx-x)/w)**2-((yy-y)/h)**2)
back[:]=[17,5,13]
back+=field(1450,400,720,650)[:,:,None]*[51,13,99]
back+=field(350,570,420,480)[:,:,None]*[37,13,62]
back+=field(0,0,820,380)[:,:,None]*[20,6,29]
back+=rng.normal(0,1.75,(1080,1920,1))
back=back.clip(0,255).astype('uint8')
base=back.copy()
for z in range(-1200,3200,152):
    for slope in (-1,1):cv.line(base,(z,0),(z+slope*760,1080),(89,54,124),2,16)
for r in [492,505,543,641,647,800,805]:
    cv.circle(base,(1402,530),r,(112,137,221),2,16)
back=cv.addWeighted(base,.19,back,.81,0)
def frame(b):
    for j in [31,38]:
        cv.rectangle(b,(j,j),(1919-j,1079-j),(72,72,135) if j==31 else (46,41,84),1,16)
    for x in (39,1880):
        for y in (39,1040):
            cv.fillConvexPoly(b,np.int32([(x-11,y),(x,y-13),(x+11,y),(x,y+13)]),(131,182,253),16)
particles=rng.random((135,5))
def dust(b,t):
    for x,y,q,r,ph in particles:
        x=int((1920*x+17*math.sin(t*.7+q*5))%1920);y=int((y*1080-t*(14+q*32))%1080)
        f=(.5+.5*math.sin(t*2.8+ph*26))*(.3+.7*r)
        if f<.15:continue
        co=(int(169*f),int(187*f),int(255*f))
        cv.circle(b,(x,y),1+int(f*2),co,-1,16)
        if f>.75:
            cv.line(b,(x-6,y),(x+6,y),co,1,16)
            cv.line(b,(x,y-10),(x,y+10),co,1,16)
grad=mask(.98-.87*smooth(1)*np.clip((yy-670)/380,0,1)**1.6+0*xx)
vign=mask(1-.52*((xx-960)**2/960**2+(yy-540)**2/540**2)**1.35/2.55)
shade=mask(.97-.94*(1-np.clip((xx-530)/780,0,1))**1.4+0*yy)
def tint(im,m):return cv.multiply(im,m,scale=1/255)
def lcd(b,pair,t,dur,tap=None,size=1,left=False):
    obj=shell.copy()
    for src0,x,y,w in [(pair[:240],130,54,740),(pair[240:,40:360],204,595,592)]:
        obj[y:y+444,x:x+w,:3]=cv.resize(src0,(w,444),interpolation=cv.INTER_CUBIC)
    if tap:
        tx,ty,q=tap
        if 0<=q<1:
            p=(int(204+1.85*tx),int(595+1.85*ty))
            color=(int(245*(1-q*.45)),255,187,255)
            cv.circle(obj,p,int(18+48*ease(q)),color,max(1,int(6*(1-q))),16)
            if q<.42:cv.circle(obj,p,11,(236,255,255,255),-1,16)
    u=t/dur
    s=(.821+.041*u+.05*(1-ease(t/.5)))*size
    theta=.045-.067*u
    phi=-.175+.21*u
    pts=np.float32([[0,0],[1000,0],[1000,1120],[0,1120]])
    dst=[]
    for x,y in pts-[500,560]:
        z=s*2300/(2300+x*math.sin(phi))
        x=x*math.cos(phi)
        dst.append([(548 if left else 570)+z*(x*math.cos(theta)-y*math.sin(theta))+(-84 if left else 84)*(1-ease(t/.45)),535+z*(x*math.sin(theta)+y*math.cos(theta))+7*math.sin(t*1.5)])
    m=cv.getPerspectiveTransform(pts,np.float32(dst))
    proj=cv.warpPerspective(obj,m,(1120,1080))
    over(b,proj,0 if left else 804,0)
def info(b):
    put(b,txt('非官方移植   /   Azahar 模拟器画面',26,'msyh.ttc','#eed7dc',1),517,950)
def tag(b,x,y,t):
    decor(b,x,y-77,660,'非官方移植',30)
    line(b,x,y,'3DS 双屏触控版',72,bold,cream,4,t/.45)
def flash(b,u):
    if 0<=u<.23:
        q=(1-u/.23)**3
        b=cv.addWeighted(b,1-.53*q,np.full_like(b,(205,215,255)),.64*q,0)
    return b
from game_mix import mixdown
def stage(t,left=False):
    b=(cv.flip(back,1) if left else back.copy())
    dust(b,t);frame(b)
    return b
def note(b,x):
    line(b,x,951,'非官方移植   /   Azahar 模拟器画面',26,'msyh.ttc','#eed7dc',1)
def render(i):
    t=i/30
    if t<3.36:
        if t<1.44:
            b=tint(crop(scene[3],960,515,1830-325*t),grad)
            line(b,960,882,'今晚，和女神碰一杯。',86,ser,cream,8,t/.32,1)
            b=cv.convertScaleAbs(b,alpha=sat(t/.22))
        else:
            u=t-1.44
            b=tint(crop(scene[0],939,492,1310+259*ease(u/.55)+76*u),grad)
            line(b,960,882,'谁会先醉倒？',111,ser,cream,10,u/.32,2)
            b=flash(b,u)
    elif t<7.2:
        u=t-3.36;b=stage(t)
        lcd(b,shot('bar',626+u*118),u,3.84)
        k=ease(u/.48)
        put(b,logo,496,427+48*(1-k),.73+.04*k+.009*u,a=k)
        if u>.19:tag(b,496,801,u-.19)
        line(b,496,950,'Azahar 模拟器画面',26,'msyh.ttc','#eed7dc',1)
    elif t<14.88:
        u=t-7.2
        f=660+min(u,3.84)*264/3.84+max(0,u-3.84)*328/3.84
        tap=None
        if 1009<=f<1185:
            tx=np.interp(f,[1010,1048,1050,1084,1086,1120,1122,1184],[160,160,250,250,160,160,250,250])
            tap=(tx,108,.08+.31*(f%37)/37)
        if f>1218:tap=(250,108,(f-1218)/38)
        b=stage(t,True)
        lcd(b,shot('play',f),u,7.68,tap,left=True)
        x=1408
        if u<3.84:
            decor(b,x,206,660,'洗杯',36)
            line(b,x,377,'盯紧那杯 1 度的酒',82,ser,cream,4,u/.4,2)
        else:
            decor(b,x,206,660,'下屏触控',36)
            line(b,x+14,374,'你选哪杯？',124,ser,cream,5,(u-3.84)/.31,2)
        for j in range(3):
            q=ease((u-.04-j*.1)/.46)
            y=598+(1-q)*64+5*math.sin(u*3+j)
            # When the game hides its numbers the larger guide does too.
            flip=smooth((u-2.80)/.33)
            w=1.08*(1-.9*math.sin(flip*math.pi))
            glass=cv.resize(cup,(round(143*w),219))
            dx=(j-1)*221*(1-.73*math.sin(math.pi*sat((u-2.84)/.74)))
            put(b,glass,x+dx,y,a=q)
            symbol='551'[j] if flip<.5 else '?'
            put(b,txt(symbol,78,'georgiab.ttf','#7a1236'),x+dx,y+7,a=q*abs(1-2*flip)*sat((abs(dx)+.01)/152 if j!=1 else 1))
        if u<3.84:
            line(b,x,820,'记住度数，别跟丢了。',42,sans,gold,3,(u-.54)/.4)
        else:
            line(b,x,820,'滑动选杯   ·   轻点锁定',43,sans,gold,3,(u-3.92)/.4)
        note(b,x)
    elif t<20.64:
        u=t-14.88
        b=stage(t)
        f=1252+u*363/3.84 if u<3.84 else 1746+(u-3.84)*186/1.92
        lcd(b,shot('play',f),u,5.76)
        x=492
        if u<3.84:
            decor(b,x,183,640,'碰杯',36)
            # Illustrated detail within a chamfered window, beside the two LCDs.
            q=ease(u/.45)
            w=792;h=465
            img=cv.resize(scene[1],(round(854+23*u),round(480+13*u)),interpolation=cv.INTER_AREA)
            im=img[5:h+5,14:w+14].copy()
            m=np.zeros((h,w),np.uint8)
            pts=np.int32([(48,1),(w-48,1),(w-2,48),(w-2,h-48),(w-48,h-2),(48,h-2),(1,h-48),(1,48)])
            cv.fillConvexPoly(m,pts,255,16)
            cv.polylines(im,[pts],True,(132,190,242),4,16)
            put(b,np.dstack((im,m)),x,497+35*(1-q),a=q)
            line(b,x,832,'这一杯，敬你和我。',65,ser,cream,4,u/.37,1)
        else:
            v=u-3.84
            decor(b,x,196,630,'醉酒度',36)
            line(b,x,351,'右边那杯，猜对了吗？',70,ser,cream,2,v/.23,2)
            leftscore=sum(f>=tick for tick in [1748,1761,1775,1789,1804])
            rightscore=int(f>=1832)
            for off,lbl,val,col in [(-188,'女神',leftscore,pink),(188,'你',rightscore,cream)]:
                line(b,x+off,529,lbl,51,sans,gold,4,v/.26)
                line(b,x+off,710,'+'+str(val),181,'timesbi.ttf',col,0,v/.22)
            cv.line(b,(x,536),(x,780),(108,135,191),2,16)
            b=flash(b,v)
        note(b,x)
    elif t<26.4:
        u=t-20.64
        f=1292+u*684/5.76
        b=stage(t,True)
        tap=(160,108,(f-(1390 if f<1540 else 1600))/39)
        lcd(b,shot('hand',f),u,5.76,tap,left=True)
        x=1408
        decor(b,x,159,652,'手牌对决',35)
        line(b,x,297,'打出酒诡',113,ser,cream,9,u/.4,2)
        for j in [0,2,1]:
            q=ease((u-.05-j*.094)/.5)
            focus=ease((u-2.86)/.48)
            w=.82+q*.098+focus*(.17 if j==1 else -.07)
            put(b,cards[j],x+(j-1)*(202-40*focus)*q,595+abs(j-1)*38+95*(1-q)-7*math.sin(u*3+j),w,(1-j)*19*q,a=q*(1 if j==1 else 1-.44*focus))
        line(b,x,860,'用「查验」看清酒的度数',42,sans,gold,2,(u-.5)/.5)
        note(b,x)
    elif t<30.24:
        u=t-26.4
        b=stage(t)
        lcd(b,shot('challenge',700+u*92),u,3.84)
        decor(b,502,195,655,'挑战模式',36)
        line(b,502,330,'地狱的',92,ser,cream,11,u/.42,2)
        k=ease((u-.08)/.37)
        put(b,txt('99',345,'timesbi.ttf',pink,-17),485,548,1.45-.45*k,a=k)
        line(b,502,805,'场对决',119,ser,cream,11,(u-.32)/.4,2)
        note(b,502)
    elif t<31.2:
        u=t-30.24
        b=flash(crop(scene[2],920,504,1770-260*u),u)
    else:
        u=t-31.2
        b=back.copy()
        w=1920+int(100*math.exp(-1.6*u))+round(u*7)
        right=cv.resize(scene[0],(w,round(w*.5625)),interpolation=cv.INTER_CUBIC)
        h=right.shape[0]
        # Extend the full-bleed key illustration below the title safe area.
        right=right[(h-1080)//2:(h-1080)//2+1080]
        layer=np.zeros_like(b)
        layer[:,468:]=right[:,:1452]
        b=cv.add(tint(b,cv.bitwise_not(shade)),tint(layer,shade))
        dust(b,t);frame(b)
        x=554
        q=ease(u/.56)
        put(b,logo,x,419,1.13-.2*q,a=q)
        if u>.25:tag(b,x,806,u-.25)
        line(b,x,951,'PGSD_3DS     /     仅供学习交流     /     原作版权归各权利人所有',25,'msyh.ttc','#e8c4cd',0,(u-.5)/.42)
        b=flash(b,u)
        if u>4.21:b=cv.convertScaleAbs(b,alpha=1-smooth((u-4.21)/.56))
    # Close and reopen a gold-edged diamond mask across the feature cuts.
    dt=min([t-k for k in [3.36,7.2,14.88,20.64,26.4]],key=abs)
    if abs(dt)<.24:
        q=1-smooth(abs(dt)/.24)
        cx,cy=960,540
        for extra,col in [(0,(144,175,227)),(-7,(51,8,92)),(-48,(28,6,38))]:
            rad=int(q*1930)+extra
            if rad<=0:continue
            for x in (0,1920):
                for y in (0,1080):
                    pts=np.int32([(x,y),(x+rad*(1 if x==0 else -1),y),(x,y+rad*(1 if y==0 else -1)*.636)])
                    cv.fillConvexPoly(b,pts,col,16)
    return b
def preview():
    frames=[]
    for t in [1.2,2.5,4.7,6.1,8.9,10.7,13.42,15.9,20.24,21.32,23.5,25.1,28.8,30.8,33.1]:
        im=render(round(t*30))
        frames.append(cv.resize(im,(560,315),interpolation=cv.INTER_AREA))
    cv.imwrite(str(W/'preview2.jpg'),np.vstack([np.hstack(frames[n:n+3]) for n in range(0,len(frames),3)]),[cv.IMWRITE_JPEG_QUALITY,94])
if __name__=='__main__':
    mixdown()
    if '--export' not in sys.argv:
        preview()
    else:
        path=D/'PGSD_3DS_Trailer_v2.mp4'
        args=['ffmpeg','-y','-loglevel','error','-f','rawvideo','-s','1920x1080','-r','30','-pix_fmt','bgr24','-i','pipe:0','-i',str(W/'game_mix.wav'),'-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-c:v','libx264','-preset','fast','-crf','16','-c:a','aac','-b:a','256k','-movflags','+faststart','-metadata','title=酒鬼女神的酒诡 | 3DS 非官方移植宣传片',str(path)]
        with subprocess.Popen(args,stdin=subprocess.PIPE) as enc:
            for i in range(1080):
                b=render(i)
                if i==990:cv.imwrite(str(D/'PGSD_3DS_Cover_v2.jpg'),b,[cv.IMWRITE_JPEG_QUALITY,97])
                enc.stdin.write(b.tobytes())
                if i%90==0:print(i,flush=True)
            enc.stdin.close()
            if enc.wait():raise RuntimeError('ffmpeg')
