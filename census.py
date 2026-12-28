"""Sheet registration and counting rules from the issued project drawings."""
from search import extra
from vision import *

def symbols(root):
    templates=glyphs(root)
    accepted=[]
    for path in sorted((root/'drawings').glob('E-2*.png')):
        key=path.name.split('_')[0]
        base=detect(root,key,templates)
        gray=read(root,key)
        hits=extra(root,key,templates,base)
        for k,x,y,m,s in base:
            patch=gray[y-15:y+15,x-15:x+15]<105
            if m=='F4' and .64<s<.83:
                # Fragmented annulus with a solid diameter, per E-001.
                n=ndi.label(patch,np.ones((3,3)))[1]
                if n>=6 and patch[13:17].sum(axis=1).max()>=20:
                    hits.append([k,x,y,'F5',s])
            if s>=.84:
                if m=='R7':
                    # Square enclosing a diamond differs from the scheduled circular insert.
                    core=patch[5:25,5:25]
                    if (core!=templates[m][12:32,12:32]).sum()>32:m='UNKNOWN'
                hits.append([k,x,y,m,s])
        accepted.extend(hits)
    return accepted

def equipment(root):
    im=np.array(Image.open(next((root/'drawings').glob('A-102*'))).crop((380,320,3220,2850)).convert('RGB'))
    for kind,color in [('CRAH',[233,242,239]),('PDU',[250,239,228]),('COLUMN',[181,185,191])]:
        mask=(im==np.array(color,dtype='uint8')).all(axis=2)
        for x,y,u,v in boxes(mask,9):
            if 50<u-x<165 and 43<v-y<160:
                yield kind,380+(x+u)//2,320+(y+v)//2

def register(k,x,y):
    # Origins and pitches measured from structural axes and tile lines.
    if k in ('E-201','E-202','E-203','E-204','E-211'):
        ox,oy,p={'E-201':(386,2590,94.49),'E-202':(-1920,2590,94.49),
                 'E-203':(386,4102,94.49),'E-204':(-4142,7882,188.98),
                 'E-211':(386,2844,62.99)}[k]
        return (x-ox)/p,(oy-y)/p
    low=y>2000
    if k=='E-231' or (k=='E-232' and not low and x<1500):
        col=(x-490)//1200
        index=(6 if k=='E-232' else 3*low+col)
        return (x-502-1200*col)/236.22,(1540+2050*low+1383.7*index-y)/236.22
    index=(1+(x>2050) if low else 0) if k=='E-232' else 3+2*low+(x>2050)
    bx=2034 if index==0 else 834+2100*(x>2050)
    return 40+(x-bx)/236.22,(1540+2050*low+1383.7*index-y)/236.22

if __name__=='__main__':
    r=Path(sys.argv[1])
    print(list(equipment(r)),flush=True)
    h=symbols(r)
    Path('symbols.json').write_text(json.dumps(h))
    for k in sorted(set(a[0] for a in h)):print(k,Counter(a[3] for a in h if a[0]==k))
