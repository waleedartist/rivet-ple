"""Civil estimate tools for continuous stationing, scheduled rates and lump-sum bonds."""
import re
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
import openpyxl
import pymupdf
from engineering_records import records
from reconcile import extension, reconcile, grade_run, depth_takeoff, ceil_step
from estimate import station


def need(condition, problem):
    if not condition:
        raise ValueError(problem)


def find(pattern, text):
    m = re.search(pattern, text, re.I)
    need(m, "No evidence for " + pattern)
    return m[1]


def num(x):
    return D(str(x).replace(",", ""))


def one(seq):
    value, = seq
    return value


def scan(root, section, instruction, extensions):
    files = {}
    grouped = defaultdict(list)
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() not in extensions:
            continue
        for row in records(path, section):
            if row["kind"] in {"item","reach","profile","price"}:
                need(not row.get("review_missing"), "Missing source value")
                grouped[row["kind"]].append(row)
                files[row["kind"]] = path
    expected = ("price","profile") if ".pdf" in extensions else ("item","reach")
    need(all(len({r["file"] for r in grouped[k]})==1 for k in expected),
         "Source missing or ambiguous")
    need(section == find(r"Section (\d+)",instruction), "Incorrect scope")
    for kind in ("item","reach","profile"):
        if kind in files: need(files[kind].stem in instruction, "Unexpected file")
    return files,grouped


def pages(path):
    with pymupdf.open(path) as doc:
        return [" ".join(page.get_text().split()) for page in doc]


def calculate(files, data, instruction):
    pdf = pages(files["profile"])
    plans = " ".join(pdf)
    schedule = " ".join(pages(files["price"]))
    sh = data["item"][0]["tab"]
    book = openpyxl.load_workbook(files["item"],data_only=True)
    sheet = book[sh]
    formulas = openpyxl.load_workbook(files["item"])[sh]
    hgl = openpyxl.load_workbook(files["reach"],data_only=True)
    alltext = " ".join(str(v) for tab in book for row in tab.values for v in row if v is not None)
    def label(key):
        return str(one(row[i+1] for tab in book for row in tab.values for i,v in enumerate(row[:-1]) if v==key))
    def page_for(token):
        return next(i for i,t in enumerate(pdf,1) if token in t)
    def drawing(token):
        return re.findall(r"SHEET ([A-Z]-\d+) —",plans.split(token,1)[0])[-1]
    profile = data["profile"][0]
    schedule_sheet = profile["sheet"]
    detail_sheet = drawing("Detail — Outlet Control")
    prices = {r["item"]:r for r in data["price"]}
    need(len(prices)==len(data["price"]),"Duplicate schedule key")
    def price(pattern,unit):
        return one(r for r in prices.values() if re.search(pattern,r["description"],re.I)
                   and r["unit"]==unit and r["rate"] is not None)
    # Parse structure geometry and classification, independent of node numbering.
    block=plans.split("Invert Out (ft) Pipe Out ",1)[1].split("total run:",1)[0]
    nodes={}
    for key,kind,sta,rim,inv,dia in re.findall(
            r"([A-Z]-\d+) (.*?) (\d+\+\d+\.\d+) ([\d,.]+) (?:—|[\d,.]+) ([\d,.]+) (\d+)″ RCP [NSEW]",block):
        need(key not in nodes,"Repeated node")
        nodes[key]=(kind,station(sta),num(rim),num(inv),int(dia))
    mh=[(key,v[2],v[3]) for key,v in nodes.items() if "manhole" in v[0].lower()]
    inlets=[k for k,v in nodes.items() if "curb inlet" in v[0].lower()]
    inlet_type=find(r"Curb inlets are Type (\w+)",plans)
    diameter=int(find(r"All manholes are (\d+)-foot",plans))*12
    mh_rate=price(rf"storm drain manhole, {diameter}-inch","EA")
    allowance=num(find(r"≤ ([\d.]+) ft",mh_rate["description"]))
    depths=depth_takeoff(mh,allowance)
    excess=sum(v[1] for v in depths.values())
    lengths=defaultdict(D)
    reaches=data["reach"]
    need([r["from"] for r in reaches]==list(nodes),"Schedule coverage")
    for i,r in enumerate(reaches):
        start,end,dia,length=r["from"],r["to"],r["diameter_in"],num(r["length_ft"])
        need(nodes[start][4]==dia and length>0,"Diameter or length")
        if end in nodes:
            need(end==reaches[i+1]["from"] and length==nodes[end][1]-nodes[start][1],"Station conflict")
        else:
            text=" ".join(str(row[0]) for row in hgl[r["tab"]].values)
            need(length==num(find(r"then falls [\d.]+ percent over ([\d.]+) LF",text)) and end in plans,
                 "Branch unconfirmed")
        lengths[dia]+=length
    for p in data["profile"]:
        need(nodes[p["first"]][1]==station(p["start"]) and nodes[p["last"]][1]==station(p["end"]),"Profile")
    outdia=int(find(r"(\d+)″ RCP from outlet structure",plans))
    hi=num(find(r"invert at basin outlet elev\. ([\d,]+\.\d+)",plans))
    lo=num(find(r"invert at existing stub ([\d,]+\.\d+)",plans))
    grade=num(find(r"sloped at ([\d.]+)% to shared outfall",plans))
    run=grade_run(hi,lo,grade)
    need(outdia not in lengths, "Check outlet overlap")
    rows=[]
    def add(old,rate,q,description,why):
        before=num(old["extended"]) if old else D(0)
        cost=extension(q,rate["rate"])
        rows.append(dict(old_id=old["item"] if old else "New",code=rate["item"],qty=q,
            unit=rate["unit"],rate=num(rate["rate"]),old=before,cost=cost,delta=cost-before,
            old_qty=old["quantity"] if old else 0,old_rate=old["rate"] if old else 0,
            label=description,basis=why,price_page=rate.get("page")))
    original=data["item"]
    for r in original:
        name,key,q=r["description"],r["item"],r["quantity"]
        i=r["row"]
        need(formulas[f"F{i}"].value==f"=C{i}*E{i}" and num(q)*num(r["rate"])==num(r["extended"]),key)
        p=prices.get(key)
        if p:
            need(p["unit"]==r["unit"],"Rate unit mismatch")
        why="Retain carried quantity. No replacement takeoff."
        if re.match(r"\d+-inch RCP",name):
            dia=int(name.split("-")[0])
            q=ceil_step(lengths[dia])
            p=price(rf"^{dia}-inch RCP$","LF")
            why=schedule_sheet+" and pipe schedule"
        elif name.lower().startswith("storm drain manhole"):
            p,q=mh_rate,len(depths)
            why=f"{schedule_sheet}, structure schedule and diameter note"
        elif "standard curb inlet" in name.lower() and f"Type {inlet_type}," not in name:
            need(not any(f"Type {inlet_type}," in v["description"] for v in prices.values()),"Reprice inlet")
            p=r
            why=f"{schedule_sheet}, unmatched Type {inlet_type}. Retain allowance."
        elif not p or not p["rate"]:
            why="Keep actual cost" if p else "Unmatched scope. Keep allowance."
            p=r
        add(r,p,q,name,why)
    if excess:
        add(None,price("storm drain manhole additional depth","VF"),excess,"Additional depth",
            f"{schedule_sheet}, rim to outgoing invert")
    add(None,price(rf"^{outdia}-inch RCP$","LF"),ceil_step(run),f"{outdia}-inch outlet",
        f"{detail_sheet}, outlet profile and grade")
    need(len({v["code"] for v in rows})==len(rows),"Potential duplicate")
    idx=original[-1]["row"]+1
    need(formulas[f"F{idx}"].value==f'=SUM(F{original[0]["row"]}:F{idx-1})',"Subtotal boundary")
    ref=one(c for c in formulas["F"] if str(c.value).startswith("=CEILING("))
    x,y,step=re.fullmatch(r"=CEILING\((F\d+)\+(F\d+),(\d+)\)",ref.value).groups()
    need(num(step)==num(find(r"final bonded amount shall be rounded up to the next \$([\d,]+)",schedule)),
         "Rounding mismatch")
    need("agreed lump sums" in alltext and "owner-carried" in alltext and "Agreed lump-sum" in schedule,
         "Check allowances")
    oldbond=sheet[ref.coordinate].value
    construction,fixed=map(lambda a:num(sheet[a].value),(x,y))
    need(ceil_step(construction+fixed,step)==oldbond,"Cached bond")
    totals=reconcile([(v["code"],v["old"],v["cost"]) for v in rows],sheet[f"F{idx}"].value,
                     construction,[fixed],step)
    inlet=one(x for x in original if "standard curb inlet" in x["description"].lower())
    actual=one(x for x in original if x["item"] in prices and prices[x["item"]]["raw_rate"].startswith("Actual"))
    unmatched=one(x for x in original if x["item"] not in prices)
    # Extract material-specific qualifications only when their triggers occur.
    reviews=[]
    for evidence, issue, rate_terms in [
        (r"grouted rip-rap, D50 = (\d+)″", "grouted apron", r"Grouted riprap, D50 = (\d+) inches"),
        (r"weir surface: .*?(articulated concrete block)", "block spillway", r"(articulated concrete block)"),
        (r"ramp surface to be .*?(aggregate base course)", "aggregate-only ramp", r"Access ramp, (aggregate base course)"),
        (r"vehicle gate at top of ramp: .*?(chain-link)", "chain-link gate", r"Vehicular gate, (chain-link)")]:
        seen=re.search(evidence,plans,re.I)
        if seen and seen[1].lower() not in [v.lower() for v in re.findall(rate_terms,schedule,re.I)]:
            reviews.append(issue)
    original_type=find(r"Type (\w+)",inlet["description"])
    need("maintenance path" in plans and "headwall" in plans and "outlet structure" in actual["description"],
         "Review scope of maintenance and outlet notes")
    return dict(reviews=reviews,original_type=original_type,inlet=inlet,actual=actual,unmatched=unmatched,project=label("Project"),client=label("Prepared For"),job=label("Job Number"),
        section=original[0]["section"],date=find(r"dated (\d+/\d+/\d+)",instruction),
        code_sheet=schedule_sheet,detail=detail_sheet,source=files["item"].stem,
        total_ref=ref.coordinate,subtotal_ref=f"F{idx}",step=step,totals=totals,oldbond=oldbond,
        lines=rows,lengths=lengths,diameter=diameter,allowance=allowance,depths=depths,
        excess=excess,outdia=outdia,hi=hi,lo=lo,grade=grade,run=run,inlets=inlets,
        inlet_type=inlet_type,reach_count=len(reaches),branch=reaches[-1]["length_ft"],
        branchid=reaches[-1]["reach"],chain=sum(lengths.values())-num(reaches[-1]["length_ft"]),
        note=num(find("total run: ([0-9,.]+) linear feet",plans)),sheets=re.findall(r"\b[A-Z]-\d+\b",instruction.split("in DSR")[0]),
        first=original[0]["row"],last=original[-1]["row"],start=reaches[0]["row"],end=reaches[-1]["row"],
        files={k:v.stem for k,v in files.items()},outpage=page_for("sloped at"))
