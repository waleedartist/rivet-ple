"""Task-specific data tools for a local materials acceptance trial."""
import re,sys,json
from engineering_checks import required_count,compare,quantity,correspondence
from pathlib import Path
from decimal import Decimal as D
from pypdf import PdfReader
from openpyxl import load_workbook

def capture(pattern,text):
    m=re.search(pattern,text,re.I)
    if not m:raise ValueError(pattern)
    return m[1]
def one(pattern):
    f,=root.rglob(pattern)
    return f
def pdf(pattern):
    return ' '.join(' '.join(p.extract_text().split()) for p in PdfReader(one(pattern)).pages)
def sheet(pattern,name):
    return list(load_workbook(one(pattern),data_only=True)[name].values)
def specification():
    s=pdf('Spec_312000*pdf')
    lab=pdf('Proctor_D1557*')
    assert 'ASTM D1557 Method C for the placed material' in s and 'ASTM D1557, Method C' in lab
    assert 'not fewer than three tests per lift' in s and 'shall be reworked' in s
    return dict(minimum=capture(r'not less than (\d+)%',s),minus=capture(r'within −(\d+)%',s),
        plus=capture(r'to \+(\d+)%',s),coverage=int(capture(r'one test per ([\d,]+) sf',s).replace(',','')),
        floor=3,source=capture(r'Borrow Source (.*?) —',lab),maximum=capture(r'maximum dry density of ([\d.]+) pcf',lab),
        optimum=capture(r'optimum moisture content of ([\d.]+)\s*%',lab),maximum_lift=capture(r'not exceeding (\d+) inches loose',s))
def field():
    s=pdf('Field_Density*')
    rows=re.findall(r'(FD-\d+) ([\d.]+) Block A, Grid (\w-\d+), .*?Lift (\d+) ([\d.]+) ([\d.]+) ([\d.]+) (PASS|FAIL)',s)
    assert rows and len(rows)==len(set(x[0] for x in rows))
    assert 'direct transmission' in s and 'within manufacturer tolerance' in s
    return dict(rows=rows,method=capture(r'Reference Method ASTM (D\d+ Method \w)',s),
                original_max=capture(r'γd,max ([\d.]+) pcf',s),original_opt=capture(r'wopt ([\d.]+)%',s),
                tested=capture(r'Date Tested: (\S+)',s),issued=capture(r'Date Issued: (\S+)',s))
def placement():
    pattern='Fill_Placement*BlockA*'
    cover=dict(sheet(pattern,'Cover'))
    source=cover['Borrow source']
    ref=capture(r'(RFI \d+)',source)
    rfi,=[row for row in sheet('RFI_Log*','Log') if row[0]==ref]
    lift,=[row for row in sheet(pattern,'Daily Placement Log') if 'FD-' in str(row[11])]
    return dict(stock=source.split(' - ')[0],rfi=ref,condition=rfi[5],area=lift[5],lift=lift[0],
                date=lift[1],el=lift[2],loose=lift[3],passes=lift[8],count=int(capture(r'\((\d+) tests',lift[11])),
                logged=cover['Governing Proctor reference'])
def decision(v):
    s,f,p=v['specification'],v['field'],v['placement']
    mx,opt=D(s['maximum']),D(s['optimum'])
    threshold=mx*D(s['minimum'])/100
    low,high=opt-D(s['minus']),opt+D(s['plus'])
    required=required_count(p['area'],s['coverage'],s['floor'])
    assert f['tested']==p['date'] and p['count']==len(f['rows'])
    assert str(mx) in p['logged'] and str(opt) in p['logged']
    rows=[]
    for test,el,grid,lift,dry,water,pct,stamp in f['rows']:
        assert int(lift)==p['lift'] and D(el)==D(str(p['el']))
        density=D(dry);moist=D(water)
        assert abs(density*100/D(f['original_max'])-D(pct))<=D('.051')
        rows.append(dict(test=test,grid=grid,dry=dry,moisture=water,percent=f'{density*100/mx:.2f}',
            deviation=f'{moist-opt:+.1f}',density_ok=compare(quantity(density,'pcf'),quantity(threshold,'pcf')),moisture_ok=compare(quantity(moist,'%'),quantity(low,'%'),quantity(high,'%'))))
    flags=[]
    if f['method']!='D1557 Method C':flags.append('Wrong laboratory basis')
    if correspondence(p['stock'],s['source'],p.get('trace_verified',False))!='MATCH':flags.append('Source correspondence unproven')
    if len(rows)<required:flags.append('Insufficient tests')
    if p['loose']>int(s['maximum_lift']):flags.append('Lift thickness')
    return dict(required=required,threshold=str(threshold),low=str(low),high=str(high),results=rows,flags=flags,
                status='REJECTED' if flags or any(not(x['density_ok'] and x['moisture_ok']) for x in rows) else 'REVIEW')
if __name__=='__main__':
    root=Path(sys.argv[1])
    op=sys.argv[2]
    print(json.dumps(decision(json.load(sys.stdin)) if op=='decision' else
          dict(field=field,placement=placement,specification=specification)[op]()))
