"""Find glyphs joined to wall hatching and match lines by sparse template voting."""
from vision import *

def extra(root,key,templates,found):
    mask=(read(root,key)[:3890,:4650]<105).astype('uint8')
    for _,x,y,m,s in found:
        if s>.83:mask[y-16:y+16,x-16:x+16]=0
    width,height={'E-201':(2655,2590),'E-202':(2350,2590),'E-203':(2655,1840),'E-204':(4360,3350),'E-211':(3220,2840)}.get(key,(4200,3780))
    mask[height:]=0
    mask[:,width:]=0
    if key.startswith('E-23'):mask[1750:2190]=0
    rng=np.random.default_rng(47)
    hits=[]
    yy,xx=np.nonzero(mask)
    for m,t in templates.items():
        inside=np.argwhere(ndi.minimum_filter(t,3))
        if len(inside)<10:inside=np.argwhere(t)
        points=inside[rng.choice(len(inside),10,replace=False)]
        dy,dx=points[0]-22
        y,x=yy.copy(),xx.copy()
        y-=dy;x-=dx
        valid=(x>325)&(x<4610)&(y>165)&(y<3850)
        x,y=x[valid],y[valid]
        for dy,dx in points[1:]-22:
            keep=mask[y+dy,x+dx]>0
            x,y=x[keep],y[keep]
        for a,b in zip(x.tolist(),y.tolist()):
            p=mask[b-22:b+22,a-22:a+22]
            ry,rx=np.where(t)
            p=p.copy()
            p[:ry.min()]=0
            p[ry.max()+1:]=0
            p[:,:rx.min()]=0
            p[:,rx.max()+1:]=0
            if p.sum()>1.7*t.sum():continue
            cov=(p*t).sum()/t.sum()
            if cov<.86:continue
            score=2*(p*t).sum()/(p.sum()+t.sum())
            if score>(.79 if m=="R1" else .86):hits.append([key,a,b,m,round(float(score),3)])
    out=[]
    for h in sorted(hits,key=lambda h:-h[4]):
        if all(max(abs(o[1]-h[1]),abs(o[2]-h[2]))>18 for o in out):
            out.append(h)
    return out

if __name__=='__main__':
    root=Path(sys.argv[1])
    templates=glyphs(root)
    hits=json.load(open('hits.json'))
    for k in sorted(set(h[0] for h in hits)):
        print(k,extra(root,k,templates,[h for h in hits if h[0]==k]),flush=True)
