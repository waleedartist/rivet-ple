"""Parametric two-bank campus planner. Standard library only, guest-side."""
import json, math, re, sys, uuid
from pathlib import Path
from itertools import combinations,product
from math import ceil,hypot,log10,dist
root=Path(sys.argv[1])
pref=sys.argv[2]
view=json.loads((root/'agent_view.json').read_text())
site=view['site']
brief=view['brief_document']
program=view['program']
def value(pattern):
    return float(re.search(pattern,brief,re.I)[1])
setback=value(r'set back not less than ([\d.]+) m')
height=value(r'No structure shall exceed ([\d.]+) m')
separate=value(r'standby generation; fuel storage\): ([\d.]+) m')
access=value(r'hazardous-use structures: within ([\d.]+) m')
storm=value(r'surface area of not less than ([\d.]+) percent')/100
cover=value(r'not exceed ([\d.]+) percent of the gross')/100
noise=value(r'not exceed ([\d.]+) dB')
cap=[value(r'Phase 1 roadway length.*?shall not exceed (\d+)'),value(r'roadway length in metres, shall not exceed (\d+)')]
X,Y=map(max,zip(*site['parcel']))
west,east=sorted(site['exclusions'],key=lambda a:min(a['polygon']))
west_edge=max(x for x,y in west['polygon'])+west['buffer_m']
east_edge=min(x for x,y in east['polygon'])-east['buffer_m']
ridge=lambda a:max(y for x,y in a['polygon'])+a['buffer_m']
north=Y-setback-1
eastlot=X-setback-1
poi=site['utility_entries'][0]['point']
halls=sorted((b for b in program if b['type']=='data_hall'),key=lambda b:b['phase'])
a,b=[r['id'] for r in halls]
sub,gen,ct,berm,ret=[next(r['id'] for r in program if r['type']==kind) for kind in ('substation','generator_yard','cooling_plant','berm','stormwater_retention')]
P={r['id']:r for r in program}
def area(i):return P[i]['min_area_m2']
def gap(r,s):return hypot(max(0,r[0]-s[2],s[0]-r[2]),max(0,r[1]-s[3],s[1]-r[3]))
def size(r):return (r[2]-r[0])*(r[3]-r[1])
def point(r):return ((r[0]+r[2])/2,(r[1]+r[3])/2,max(r[4],2))
def blocked(src,dst,r):
    lo,hi=0.,1.
    for j in range(2):
        d=dst[j]-src[j]
        if abs(d)<1e-9:
            if not r[j]<src[j]<r[j+2]:return False
        else:
            v=sorted((r[k]-src[j])/d for k in (j,j+2))
            lo=max(lo,v[0]);hi=min(hi,v[1])
    return hi>lo and min(src[2]+t*(dst[2]-src[2]) for t in (lo,hi))<r[4]
def sound(rects):
    levels=[]
    for receptor in site['receptors']:
        receiver=(*receptor['point'],1.5)
        energy=0
        for i,r in rects.items():
            if 'sound_power_db' not in P[i]:continue
            s=point(r)
            def shield(d):
                return any(blocked(s,d,z) for j,z in rects.items() if j not in (i,ret))
            if i==gen and not shield((*receiver[:2],1.7)):return [999]
            db=P[i]['sound_power_db']-20*log10(dist(s,receiver))-11-10*shield(receiver)
            energy+=10**(db/10)
        levels.append(10*log10(energy))
    return levels
def length(g):return sum(map(dist,g,g[1:]))
def candidate(x,dh,shift,turn):
    road_width=7
    y=ridge(east)+2
    cross=y+29
    hallbase=north-dh
    if hallbase<ridge(west)+7:return
    r={}
    for id,right in [(a,x-9),(b,None)]:
        if right is None:right=r[a][0]-5
        width=ceil(area(id)/dh)+1
        r[id]=(right-width,hallbase,right,north,9.)
    width=ceil(area(sub)/19)+shift
    left=east_edge+11
    r[sub]=(left,y,left+width,y+19,10.)
    gy=north-24
    r[gen]=(eastlot-ceil(area(gen)/24)-1,gy,eastlot,north,4.)
    cx=left+12
    r[ct]=(cx,cross+8,cx+ceil(area(ct)/29)+1,cross+37,5.)
    r[berm]=(left-4,cross+5,left+4,north-2,9.)
    spine=r[gen][0]-turn
    if spine<r[ct][2]+5:return
    spur=hallbase-7
    reach=r[b][2]+3
    if spur<ridge(west)+road_width/2:return
    road=[[x,0],[x,spur],[x,cross],[spine,cross],[spine,gy+3]]
    extra=[[x,spur],[reach,spur]]
    if not all(gap(r[gen],r[i])>=separate for i in [sub,ct,a,b]):return
    roofs=sum(size(z) for i,z in r.items() if i!=berm)
    if roofs>cover*X*Y:return
    # Reserve extra area for junctions, berm and conservative area rounding.
    required=storm*(roofs+size(r[berm])+road_width*(length(road)+length(extra)+4*road_width))
    rw=ceil(required*1.2/36)
    r[ret]=(setback,22,setback+rw,58,0.)
    if r[ret][2]>x-12:return
    for i,z in r.items():
        pad=0 if i in (ret,berm) else setback
        if min(z[0],z[1],X-z[2],Y-z[3])<pad or z[4]>height or size(z)<area(i):return
        if 'aspect_max' in P[i] and max(z[2]-z[0],z[3]-z[1])**2>size(z)*P[i]['aspect_max']:return
        if i in (a,b) and size(z)*2<P[i]['min_gfa_m2']:return
    if any(gap(i,j)<=0 for i,j in combinations(r.values(),2)):return
    bus=[left-1,y+16]
    nets=[];edges=[]
    def line(key,kind,geom,phase=1,ends=None):
        if min(map(dist,geom,geom[1:]))<.5:raise ValueError('short segment')
        nets.append(dict(id=key,type=kind,geom=geom,phase=phase,width_m=road_width if kind=='road' else 0.))
        if ends:edges.append(dict(u=ends[0],v=ends[1],via=key,type='utility_feed' if ends[1]==sub else 'power_feed'))
    line('Access','road',road)
    line('Extension','road',extra,2)
    line('Service','mv_power',[poi,[left+width+2,y+23],[left-1,y+23],bus],1,('UTILITY',sub))
    line('Feeder1','mv_power',[bus,[r[a][2]+1,hallbase+2]],1,(sub,a))
    line('Feeder2','mv_power',[bus,[r[b][2]-2,hallbase-2]],2,(sub,b))
    metrics=[]
    for phase in (1,2):
        current={i:z for i,z in r.items() if P[i]['phase']<=phase}
        streets=[(min(u[0],v[0]),min(u[1],v[1]),max(u[0],v[0]),max(u[1],v[1])) for n in nets if n['type']=='road' and n['phase']<=phase for u,v in zip(n['geom'],n['geom'][1:])]
        if any(min(gap(z,st) for st in streets)<road_width/2+.1 for z in current.values()):return
        if any(min(gap(current[i],st) for st in streets)>access-1 for i in current if i not in (berm,ret)):return
        db=sound(current)
        cost=sum(view['objective']['weights']['road_length' if n['type']=='road' else 'mv_cable_length']*length(n['geom']) for n in nets if n['phase']<=phase)
        if cost>cap[phase-1] or max(db)>noise-.5:return
        metrics.append((cost,db))
    return r,dict(networks=nets,graph=dict(nodes=list(r)+['UTILITY','GATE'],edges=edges)),metrics
def search():
    viable=[]
    for args in product(range(ceil(west_edge+8),int(east_edge-7)),range(ceil(math.sqrt(area(a)/P[a]['aspect_max'])),int(north-ridge(west))),range(1,17,3),range(7,int(access),3)):
        c=candidate(*args)
        if c:viable.append(c)
    print('Feasible screens',len(viable))
    def key(c):
        score,db=c[2][-1]
        return score+(max(db) if pref=='noise' else 0),max(db)
    return min(viable,key=key)
def guid():
    alphabet='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$'
    number=uuid.uuid4().int
    return "'"+''.join(alphabet[(number>>(6*i))&63] for i in reversed(range(22)))+"'"
def write(rects,networks):
    target=root/'submission/model.ifc'
    template=target.read_text()
    assert '#11=IFCSITE(' in template and '#10=IFCGEOMETRICREPRESENTATIONCONTEXT' in template
    rows=[template.split('#15=')[0].strip()]
    text=json.dumps(networks,separators=(',',':')).replace("'","''")
    rows.append("#15=IFCPROPERTYSINGLEVALUE('json',$,IFCTEXT('"+text+"'),$);")
    def add(kind,args):
        ref='#'+str(len(rows)+14)
        rows.append(ref+'=IFC'+kind+'('+args+');')
        return ref
    def aggregate(parent,children):
        add('RELAGGREGATES',guid()+',$,$,$,'+parent+',('+','.join(children)+')')
    buildings=[]
    for name,(x,y,X,Y,h) in rects.items():
        vs=[add('CARTESIANPOINT',f'({float(i)},{float(j)})') for i,j in ((x,y),(X,y),(X,Y),(x,Y))]
        line=add('POLYLINE','('+','.join(vs+[vs[0]])+')')
        profile=add('ARBITRARYCLOSEDPROFILEDEF','.AREA.,$,'+line)
        pos='#9'
        if not h:
            origin=add('CARTESIANPOINT','(0.,0.,-0.3)')
            pos=add('AXIS2PLACEMENT3D',origin+',#7,#8')
        solid=add('EXTRUDEDAREASOLID',f'{profile},{pos},#7,{h or 0.3}')
        rep=add('SHAPEREPRESENTATION',f"#10,'Body','SweptSolid',({solid})")
        shape=add('PRODUCTDEFINITIONSHAPE',f'$,$,({rep})')
        item=add('BUILDING',f"{guid()},$,'{name}',$,$,$,{shape},$,.ELEMENT.,$,$,$")
        buildings.append(item)
        props={'LayoutId':f"IFCTEXT('{name}')",'LayoutType':"IFCTEXT('%s')"%P[name]['type'],'Phase':'IFCINTEGER(%d)'%P[name]['phase'],'HeightM':f'IFCREAL({h})'}
        if 'min_gfa_m2' in P[name]:
            levels=ceil(P[name]['min_gfa_m2']/size(rects[name]))
            assert 3.2<=h/levels<=5.5
            aggregate(item,[add('BUILDINGSTOREY',f"{guid()},$,'{name}_L{i+1}',$,$,$,$,$,.ELEMENT.,{h*i/levels}") for i in range(levels)])
            props['GrossFloorAreaM2']=f'IFCREAL({float(levels*size(rects[name]))})'
        links=[add('PROPERTYSINGLEVALUE',f"'{k}',$,{v},$") for k,v in props.items()]
        ps=add('PROPERTYSET',f"{guid()},$,'DCD_Layout',$,("+','.join(links)+')')
        add('RELDEFINESBYPROPERTIES',f'{guid()},$,$,$,({item}),{ps}')
    aggregate('#11',buildings)
    temp=target.with_suffix('.tmp')
    temp.write_text('\n'.join(rows+['ENDSEC;','END-ISO-10303-21;','']))
    temp.replace(target)
if __name__=='__main__':
    r,n,m=search()
    print(r,m)
    write(r,n)
