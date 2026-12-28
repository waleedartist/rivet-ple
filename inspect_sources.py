"""Read project records in the task container. Usage: PATH [START [LIMIT [QUERY]]]."""

import csv
import shutil
import subprocess
import sys
from contextlib import closing
from pathlib import Path

MAX_CHARS = 12000


def pdf_lines(path):
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            yield from poppler_lines(path)
            return
    with fitz.open(str(path)) as doc:
        if doc.needs_pass:
            raise ValueError("PDF requires a password")
        for page_no, page in enumerate(doc, 1):
            lines = page.get_text("text", sort=True).strip().splitlines()
            if not lines:
                yield f"page {page_no}", "No text layer found. Inspect the image."
            for number, line in enumerate(lines, 1):
                yield f"page {page_no}, line {number}", line


def poppler_lines(path):
    if not shutil.which("pdftotext"):
        raise ValueError("PDF needs PyMuPDF (fitz) or pdftotext in the task container")
    cmd = ["pdftotext", "-layout", "-enc", "UTF-8", str(path.absolute()), "-"]
    with subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace"
    ) as proc:
        page, number = 1, 0
        try:
            for line in proc.stdout:
                for index, part in enumerate(line.split("\f")):
                    if index:
                        if not number:
                            yield f"page {page}", "No text layer found. Inspect the image."
                        page, number = page + 1, 0
                    if part:
                        number += 1
                        yield f"page {page}, line {number}", part
            if proc.wait():
                raise ValueError("pdftotext could not extract this PDF")
        finally:
            if proc.poll() is None:
                proc.kill()


def workbook_rows(path):
    try:
        import openpyxl
    except ImportError:
        raise ValueError(
            "XLSX needs openpyxl. Inspect xl/ XML in the ZIP if unavailable."
        ) from None
    with closing(
        openpyxl.load_workbook(path, read_only=True, data_only=False, keep_links=False)
    ) as book:
        for sheet in book.worksheets:
            title = f"sheet {sheet.title!r}"
            yield title, f"{sheet.sheet_state}, formulas shown as stored (not recalculated)"
            for number, row in enumerate(sheet.iter_rows(), 1):
                values = (
                    f"{c.coordinate}: {getattr(c.value, 'text', c.value)}"
                    for c in row
                    if c.value is not None
                )
                yield f"{title}, row {number}", " | ".join(values)


def drawing_entities(path):
    try:
        import ezdxf
    except ImportError:
        raise ValueError("DXF needs ezdxf. Inspect ASCII DXF group codes if unavailable.") from None
    doc = ezdxf.readfile(str(path))
    yield "DXF", f"$INSUNITS={doc.header.get('$INSUNITS', 'unknown')} (raw coordinates)"
    for layout in doc.layouts:
        for entity in layout:
            dxf = entity.dxf
            fields = ["layer", "name", "insert", "start", "end", "center", "radius", "text"]
            values = [f"{key}={dxf.get(key)}" for key in fields if dxf.hasattr(key)]
            if entity.dxftype() == "MTEXT":
                values.append(entity.plain_text())
            yield f"{layout.name}, handle {dxf.handle}", " ".join([entity.dxftype(), *values])


def records(path):
    ext = path.suffix.lower()
    if ext == ".pdf":
        yield from pdf_lines(path)
    elif ext in (".xlsx", ".xlsm"):
        yield from workbook_rows(path)
    elif ext == ".dxf":
        yield from drawing_entities(path)
    elif ext in (".csv", ".tsv"):
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
            rows = csv.reader(stream, delimiter="," if ext == ".csv" else "\t")
            for number, row in enumerate(rows, 1):
                yield f"row {number}", " | ".join(row)
    elif ext == ".ifc":
        # STEP records retain entity IDs and references without loading the geometry.
        with path.open(encoding="utf-8-sig", errors="replace") as stream:
            for number, row in enumerate(stream, 1):
                yield f"IFC line {number}", row
    else:
        raise ValueError("Expected PDF, XLSX, XLSM, CSV, TSV, DXF or IFC")


def inspect_source(path, start=1, limit=40, query=""):
    if start < 1 or not 1 <= limit <= 100:
        raise ValueError("start must be >= 1 and limit must be 1..100")
    if not path.is_file():
        raise ValueError("Source must be a regular file")
    needle = query.casefold()
    lines = [f"Source {str(path)[:512]!r}"]
    size = len(lines[0]) + 1
    matched = 0
    with closing(records(path)) as stream:
        for label, value in stream:
            text = " ".join(value.split())
            if not text:
                continue
            for pos in range(0, len(text), 1200):
                suffix = f", offset {pos}" if pos else ""
                line = f"[{label[:180]}{suffix}] {text[pos : pos + 1200]}"
                if needle not in line.casefold():
                    continue
                matched += 1
                if matched < start:
                    continue
                if matched - start >= limit or size + len(line) + 50 > MAX_CHARS:
                    return "\n".join(lines + [f"More results: start={matched}"])
                size += len(line) + 1
                lines.append(line)
    return "\n".join(lines + [f"End of results ({matched} matching excerpts)"])


if __name__ == "__main__":
    args = sys.argv[1:]
    if not 1 <= len(args) <= 4:
        sys.exit(__doc__)
    try:
        print(
            inspect_source(
                Path(args[0]),
                int(args[1]) if len(args) > 1 else 1,
                int(args[2]) if len(args) > 2 else 40,
                args[3] if len(args) > 3 else "",
            )
        )
    except Exception as error:
        sys.exit(f"Inspection failed ({type(error).__name__}): {str(error)[:300]}")
