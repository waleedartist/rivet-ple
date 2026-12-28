"""Generic Markdown contract extraction and diagnostic archive builder."""
import csv, io, re, zipfile
from pathlib import PurePosixPath


def schema(request, documents):
    names = re.findall(r'(?m)^[-*] +`([\w.-]+\.(?:md|csv))`',request)
    specs = {}
    for name in names:
        specs[name] = []
        if name.endswith('.csv'):
            for text in [*documents.values(),request]:
                m = re.search(r'`'+re.escape(name)+r'`[^\x60]{0,100}`([\w,\s]+,[\w,\s]+)`',text)
                if m:
                    specs[name] = [x.strip() for x in m[1].split(',')]
                    break
    return specs


def tables(text):
    header = None
    for line in text.splitlines():
        if not line.startswith('|'):
            header = None
            continue
        fields = [x.strip(' *`') for x in line.strip().strip('|').split('|')]
        if header is None:
            header = [re.sub(r'\s+', '_', x.lower()) for x in fields]
        elif len(fields)==len(header) and not re.fullmatch('[-: ]+',fields[0]):
            yield dict(zip(header,fields))


def archive(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for name,content in files.items():
            z.writestr(name,content)
    return buf.getvalue()


def validate(raw,specs):
    issues = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        if (len(names)!=len(set(names)) or set(names)!=set(specs)
            or any(PurePosixPath(n).name!=n or '\\' in n for n in names)
            or sum(i.file_size for i in z.infolist())>10000000 or z.testzip()):
            raise ValueError('Invalid package')
        for name,cols in specs.items():
            content = z.read(name).decode('utf-8-sig').strip()
            if name.endswith('.csv'):
                rows = list(csv.reader(io.StringIO(content),strict=True))
                if not cols or not rows or rows[0]!=cols:
                    raise ValueError('Header mismatch '+name)
                if len(rows)<2 or any(len(r)!=len(cols) or any(
                    not v.strip() or v.strip().upper()=='UNRESOLVED' for v in r) for r in rows[1:]):
                    issues.append(name)
            elif not content or 'UNRESOLVED' in content:
                issues.append(name)
    return issues


def draft(specs,data,quotes):
    files = {}
    docs = data['documents']
    notes = ['# Preliminary evidence review','UNRESOLVED. No quantities or costs certified.',
             '## Selected source passages', *quotes, '## Raster survey',
             'Dark pixels below grayscale 160. Bounds in pixels. These are not object counts.']
    for path,im in data['images'].items():
        notes.append(f"- {path} | {im['size']} | {im['ink']} dark pixels | {im['bounds']}")
    for name,cols in specs.items():
        if not cols:
            continue
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(cols)
        best = {}
        for path,text in docs.items():
            for row in tables(text):
                if {'requirement','id','source'} <= row.keys() and {'family','document','clause','value','how_satisfied'} <= set(cols):
                    row = dict(family=row['id'],document=path,clause=row['id'],
                               value='UNRESOLVED',how_satisfied='Pending review against '+row['source'])
                keys = set(cols)&row.keys()
                if len(keys)>=2 and cols[0] in keys and row[cols[0]]:
                    best.setdefault(row[cols[0]],(path,[row.get(k,'') for k in cols]))
        for path,row in best.values():
            writer.writerow(row)
        notes.append(f"- {name} | {len(best)} candidate rows | "+', '.join(sorted({v[0] for v in best.values()})))
        files[name] = stream.getvalue()
    for name in specs:
        if name.endswith('.md'):
            files[name] = '\n\n'.join(notes)
    return archive(files)


class UniqueActions:
    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.seen = set()
        self.blocked = 0

    async def __call__(self, name, args, worker):
        import json
        key = (name,json.dumps(args,sort_keys=True))
        if key in self.seen:
            self.blocked += 1
            return 'Already attempted. Change the action or move to the next calculation.'
        self.seen.add(key)
        return await self.dispatch(name,args,worker)
