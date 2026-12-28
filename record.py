"""Populate an existing review template without assuming any named Word styles."""
import json, re, sys
from pathlib import Path
from docx import Document
from docx.shared import Pt

root = Path(sys.argv[1])
values = json.load(sys.stdin)
request = (root/'instruction.md').read_text()
target = re.search(r'/filesystem/([\w-]+\.docx)', request)[1]
d = Document(next(root.glob('*TEMPLATE.docx')))
s, f, p, a = [values[k] for k in ('specification', 'field', 'placement', 'decision')]
paragraphs = d.paragraphs
if len(paragraphs) < 27 or 'FINDINGS' not in paragraphs[16].text:
    raise ValueError('Unknown record layout')
def put(index,text):
    run = paragraphs[index].clear().add_run(text)
    run.font.size = Pt(10)
item = re.search(r'Item\s+(\d+)',request,re.I)
put(3,'To: Project team')
put(4,'From: Materials review | Unsigned draft')
put(5,'Date of field report: '+f['issued'])
put(6,f"Subject: Fill compaction, lift {p['lift']}, elevation {p['el']}")
put(8,f"Review field testing for register item {item[1] if item else 'pending identification'}. Determine readiness for construction.")
names = sorted(x.name for x in root.iterdir() if x.name.startswith(('Spec_', 'Proctor_', 'Field_Density', 'Fill_Placement', 'RFI_Log')))
put(11,'\n'.join(names))
put(14,f"Earth Moving, Section 31 20 00. ASTM D1557 Method C, laboratory source {s['source']}. "
    f"Minimum dry density {s['minimum']}% of {s['maximum']} = {a['threshold']} pcf. "
    f"Optimum moisture {s['optimum']}%, permitted {a['low']} to {a['high']}%. "
    f"At least {s['floor']} tests and one per {s['coverage']} sf. Maximum loose thickness {s['maximum_lift']} inches.")
put(17,f"1. Field report dated {f['issued']} uses {f['method']} at {f['original_max']} pcf. Recalculated values follow.\n"
    f"2. Placement log: {p['area']} sf, {p['loose']} inches loose. {p['count']} recorded tests, {a['required']} required.\n"
    f"3. Source {p['stock']}. {p['rfi']}: {p['condition']}")
table = d.add_table(rows=0,cols=6)
def row(items):
    for cell,x in zip(table.add_row().cells,items):
        cell.paragraphs[0].add_run(str(x)).font.size = Pt(9)
row(['Test','Grid','Dry pcf','Density %','Water %','Checks'])
for r in a['results']:
    failed=[k for k in ('density','moisture') if not r[k+'_ok']]
    row([r['test'],r['grid'],r['dry'],r['percent'],r['moisture'],', '.join(failed) or 'Pass'])
paragraphs[17]._p.addnext(table._tbl)
put(20,a['status']+'. '+'. '.join(a['flags'])+'. Hold construction pending documented source correspondence, verified laboratory basis, correction and retest of any failing areas, and signed acceptance by the responsible reviewer.')
put(23,'Reviewer __________________')
put(24,'Title _____________________')
put(26,'Date _____________________')
d.save(root/target)
assert len(Document(root/target).tables[-1].rows)==len(a['results'])+1
