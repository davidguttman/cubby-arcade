"""Cubby Arcade logo, master. One square = one pixel. Shapes were resampled from the approved image-gen logo and then evened out: every corner steps by 2, outlines are 2 thick, repeated letters are identical."""
from PIL import Image, ImageDraw
import numpy as np
from scipy import ndimage as nd
from pathlib import Path
O=Path(__file__).parent
C=dict(k='#1a0d2e',y='#ffd92e',c='#5ffbf1',p='#ff6ec7',h='#f5359f',v='#6a35c9')
rgb=lambda c:tuple(int(C[c][i:i+2],16) for i in(1,3,5))+(255,)
def L(w,h,tl=0,tr=0,bl=0,br=0,holes=()):
    m=np.ones((h,w),bool)
    for s,row,left in((tl,0,1),(tr,0,0),(bl,1,1),(br,1,0)):   # s steps of 2, each 2 rows tall
        for i in range(s):
            n=2*(s-i);r=slice(2*i,2*i+2) if not row else slice(h-2*i-2,h-2*i);m[r,slice(0,n) if left else slice(w-n,w)]=0
    for x,y,a,b in holes: m[y:y+b,x:x+a]=0
    return m
BIG=dict(C=L(20,24,2,2,2,2,[(8,6,4,12),(12,9,8,6)]),U=L(20,24,0,0,2,2,[(8,0,4,16)]),
 B=L(18,24,0,2,0,2,[(7,5,4,4),(7,15,4,4),(16,9,2,6),(14,11,2,2)]),
 Y=L(20,24,0,0,0,0,[(8,0,4,6),(9,6,2,2),(0,8,2,16),(18,8,2,16),(2,10,2,14),(16,10,2,14),(4,12,2,12),(14,12,2,12)]))
SM=dict(A=L(18,21,2,2,0,0,[(7,6,4,4),(6,16,6,5)]),R=L(16,21,0,2,0,0,[(6,6,4,4),(14,10,2,6),(12,11,2,3),(6,16,2,5),(8,18,2,3)]),
 C=L(14,21,2,1,2,1,[(6,6,3,9),(9,8,5,5)]),D=L(16,21,0,2,0,2,[(6,6,2,9),(8,8,2,5)]),E=L(14,21,0,0,0,0,[(6,6,8,2),(6,13,8,2),(12,8,2,5)]))
def line(t,F,gap): 
    ms=[F[c] for c in t];w=sum(m.shape[1] for m in ms)+gap*(len(ms)-1);o=np.zeros((ms[0].shape[0],w),bool);x=0
    for m in ms:o[:,x:x+m.shape[1]]=m;x+=m.shape[1]+gap
    return o
grow=lambda m,n:nd.binary_dilation(m,np.ones((2*n+1,)*2))
class Cv:
    def __init__(s,w,h): s.a=np.zeros((h,w,4),np.uint8)
    def put(s,m,x,y,c): h,w=m.shape;s.a[y:y+h,x:x+w][m]=rgb(c)
    def box(s,x,y,w,h,c): s.a[y:y+h,x:x+w]=rgb(c)
    def im(s): i=Image.fromarray(s.a);return i.crop(i.getbbox())
def console(face=('sharp','big')):
    c=Cv(56,65);full=np.zeros((65,56),bool)
    lid=L(48,36,2,2,1,1);lid[32:34,[0,1,46,47]]=0;base=L(52,23,1,1,2,2)
    full[2:38,4:52]=lid;full[40:63,2:54]|=base
    c.put(grow(full,2),0,0,'k');c.put(full,0,0,'y')
    c.put(L(38,25,1,1,1,1),9,8,'k');c.put(L(34,21,1,1,1,1),11,10,'c')
    f=lambda x,y,w,h,col='k':c.box(11+x,10+y,w,h,col)
    # The face: image-gen face g3, evened out so the wink mirrors top to bottom and both sides balance.
    def art(x,y,rows,col='k'):
        for j,r in enumerate(rows):
            for i,q in enumerate(r):
                if q!='.': f(x+i,y+j,1,1,col)
    W={'soft':['...###','.#####','####..','###...','####..','.#####','...###'],
       'sharp':['....##','..####','####..','##....','####..','..####','....##'],
       'wide':['.....##','...####','.####..','###....','.####..','...####','.....##']}[face[0]]
    art(6,4,['####']*7 if face[2:]==('slim',) else ['#####']*7);art(24 if len(W[0])<7 else 23,4,W)
    if face[1]=='big': art(12,13,['##......##','###....###','.########.','..######..'])
    else: art(13,13,['##....##','########','.######.'])
    for x in(3,27): art(x,13,['####']*3,'p')
    d=np.zeros((16,16),bool);d[1:15,6:10]=1;d[6:10,1:15]=1;c.put(nd.binary_dilation(d,np.ones((3,3))),7,43,'k');c.put(d,7,43,'v')
    b=np.zeros((17,17),bool);dot=np.ones((5,5),bool);dot[[0,0,4,4],[0,4,0,4]]=0
    for x,y in((6,1),(6,11),(1,6),(11,6)): b[y:y+5,x:x+5]=dot
    c.put(nd.binary_dilation(b,np.ones((3,3))),32,43,'k');c.put(b,32,43,'h');c.box(39,50,3,3,'y');return c.im()
def words():
    A,B=line('CUBBY',BIG,4),line('ARCADE',SM,3);W=max(A.shape[1],B.shape[1])+4;c=Cv(W,53);a=np.zeros((53,W),bool);b=a.copy()
    xa,xb=(W-A.shape[1])//2,(W-B.shape[1])//2;a[2:26,xa:xa+A.shape[1]]=A;b[30:51,xb:xb+B.shape[1]]=B
    k=grow(a|b,2);k=nd.binary_fill_holes(nd.binary_closing(np.pad(k,6),np.ones((5,5)))[6:-6,6:-6]|k)
    c.put(k,0,0,'k');c.put(a,0,0,'c');c.put(b,0,0,'p');return c.im()
def join(a,b,lay,gap):
    if lay=='top': o=Image.new('RGBA',(max(a.width,b.width),a.height+b.height+gap));o.alpha_composite(a,((o.width-a.width)//2,0));o.alpha_composite(b,((o.width-b.width)//2,a.height+gap))
    else: o=Image.new('RGBA',(a.width+b.width+gap,max(a.height,b.height)));o.alpha_composite(a,(0,(o.height-a.height)//2));o.alpha_composite(b,(a.width+gap,(o.height-b.height)//2))
    return o
def svg(im,path):
    a=np.asarray(im);out=[]
    for name,hexc in C.items():
        m=(a[...,3]>0)&(a[...,:3]==np.array(rgb(name)[:3])).all(2);d='';bars={}
        for y in range(m.shape[0]):
            x=0
            while x<m.shape[1]:
                if m[y,x]:
                    w=1
                    while x+w<m.shape[1] and m[y,x+w]:w+=1
                    s=bars.setdefault((x,w),[]);s[-1:]=[[s[-1][0],y+1]] if s and s[-1][1]==y else s[-1:]+[[y,y+1]];x+=w
                else:x+=1
        d=''.join(f'M{x} {p}h{w}v{q-p}h-{w}z' for (x,w),s in bars.items() for p,q in s)
        if d: out.append(f'<path fill="{hexc}" d="{d}"/>')
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {im.width} {im.height}" shape-rendering="crispEdges">{"".join(out)}</svg>\n')
up=lambda i,k:i.resize((i.width*k,i.height*k),0)
if __name__=='__main__':
    c,w=console(),words()
    for n,i in {'logo-stacked':join(c,w,'top',2),'logo-wide':join(c,w,'left',5),'cubby':c,'wordmark':w}.items(): i.save(O/f'{n}.png')
