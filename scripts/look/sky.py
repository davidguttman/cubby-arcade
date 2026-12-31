"""Draws the hub sky: dithered sunset, sun, clouds, hills and pines. Run through build.py."""
from pathlib import Path
from PIL import Image, ImageDraw
import math, random
B=[[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]]
def lerp(a,b,t): return tuple(a[i]+(b[i]-a[i])*t for i in range(3))
STOPS=[(0,(52,32,98)),(.4,(84,54,150)),(.75,(134,76,184)),(.9,(244,112,196)),(1,(255,190,170))]
def sky(t):
    for (p,c),(q,d) in zip(STOPS,STOPS[1:]):
        if t<=q: return lerp(c,d,(t-p)/(q-p))
    return STOPS[-1][1]
def make(W,H,hor,sun,out,seed,house,trees):
    random.seed(seed); im=Image.new('RGB',(W,H)); px=im.load(); hy=int(H*hor); N=22
    for y in range(H):
        for x in range(W):
            t=min(1,y/hy)*N; f=int(t); f+= (t-f)>(B[y%4][x%4]+.5)/16
            px[x,y]=tuple(int(v) for v in sky(min(1,f/N)))
    d=ImageDraw.Draw(im); sx,sy,r=int(W*sun[0]),int(H*sun[1]),int(H*sun[2])
    for y in range(-r,r+1):
        w=int(math.sqrt(r*r-y*y)); k=(y+r)/(2*r)
        if k>.55 and int((k-.55)*2*r)%7 < 1+int((k-.55)*7): continue
        d.line((sx-w,sy+y,sx+w,sy+y),fill=tuple(int(v) for v in lerp((255,250,150),(255,140,190),k)))
    for _ in range(26):
        x,y=random.randrange(W),random.randrange(int(H*.3)); px[x,y]=(255,240,255) if W<400 or (y>30 and x>270) else px[x,y]
    def cloud(cx,cy,s):
        for dx,dy,rr in [(-1.5,.2,.6),(-.6,-.2,.9),(.4,-.35,1),(1.4,.15,.7)]:
            d.ellipse((cx+dx*s-rr*s,cy+dy*s-rr*s*.7,cx+dx*s+rr*s,cy+dy*s+rr*s*.7),fill=(255,206,232))
        for dx,dy,rr in [(-1.4,.35,.5),(-.5,.1,.75),(.5,0,.8),(1.4,.35,.5)]:
            d.ellipse((cx+dx*s-rr*s,cy+dy*s-rr*s*.6,cx+dx*s+rr*s,cy+dy*s+rr*s*.6),fill=(255,234,246))
    for c in ([(W*.57,H*.2,H*.03),(W*.965,H*.3,H*.035)] if False else [(W*.09,H*.36,H*.035),(W*.9,H*.27,H*.04),(W*.2,H*.21,H*.018)]): cloud(*c)
    def ridge(base,amp,ph,col,hi):
        ys=[]
        for x in range(W):
            y=int(H*(base+amp*(math.sin(x/W*6+ph)+.5*math.sin(x/W*13+ph*2)))); ys.append(y)
            d.line((x,y,x,H),fill=col); px[x,min(y,H-1)]=hi
            if (x+y)%2: px[x,min(H-1,y+1)]=hi
        return ys
    src=Image.open(Path(__file__).with_name('pine.webp')).convert('RGBA')
    def pine(x,yb,h,dark,light):
        t=src.resize((max(4,int(h*.66)),h),Image.BOX); tp=t.load()
        for j in range(t.height):
            for i in range(t.width):
                rr,g,b,a=tp[i,j]
                if a>120:
                    X,Y=x-t.width//2+i,yb-h+j
                    if 0<=X<W and 0<=Y<H: px[X,Y]=light if rr+g+b>230 else dark
    ridge(hor-.07,.025,.4,(196,126,206),(255,184,220))
    a=ridge(hor,.03,2.1,(146,96,190),(222,150,220))
    for x in range(4,W,9):
        if random.random()<.75: pine(x+random.randrange(-3,4),a[min(W-1,x)]+3,random.randrange(int(H*.05),int(H*.085)),(104,66,156),(128,84,178))
    b=ridge(hor+.11,.028,4.2,(92,58,146),(150,100,196))
    if house:
        hx=int(W*house[0]); s=house[1]; hb=b[hx]+3
        O=(38,22,66)
        for k in range(s): d.line((hx-k-1,hb-2*s+k,hx+k+1,hb-2*s+k),fill=(255,110,199) if k>1 else O)
        d.rectangle((hx-s+2,hb-s,hx+s-2,hb),fill=(255,214,120)); d.rectangle((hx-s//2,hb-s+3,hx+s//2,hb-3),fill=O)
        for q in (-1,1): d.rectangle((hx+q*s//4-1,hb-s+5,hx+q*s//4,hb-s+6),fill=(95,251,241))
    for x,h in trees: pine(int(W*x),b[min(W-1,int(W*x))]+5,int(H*h),(44,26,78),(76,46,124))
    ridge(hor+.23,.02,1.2,(52,31,92),(100,64,156))
    im.quantize(64,method=Image.Quantize.MAXCOVERAGE,dither=Image.Dither.NONE).save(out,optimize=True)
STOPS=[(0,(72,46,136)),(.3,(112,66,176)),(.55,(196,92,196)),(.78,(255,128,196)),(1,(255,206,166))]
OUT=Path(__file__).with_name('out');OUT.mkdir(exist_ok=True)
TREES=[(.03,.36),(.12,.25),(.2,.17),(.8,.17),(.89,.27),(.97,.38)]
# 4:3 for the handheld, at half its 640x480; wide for desktops and televisions.
make(320,240,.74,(.5,.62,.24),OUT/'sky.png',3,None,TREES)
make(480,270,.74,(.5,.62,.24),OUT/'sky-wide.png',3,None,TREES)
