"""Build a native, editable engineering memorandum and check the saved package."""
import json,sys,zipfile
from pathlib import Path
from decimal import Decimal as D
from docx import Document
from docx.shared import Pt,Inches,RGBColor
from docx.oxml import OxmlElement as Elem
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT as VA


def money(n):
    return f"${D(n):,.0f}" if D(n)==int(D(n)) else f"${D(n):,.2f}"


def signed(n):
    return ("−" if D(n)<0 else "+")+money(abs(D(n)))


def element(tag,**attrs):
    node=Elem("w:"+tag)
    for k,v in attrs.items():
        node.set(qn("w:"+k),str(v))
    return node


def table(d,labels,rows,widths,numeric):
    t=d.add_table(rows=0,cols=len(labels))
    t.autofit=False
    borders=element("tblBorders")
    for side in ["top","bottom","left","right","insideH","insideV"]:
        borders.append(element(side,val="single",sz=5,color="D9D9D9"))
    t._tbl.tblPr.append(borders)
    for col,width in zip(t.columns,widths):
        col.width=Inches(width)
    for i,vals in enumerate([labels]+rows):
        tr=t.add_row()
        pr=tr._tr.get_or_add_trPr()
        pr.append(element("cantSplit"))
        if not i:
            pr.append(element("tblHeader"))
        for j,(cell,value,width) in enumerate(zip(tr.cells,vals,widths)):
            cell.width=Inches(width)
            cell.vertical_alignment=VA.CENTER
            cell._tc.get_or_add_tcPr().append(element("shd",fill="234862" if not i else ("EEF4F7" if i%2 else "FFFFFF")))
            p=cell.paragraphs[0]
            p.alignment=Align.RIGHT if j in numeric else Align.LEFT
            p.paragraph_format.space_before=Pt(4)
            p.paragraph_format.space_after=Pt(4)
            p.paragraph_format.line_spacing=1.0
            run=p.add_run(str(value))
            run.font.size=Pt(10.5)
            if not i:
                run.bold=True
                run.font.color.rgb=RGBColor.from_string("FFFFFF")
                p.paragraph_format.keep_with_next=True


def changes(r):
    rows=[]
    for x in r["lines"]:
        if not D(x["delta"]):
            continue
        old=x["old_id"]
        prior=f"{old} → {x['code']}" if old!="New" else f"New {x['code']}"
        label=(f"{r['diameter']}-in. manholes" if "manhole" in x["label"].lower() else x["label"])
        prior+=f"\n{label}\n{x['basis'].split(',')[0]}, rate p. {x['price_page']}"
        before=f"{x['old_qty']} × {money(x['old_rate'])}" if old!="New" else "—"
        rows.append([prior,before,f"{x['qty']} {x['unit']} × {money(x['rate'])}",money(x["cost"]),signed(x["delta"])])
    return rows


def write(r,path):
    d=Document()
    d.core_properties.title=r["project"]+" — Drainage estimate review"
    d.core_properties.author="Engineering review"
    s=d.sections[0]
    s.page_width=Inches(8.5)
    s.page_height=Inches(11)
    s.left_margin=s.right_margin=s.top_margin=s.bottom_margin=Inches(1)
    for style,size in [("Normal",12),("Title",18),("Heading 1",15),("Footer",10),("Header",10)]:
        st=d.styles[style]
        st.font.name="Times New Roman"
        st.font.size=Pt(size)
        st.font.color.rgb=RGBColor.from_string("000000")
        st.font.bold=style in ("Title","Heading 1")
        for attr in list(st.element.rPr.rFonts.attrib):
            if 'theme' in attr.lower():
                del st.element.rPr.rFonts.attrib[attr]
        st.paragraph_format.space_before=Pt(9 if style=="Heading 1" else 0)
        st.paragraph_format.space_after=Pt(6)
        st.paragraph_format.line_spacing=1.08
        pr=st.element.get_or_add_pPr()
        for border in pr.findall(qn("w:pBdr")):
            pr.remove(border)
    s.header.paragraphs[0].text=f"{r['project']}     /     Job {r['job']}"
    footer=s.footer.paragraphs[0]
    footer.alignment=Align.CENTER
    footer.add_run("Draft for signature     /     Page ")
    footer._p.append(element("fldSimple",instr="PAGE"))
    t=r["totals"]
    section=r["section"]
    changeset=changes(r)
    title=d.add_paragraph("Memorandum on the drainage estimate and bond","Title")
    d.add_paragraph(f"To {r['client']}\n{r['memo_date']}").paragraph_format.space_after=Pt(10)
    p=d.add_paragraph()
    p.add_run("Please wait to send the estimate to the broker until we resolve the items on page 2. ").bold=True
    p.add_run(f"The revised Section {section} subtotal is {money(t['revised'])}, an increase of {money(t['change'])}. "
              f"The resulting bond is {money(t['bond'])}, up from {money(r['oldbond'])}.")
    d.add_heading("Changes to the estimate",1)
    table(d,["Item and source","Prior basis","Revised basis","Revised cost","Change"],changeset,
          [1.51,1.07,1.58,1.22,1.12],{1,2,3,4})
    p=d.add_paragraph(f"Costs are in US dollars. EA means each, VF means vertical feet and LF means linear feet. "
                       f"The other {len(r['lines'])-len(changeset)} original lines retain their carried amounts.")
    p.paragraph_format.space_before=Pt(6)
    d.add_heading("Bond calculation",1)
    table(d,["Component","Amount (USD)"],[
        [f"Original Section {section} subtotal",money(t["original"])],
        [f"Revised Section {section} subtotal",money(t["revised"])],
        ["Revised construction cost, all sections",money(t["construction"])],
        ["Agreed lump-sum allowances",money(t["fixed"])],
        ["Total before rounding",money(t["unrounded"])],
        ["Performance bond, rounded upward",money(t["bond"])]],[4.6,1.9],{1})
    p=d.add_paragraph(f"Estimate {r['subtotal_ref']} and {r['total_ref']} govern the calculation. The schedule addendum preserves "
                      f"agreed allowances and excludes owner-carried design costs. Round the final amount up to {money(r['step'])}.")
    p.paragraph_format.space_before=Pt(7)
    d.add_paragraph("Authorized signature __________________________     Date ______________")
    p=d.add_paragraph("Measurement basis and open items","Title")
    p.paragraph_format.page_break_before=True
    d.add_heading("Pipe lengths",1)
    table(d,["Diameter (in.)","Measured length (ft)","Billed length (ft)"],
          [[k,f"{D(v):,.2f}",f"{D(v).__ceil__():,}"] for k,v in r["lengths"].items()],
          [1.65,2.55,2.30],{0,1,2})
    p=d.add_paragraph(f"Sheet {r['code_sheet']} and the pipe schedule give {D(r['chain']):,.2f} ft for the main alignment. "
        f"The narrative reads {D(r['note']):,.2f} ft. The individual stations control. The difference does not affect rounding. "
        f"Include {r['branchid']} ({r['branch']} ft) once, then round each diameter total upward.")
    p.paragraph_format.space_before=Pt(6)
    d.add_paragraph(f"Sheet {r['detail']} shows a separate {r['outdia']}-inch outlet to the existing stub. "
        f"The horizontal run is ({r['hi']} − {r['lo']}) ft ÷ {r['grade']}% = {r['run']} ft. "
        "The existing stub is excluded. Confirm that the connection allowance covers only tie-in work.")
    d.add_heading("Manhole count and depth",1)
    d.add_paragraph(f"Sheet {r['code_sheet']} calls for {r['diameter']}-inch manholes. Count each of the {len(r['depths'])} chambers once, "
        "including combined inlet chambers. Exclude inlet-only structures and the submerged exit. "
        f"Subtract the outgoing invert from the rim elevation at each chamber. Only depth above {r['allowance']} ft per chamber is chargeable.")
    d.add_paragraph("Extra depth in feet by structure — "+", ".join(f"{k} ({v[1]})" for k,v in r["depths"].items() if D(v[1])>0)+f". Total {r['excess']} VF.")
    d.add_heading("Confirm before release",1)
    d.add_paragraph(f"Sheet {r['code_sheet']} shows {len(r['inlets'])} Type {r['inlet_type']} curb inlets. Retain {money(r['inlet']['extended'])} under {r['inlet']['item']} for {r['inlet']['quantity']} Type {r['original_type']} units pending an exact price. " 
        f"Keep {money(r['unmatched']['extended'])} for {r['unmatched']['item']} pending a field connection quote. "
        f"Review items without an exact rate on {r['detail']} and related sheets — {', '.join(r['reviews'])}. "
        "Confirm pricing and whether the outlet allowance includes headwalls.")
    d.add_paragraph(f"Keep the actual {money(r['actual']['extended'])} under {r['actual']['item']}. Retain unmeasured work, including excavation and fencing. Storage volume alone cannot establish excavation, and the footprint does not define the fence line. Confirm maintenance path length.")
    p=d.add_paragraph()
    p.add_run("Source records. ").bold=True
    p.add_run(f"{r['files']['item']}, Estimate rows {r['first']}–{r['last']}. {r['files']['reach']}, Pipe Schedule rows {r['start']}–{r['end']}. "
              f"{r['files']['profile']}, sheets {', '.join(r['sheets'])}. {r['files']['price']}, unit rates, rounding and allowance addendum.")
    for run in p.runs:
        run.font.size=Pt(10)
    d.save(path)


def verify(r,path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and "word/document.xml" in z.namelist()
        assert not any(b'TargetMode="External"' in z.read(k) for k in z.namelist() if k.endswith(".rels"))
    doc=Document(path)
    assert len(doc.tables)==3
    cells=[[[c.text for c in row.cells] for row in t.rows] for t in doc.tables]
    assert cells[0][1:]==changes(r)
    body="\n".join(p.text for p in doc.paragraphs)
    assert not any(c in body+str(cells) for c in "{}")
    assert all(review in body for review in r["reviews"])
    for value in (r["client"],r["memo_date"],money(r["totals"]["revised"]),money(r["totals"]["bond"])):
        assert value in body
    assert cells[1][-1][-1]==money(r["totals"]["bond"])
    assert len(cells[2])==len(r["lengths"])+1
    print("DOCX reopened. Recipient, date, changes, totals, tables and package checks passed.")


if __name__=="__main__":
    data=json.load(sys.stdin)
    target=Path(sys.argv[2])
    if sys.argv[1]=="write":
        write(data,target)
        print("Saved "+target.name)
    else:
        verify(data,target)
