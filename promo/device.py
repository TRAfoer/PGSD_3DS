"""Illustrated clamshell, with a native 5:3 / 4:3 screen pair."""
from PIL import Image,ImageDraw,ImageFont
import numpy as np
def device():
    im=Image.new('RGBA',(1000,1120))
    g=ImageDraw.Draw(im)
    def rr(x,y,w,h,r,c,out=None,l=1):
        g.rounded_rectangle((x,y,x+w-1,y+h-1),r,fill=c,outline=out,width=l)
    def grad(x,y,w,h,r,stops):
        vals=np.array([[int(c[i:i+2],16) for i in (0,2,4)] for t,c in stops])
        col=np.stack([np.interp(np.linspace(0,1,h),[t for t,c in stops],v) for v in vals.T],1)
        pic=Image.fromarray(np.tile(col[:,None,:],(1,w,1)).astype('uint8'))
        m=Image.new('L',(w,h));ImageDraw.Draw(m).rounded_rectangle((0,0,w-1,h-1),r,fill=255)
        im.paste(pic,(x,y),m)
    def dot(x,y,r,c,out=None,l=1):g.ellipse((x-r,y-r,x+r,y+r),fill=c,outline=out,width=l)
    def label(x,y,s,sz=16,c='#edcfda'):
        g.text((x,y),s,fill=c,font=ImageFont.truetype('C:/Windows/Fonts/arialbd.ttf',sz),anchor='mm')
    edge=[(0,'ffcad5'),(.016,'eb406a'),(.06,'760d36'),(.45,'a20946'),(.83,'f0527f'),(.964,'8c103d'),(1,'370925')]
    grad(2,2,996,551,64,edge)
    grad(8,7,984,546,59,[(0,'443749'),(.02,'241f2c'),(.53,'0e0b15'),(.99,'221727'),(1,'4c334d')])
    rr(19,16,962,526,51,None,'#655068',2)
    rr(123,47,754,458,10,'#07040e','#583a50',2)
    for x in (67,933):
        for y in [56,490]:dot(x,y,10,'#17121e','#51434e',2)
        for i in range(7):
            for j in range(3):
                dot(x+13*(j-1),244+13*i+(j%2)*4,4,'#020105','#594251')
    dot(500,28,14,'#110b12','#70536a',2);dot(500,28,8,'#211f42','#000000',2);dot(497,24,2,'#caecff')
    dot(464,28,4,'#060308')
    rr(900,125,64,19,8,'#0d0a11','#453748')
    label(932,134,'3D',14,'#86fce8')
    rr(983,137,13,119,5,'#090510')
    rr(982,178,16,40,4,'#926278')
    grad(2,548,996,570,68,edge)
    grad(8,548,984,558,60,[(0,'993053'),(.03,'ca3864'),(.18,'7f1037'),(.65,'59092c'),(.98,'92183f'),(1,'e85679')])
    rr(16,553,968,541,47,None,'#fc7191',2)
    grad(191,582,618,470,17,[(0,'310b1a'),(1,'ac3f5f')])
    rr(196,587,608,460,15,'#100a11','#450923',2)
    for x,w in [(8,108),(120,760),(884,108)]:
        grad(x,529,w,48,12,[(0,'430822'),(.08,'c52652'),(.22,'f98aa5'),(.26,'ffadc3'),(.35,'e8547a'),(.76,'730b32'),(.93,'3b051d'),(1,'920f3c')])
    rr(928,541,32,6,3,'#fecc43')
    # Circle pad and d-pad
    dot(104,701,75,'#520c2b','#cb4868',3);dot(104,701,66,'#260c1b')
    grad(46,640,116,116,58,[(0,'ffe8e5'),(.38,'d7c4c7'),(1,'7e6578')])
    grad(54,649,100,100,50,[(0,'9d8a96'),(1,'eee0e2')])
    for i,co in [(4,'#cc4c6c'),(0,'#290b1a'),(-4,'#98173d')]:
        q=15+i
        rr(109-q,892-q-36,2*q,72+q*2,6,co)
        rr(109-q-36,892-q,72+q*2,2*q,6,co)
    for a,b in ((0,1),(0,-1),(1,0),(-1,0)):
        g.line((109+a*25,892+b*25,109+a*42,892+b*42),'#ff93aa',3)
    for x,y,s in [(902,719,'X'),(847,774,'Y'),(957,774,'A'),(902,829,'B')]:
        dot(x,y,33,'#b73758');dot(x,y-2,32,'#2a0315')
        grad(x-28,y-31,56,56,28,[(0,'ff94ad'),(.12,'df325b'),(.93,'7c1033'),(1,'bb3553')])
        label(x,y-3,s,27,'#fff1e9')
    for j,s in enumerate(['START','SELECT']):
        dot(857,938+j*45,15,'#240415','#e15175',2);dot(857,936+j*45,10,'#c22a4e')
        label(923,938+j*45,s,15)
    rr(451,1058,98,27,12,'#560a26','#e16886',2)
    g.polygon([(490,1071),(500,1064),(510,1071),(507,1071),(507,1077),(493,1077),(493,1071)],'#dec1c5')
    dot(161,1047,4,'#260819')
    rr(853,1096,18,6,3,'#6cfbff');rr(885,1096,18,6,3,'#ffce68')
    return im
