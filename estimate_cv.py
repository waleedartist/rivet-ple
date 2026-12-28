"""Development estimator for the issued sheet layout. No external data."""
from census import *
from decimal import Decimal
from collections import defaultdict
from delivery import tables,archive,validate,schema
import io,csv,re

def bay(x,y):
    return 'ABCD'[sum(y>v for v in (12.5,24.5,36.5))]+str(1+sum(x>v for v in (12.5,24.5,36.5)))

def wall(x,y):
    if (x<2.5 and y<13.4) or (y<2.5 and min(abs(x-u) for u in (2,16,29,43))<2.1):
        return 'DAMP'
    return min((abs(x-2.75),'RATED-2HR'),(min(x,45-x),'DRY-STUD'),
               (min(abs(y-.25),abs(39.75-y)),'DRY-MASONRY'))[1]

def align(root,hits):
    """Estimate sheet origins from pale copies. Never bill the copies."""
    templates=glyphs(root)
    matched=[]
    # Southwest sheet owns the reference coordinate frame. E-204 is 2x.
    pitch=94.49
    origins={'E-201':(386,2590)}
    for src,dst,rect,scale in [
        ('E-201','E-202',(2654,325,2865,2589),1),
        ('E-201','E-203',(386,156,2654,322),1),
        ('E-202','E-204',(386,156,2350,322),2)]:
        a,b,c,d=rect
        img=read(root,src)[b:d,a:c]
        gray=(img>115)&(img<209)
        samples=[]
        patches=np.lib.stride_tricks.sliding_window_view(gray,(32,32))
        marks=sorted({m for h,X,Y,m,s in hits if h==dst})
        ref=np.asarray([templates[m][6:38,6:38] for m in marks],'f').reshape(len(marks),-1)
        counts=ndi.uniform_filter(gray.astype('f'),32)*1024
        yy,xx=np.where((counts[16:-16,16:-16]>100)&(counts[16:-16,16:-16]<510))
        peaks=[]
        for start in range(0,len(xx),2048):
            y,x=yy[start:start+2048],xx[start:start+2048]
            z=patches[y,x].reshape(len(x),-1).astype('f')
            dice=2*(z@ref.T)/(z.sum(1)[:,None]+ref.sum(1))
            for q,t in zip(*np.where(dice>.84)):
                peaks.append((float(dice[q,t]),int(x[q])+16,int(y[q])+16,marks[t]))
        used=set()
        for score,i,j,m in sorted(peaks,reverse=True):
            px=(a+i-origins[src][0])/pitch
            py=(origins[src][1]-b-j)/pitch
            options=[]
            for h,X,Y,M,s in hits:
                if h==dst and M==m:
                    tx,ty=register(h,X,Y)
                    options.append(((px-tx)**2+(py-ty)**2,X,Y))
            if not options:continue
            dist,X,Y=min(options)
            if dist>.65**2 or (X,Y) in used:continue
            used.add((X,Y))
            samples.append((X-px*scale*pitch,Y+py*scale*pitch))
            matched.append((src,a+i,b+j,dst,X,Y,m))
        if len(samples)<2:raise ValueError((src,dst,samples))
        origins[dst]=tuple(float(z) for z in np.median(samples,axis=0))
    return origins,matched

def census(root,hits,schedule):
    origins,matches=align(root,hits)
    records=[]
    unknown=[]
    cloud=[]
    def add(k,m,x,y,condition=None):
        records.append((k,m,bay(x,y),condition or wall(x,y)))
    for k,u,v,m,s in hits:
        x,y=register(k,u,v)
        if k in origins:
            ox,oy=origins[k]
            p=188.98 if k=='E-204' else 94.49
            x,y=(u-ox)/p,(oy-v)/p
        if m=='UNKNOWN':
            unknown.append(f'{k} {bay(x,y)} ({u},{v}) square with diamond insert')
            continue
        if m=='R1' and k=='E-201' and 350<u<1240 and 1285<v<2590:
            cloud.append((y,x))
            continue
        row=schedule[m]
        mount=row['mounting']
        condition=('EMERGENCY' if row['branch']=='EMERGENCY' else
                   'IG' if 'ISOLATED GROUND' in row['description'] else
                   'ACCESS-FLOOR' if 'ACCESS FLOOR' in mount else
                   'CEILING' if mount in ('CEILING','IN SUPPLY DUCT') else None)
        add(k,m,x,y,condition)
    amendment=next((root/'addenda').glob('ADD-02*')).read_text()
    date=re.search(r'\d{4}-\d\d-\d\d',amendment)[0]
    assert date>'2026-07-27' and 'first and second' in amendment and 'quadraplex' in amendment
    for y,x in sorted(cloud)[:2]:add('E-201','R2',x,y)
    equipment_list=list(equipment(root))
    # Reassign cooling outlet locations only. Use A-101 plan fields and independent M-101 check.
    from scipy.optimize import linear_sum_assignment
    from scipy.spatial.distance import cdist
    def positions(sheet,ox,oy,pitch):
        rect=(ox,round(oy-35*pitch),round(ox+45*pitch),oy)
        with Image.open(next((root/'drawings').glob(sheet+'*.png'))) as image:
            rgb=np.asarray(image.crop(rect).convert('RGB'))
        mask=(rgb==np.array([207,227,220],dtype='uint8')).all(axis=2)
        return [((x+u)/2/pitch,(rgb.shape[0]-(y+v)/2)/pitch) for x,y,u,v in boxes(mask,11) if u-x>30 and v-y>30]
    planned=positions('A-101',943,2419,47.24)
    checked=positions('M-101',573,2668,62.99)
    assert len(planned)==len(checked)==sum(kind=='CRAH' for kind,u,v in equipment_list)>0
    cost=cdist(planned,checked)
    assert cost[linear_sum_assignment(cost)].max()<0.1
    for x,y in planned:
        k='E-20'+str(1+int(x>24)+2*int(y>24))
        add(k,'R5',x,y,'DRY-STUD')
    for kind,u,v in equipment_list:
        x,y=register('E-211',u,v)
        k='E-20'+str(1+(x>24)+(y>24)*2)
        if kind=='PDU':add(k,'R7',x,y,'ACCESS-FLOOR')
    axes=sorted({register('E-211',u,v)[0] for kind,u,v in equipment_list if kind=='COLUMN'})
    for a,b in zip([0]+axes,axes+[45]):
        for y in (0,40):add('E-211','F1',(a+b)/2,y,'DRY-MASONRY')
    # A-102 door schedule transcribed as wall, egress flag and tile coordinates.
    doors=[('P-R1',True,2.75,6),('P-R1',True,2.75,38),('P-R1',False,39,22),
           ('W-W',True,0,8.5),('W-E',True,45,22)]
    for partition,exit_door,x,y in doors:
        if exit_door:add('E-211','F1',x,y,'RATED-2HR' if partition=='P-R1' else 'DRY-STUD')
    return Counter(records),unknown,len(cloud),Counter(k for k,u,v in equipment_list)

def parts(m,c):
    box='BOX-4SQ-15'
    pad=['ACC-FIRESTOP-PAD'] if c=='RATED-2HR' else []
    if m=='D1':return ['INS-DUCT-DET']
    if m=='R7':return ['BOX-FLOOR-2G']
    if m=='J1':return [box,'CVR-4SQ-BLANK']+pad
    if m=='P1':return ['BOX-PULL-12']+pad
    if m.startswith('F'):
        return [box,{'F1':'APP-STROBE-120','F2':'APP-HS-24','F3':'APP-PULL',
                     'F4':'DET-PHOTO','F5':'DET-PHOTO-UF'}[m]]+pad
    device='DEV-GFCI-20' if m in ('R3','R5') or c=='DAMP' else 'DEV-DUP-20'
    if c=='IG':device='DEV-IG-20'
    qty=2 if m=='R2' else 1
    housing=['BOX-MAS-4KO'] if c=='DRY-MASONRY' else [box,'RING-1G-58']
    return housing+[device]*qty+pad+(['ACC-IG-CONDUCTOR'] if c=='IG' else [])

def build(root,hits):
    docs={str(p.relative_to(root)):p.read_text() for p in root.rglob('*.md') if 'output' not in p.parts}
    specs=schema(docs['task.md'],docs)
    schedule={r['type_mark']:r for r in tables(next(v for k,v in docs.items() if 'E-002' in k)) if 'type_mark' in r}
    loc,unknown,removed,eq=census(root,hits,schedule)
    pairs=Counter()
    total=Counter()
    sheets=defaultdict(Counter)
    for (k,m,b,c),n in loc.items():
        pairs[m,c]+=n
        total[m]+=n
        sheets[m][k]+=n
    price={}
    for line in next(v for k,v in docs.items() if 'price_list' in k).splitlines():
        if line.startswith('| `'):
            code,desc,unit,carton,*bands=[v.strip(' `') for v in line.strip('|').split('|')]
            price[code]=(desc,unit,int(carton),[(int(re.match(r'\d+',band)[0]),Decimal(rate)) for band,rate in zip(bands[::2],bands[1::2])])
    notes=['# Preliminary device estimate','Review required before purchase. C1-C9 of the takeoff criteria govern.',
           'C1/C7. Count dark scheduled symbols once. Exclude pale reference copies across match lines. Count enlargements independently of empty parent areas.',
           'C2/C3/C4. E-001 templates and E-002 schedule order. Fragmented detector circles interpreted as F5. Unresolved, excluded from totals: '+ '; '.join(unknown),
           f'C6. ADD-02 dated 2026-08-07 supersedes E-201 revision 2 dated 2026-07-27. Removed {removed} R1 inside the cloud and added R2 at the two southernmost deletions.',
           f'C5. A-102 geometry census {dict(eq)}. Note 1 per north and south bay including end bays, note 4 per egress door on E-211. Notes 2 and 3 per CRAH and PDU on corresponding quadrants. Locate cooling outlets by A-101, checked one-to-one against M-101 within 0.1 tile. A-102 confirms quantity only. Confirm discrepancy with A-601 in-row schedule. Unspecified note walls default to DRY-STUD.',
           'C8/C9. E-002 mounting and branch take precedence. A-102 scaled wall and damp boundaries are approximate. Door construction follows schedule. Verify wall split, firestop separation of 300 mm, voltage and fit before release.',
           '26 05 33 sections 2.2–2.8 for boxes, 26 20 00 sections 2.1–2.5 for devices, 07 84 00 for pads, 28 31 76 sections 1.3 and 2 for alarm and duct installation. Quad assumed two duplex units. Confirm two-gang hardware and damp box listing. Extra-duty gasketed while-in-use hood and wet listed gasketed plates required, absent from price list and excluded.',
           '## Sources and mounting heights to centre']
    for m in schedule:notes.append(f"- {m} {schedule[m]['mounting_height']} | {dict(sheets[m])} | {total[m]}")
    need=Counter()
    allocations=[]
    notes.append('## Provisional assemblies by condition')
    for (m,c),n in sorted(pairs.items()):
        items=parts(m,c)
        notes.append(f"- {m} {c} x {n} | "+', '.join(items))
        for item,num in Counter(items).items():
            need[item]+=n*num
            allocations.append((item,m,c,n*num))
    purchases=[]
    for item,n in need.items():
        carton=price[item][2]
        order=((105*n+100*carton-1)//(100*carton))*carton
        purchases.append((item,'(PURCHASE)','(STOCK)',order))
    bill=[]
    basket=Decimal(0)
    for item,m,c,n in allocations+purchases:
        desc,unit,carton,bands=price[item]
        rate=[r for low,r in bands if need[item]>=low][-1]
        if m!='(PURCHASE)':basket+=rate*n
        bill.append([item,desc,m,c,n,unit,rate,rate*n])
    notes.append(f'Criteria section 4. Required volume selects each price band. Buy 105% rounded up to cartons. Attribution rows only. Provisional basket total USD {basket:.2f}.')
    register=[]
    for row in tables(next(v for k,v in docs.items() if k.startswith('criteria/'))):
        if 'requirement' not in row:continue
        ident=row['id']
        value,how={
          'E-01':(sum(total.values()),'See provisional takeoff and C1-C9. Exactness pending.'),
          'E-04b':('; '.join(unknown),'Excluded from takeoff'),
          'E-07':(removed,'Cloud deletions under ADD-02, two replacements'),
          'E-09':(len(loc),'Aggregated by sheet, mark, grid and condition'),
          'E-10':(len(pairs),'Shared pair counts feed the bill'),
          'E-15':('E-002','Mounting heights in basis'),
          'E-16':(need['ACC-IG-CONDUCTOR'],'One per IG device'),
          'E-17':(total['R6'],'Separate outlet boxes'),
          'E-18':('5%','Spare added before carton rounding'),
          'E-19':('Whole cartons','Ceiling division per item'),
          'E-20':('Required quantity','Apply same band to both row kinds'),
          'E-21':(basket,'Attribution sum only')
        }.get(ident,('Pending verification',row['requirement']))
        register.append([ident,row['source'],ident,value,how])
    rows={'takeoff.csv':[[m,v['description'],total[m]] for m,v in schedule.items()],
          'locations.csv':[[*key,n] for key,n in sorted(loc.items())],'bom.csv':bill,'register.csv':register}
    files={'basis.md':'\n\n'.join(notes)}
    for name,values in rows.items():
        buf=io.StringIO()
        csv.writer(buf).writerows([specs[name]]+values)
        files[name]=buf.getvalue()
    raw=archive(files)
    assert not validate(raw,specs)
    print('Raster',len(hits),'unknown',unknown,'removed',removed,'estimate',total,'basket',basket,flush=True)
    return raw

if __name__=='__main__':
    root=Path(sys.argv[1])
    hits=symbols(root) if len(sys.argv)==3 else json.loads(Path(sys.argv[3]).read_text())
    Path(sys.argv[2]).write_bytes(build(root,hits))
