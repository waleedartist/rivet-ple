"""Raster legend matching, sheet coordinates in pixels at original resolution."""
import numpy as np
from scipy import ndimage as ndi
from PIL import Image
from pathlib import Path
from collections import Counter
import sys,json

def read(root,key):
    with Image.open(next((root/'drawings').glob(key+'_*.png'))) as im:
        assert im.size==(6800,4400)
        return np.asarray(im.convert('L'))

def boxes(mask,gap=7):
    expanded=ndi.maximum_filter(mask,size=gap)
    labels,n=ndi.label(expanded)
    for y,x in ndi.find_objects(labels):
        yield x.start,y.start,x.stop,y.stop

def glyphs(root):
    legend=read(root,'E-001')<105
    schedule=next((root/'drawings').glob('E-002*.md')).read_text()
    marks=[line.split('|')[1].strip() for line in schedule.splitlines() if line.startswith('| ')][1:]
    crops=[]
    for x,y,u,v in boxes(legend[425:2060,460:530]):
        cx,cy=460+(x+u)//2,425+(y+v)//2
        crops.append(legend[cy-22:cy+22,cx-22:cx+22])
    assert len(marks)==len(crops)
    return dict(zip(marks,crops))

def classify(patch,templates):
    # Allow translation to account for antialiasing and subpixel placement.
    patches=np.lib.stride_tricks.sliding_window_view(patch,(44,44)).reshape(-1,1936).astype('f')
    counts=patches.sum(axis=1)
    ref=np.array(list(templates.values()),'f').reshape(len(templates),-1)
    dice=2*(ref@patches.T)/(ref.sum(axis=1)[:,None]+counts)
    best=dice.max(axis=1)
    i=best.argmax()
    return list(templates)[i],round(float(best[i]),3)

def detect(root,key,templates):
    gray=read(root,key)
    regions=[]
    for x,y,u,v in boxes(gray[:3890,:4650]<105):
        if not (24<=u-x<=51 and 19<=v-y<=51 and x>320 and y>150):continue
        cx,cy=(x+u)//2,(y+v)//2
        patch=gray[cy-25:cy+25,cx-25:cx+25]<105
        if patch.sum()<115:continue
        mark,score=classify(patch,templates)
        regions.append([key,cx,cy,mark,score])
    return regions

def scan(root):
    templates=glyphs(root)
    out=[]
    for path in sorted((root/'drawings').glob('E-2*.png')):
        key=path.name.split('_')[0]
        hits=detect(root,key,templates)
        print(key,Counter(m for _,x,y,m,s in hits if s>=.84),len(hits),flush=True)
        out+=hits
    return out

if __name__=='__main__':
    Path('hits.json').write_text(json.dumps(scan(Path(sys.argv[1]))))
