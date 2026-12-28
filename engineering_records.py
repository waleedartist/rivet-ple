"""Read-only task-side extraction for estimate workbooks and text-layer civil PDFs."""
import json
import re
import sys
from pathlib import Path

ESTIMATE = ("item", "description", "quantity", "unit", "unit price", "extended cost")
REACH = ("reach", "from node", "to node", "length (lf)", "diameter (in)")
SHEET = re.compile(r"^SHEET\s+([A-Z]+-\d+[A-Z]?)\s+[—–-]\s+", re.M)
PRICE = re.compile(
    r"^(\d+\.\d+)\n((?:(?!\d+\.\d+\n)[^\n]+\n){1,4}?)([A-Z]{1,6})\n"
    r"(\$[\d,]+(?:\.\d{2})?|Actual[^\n]*)$", re.M)
PROFILE = re.compile(
    r'(\d+)(?:″|"|-inch)\s+(\w+) from ([\w-]+) to ([\w-]+) '
    r'\(STA ([\d+.]+) to ([\d+.]+)\)', re.I)
MEASURE = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)\s*(acre-feet|ac-ft|ft|feet|acres|inches|[%′″])(?=\W|$)", re.I)


def workbook(path, section):
    from openpyxl import load_workbook
    from contextlib import closing
    with closing(load_workbook(path, read_only=True, data_only=False)) as book, \
            closing(load_workbook(path, read_only=True, data_only=True)) as cached:
        for sheet in book:
            mode, current = None, None
            for i, (cells, values) in enumerate(zip(sheet.rows, cached[sheet.title].values), 1):
                key = tuple(str(v or "").strip().casefold() for v in values)
                if key[:6] == ESTIMATE or key[:5] == REACH:
                    mode = "item" if key[:6] == ESTIMATE else "reach"
                    continue
                header = re.match(r"section\s+(\d+)\b", key[0]) if key else None
                if header:
                    current, mode = header[1], None
                    continue
                if not mode or not any(key):
                    mode = None
                    continue
                if mode == "item" and section and current != section:
                    continue
                if not key[0] or "subtotal" in key[0]:
                    mode = None
                    continue
                fields = (("item", "description", "quantity", "unit", "rate", "extended")
                          if mode == "item" else ("reach", "from", "to", "length_ft", "diameter_in"))
                row = dict(zip(fields, values))
                missing = [k for k in fields if row.get(k) is None]
                formulae = {c.coordinate: c.value for c in cells[:len(fields)] if c.data_type == "f"}
                record = dict(kind=mode, tab=sheet.title, row=i,
                              cells=f"A{i}:{'F' if mode=='item' else 'E'}{i}", **row)
                if mode == "item":
                    record["section"] = current
                if formulae:
                    record["formulas"] = formulae
                if missing:
                    record["review_missing"] = missing
                yield record


def pdf_records(path, section):
    import pymupdf
    sheet = None
    with pymupdf.open(path) as doc:
        for page in doc:
            number = page.number + 1
            raw = "\n".join(line.strip() for line in page.get_text().splitlines())
            if not raw.strip():
                yield dict(kind="warning", page=number, reason="No text layer. Inspect visually.")
                continue
            for m in PRICE.finditer(raw):
                item, label, unit, value = m.groups()
                if section and item.split(".")[0] != section:
                    continue
                yield dict(kind="price", page=number, line=raw.count("\n", 0, m.start())+1,
                           item=item, description=" ".join(label.split()), unit=unit, raw_rate=value,
                           rate=value[1:].replace(",", "") if value.startswith("$") else None)
            headings = list(SHEET.finditer(raw))
            start = 0
            for heading in [*headings, None]:
                end = heading.start() if heading else len(raw)
                if sheet and raw[start:end].strip():
                    block = raw[start:end]
                    for m in PROFILE.finditer(" ".join(block.split())):
                        diameter, material, first, last, a, b = m.groups()
                        yield dict(kind="profile", page=number, sheet=sheet, diameter_in=int(diameter),
                                   material=material, first=first, last=last, start=a, end=b)
                    for j, line in enumerate(block.splitlines(), raw.count("\n", 0, start)+1):
                        measurements = MEASURE.findall(line)
                        if measurements or re.search(r"\bSTA\s*\d+\+|\bLine [A-Z]\b", line, re.I):
                            yield dict(kind="note", page=number, sheet=sheet, line=j,
                                       text=line, measurements=measurements)
                if heading:
                    sheet, start = heading[1], heading.start()


def records(path, section=""):
    path = Path(path)
    ext = path.suffix.lower()
    if ext not in {".pdf", ".xlsx", ".xlsm"}:
        raise ValueError("Expected PDF, XLSX or XLSM")
    reader = pdf_records if ext == ".pdf" else workbook
    for record in reader(path, section):
        yield dict(file=path.name, **record)


def report(path, section, kind, start, limit):
    if start < 1 or not 1 <= limit <= 30:
        raise ValueError("Start at 1 and request 1 to 30 records")
    count = 0
    for row in records(path, section):
        if kind and row["kind"] not in (kind, "warning"):
            continue
        count += 1
        if count >= start:
            print(json.dumps(row, ensure_ascii=False, default=str))
        if count == start + limit - 1:
            break
    if count < start:
        print("No matching records. Check layout, page images and source excerpts.")


if __name__ == "__main__":
    report(*sys.argv[1:4], int(sys.argv[4]), int(sys.argv[5]))
