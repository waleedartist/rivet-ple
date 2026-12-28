"""Read-only structural checks. Run inside the task with python3 -I -B - PATH ..."""

import csv
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.parsers import expat

MIB = 1 << 20
OFFICE = {
    ".xlsx": "xl/workbook.xml",
    ".xlsm": "xl/workbook.xml",
    ".docx": "word/document.xml",
    ".pptx": "ppt/presentation.xml",
}
CELL_ERRORS = {
    "#REF!",
    "#DIV/0!",
    "#NAME?",
    "#VALUE!",
    "#NUM!",
    "#NULL!",
    "#N/A",
    "#SPILL!",
    "#CALC!",
}


def reject(*_):
    raise ValueError


def check_sheet(data, name, result):
    """Scan without evaluating formulas, loading links or building a document tree."""
    cell = None
    tag = ""
    text = []

    def start(element, attrs):
        nonlocal cell, tag, text
        tag = element.split(":")[-1]
        text = []
        if tag == "c":
            cell = attrs

    def end(element):
        nonlocal cell, tag
        if cell is None:
            return
        if tag == "f":
            result["formulas"] += 1
            cell["formula"] = True
            cell["bad_ref"] = "#REF!" in "".join(text).upper()
        elif tag == "v":
            value = "".join(text).strip()
            cell["cached"] = bool(value)
            if value in CELL_ERRORS:
                cell["error_value"] = value
        if element.split(":")[-1] == "c":
            problem = cell.get("error_value", "error cell") if cell.get("t") == "e" else ""
            if cell.get("bad_ref"):
                problem = "broken #REF! formula"
            if problem and len(result["errors"]) < 5:
                ref = cell.get("r", "?")[:12]
                result["errors"].append(f"{name[-36:]}:{ref} {problem}")
            if cell.get("formula") and not cell.get("cached"):
                result["uncached"] += 1
            cell = None
        tag = ""

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = reject
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = lambda chunk: text.append(chunk) if tag in ("f", "v") else None
    parser.Parse(data, True)


def check_office(stream, kind, result):
    with zipfile.ZipFile(stream) as archive:
        members = archive.infolist()
        names = set(archive.namelist())
        if len(names) != len(members):
            result["errors"].append("Duplicate ZIP entry")
        for required in ("[Content_Types].xml", "_rels/.rels", OFFICE[kind]):
            if required not in names:
                result["errors"].append("Missing " + required)
        if len(members) > 4096 or sum(x.file_size for x in members) > 48 * MIB:
            result["warnings"].append("Large package, skipped CRC and XML scan")
            return
        sheets = set()
        if kind in (".xlsx", ".xlsm"):
            sheets = {n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)}
            result.update(sheets=len(sheets), formulas=0, uncached=0)
            if not sheets:
                result["errors"].append("No worksheet XML")
        for item in members:
            data = archive.read(item)  # verifies CRC
            name = item.filename
            if name in sheets:
                check_sheet(data, name, result)
            elif name.endswith((".xml", ".rels")):
                parser = expat.ParserCreate()
                parser.StartDoctypeDeclHandler = reject
                parser.Parse(data, True)
        if result.get("uncached"):
            result["warnings"].append("Formulas without cached values. Recalculate if required.")


def check_table(data, kind, result):
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = data.decode(encoding)
    if kind == ".json":
        json.loads(text, parse_constant=reject)
        return
    if "\x00" in text:
        raise ValueError
    delimiter = "\t" if kind == ".tsv" else ","
    rows = width = ragged = 0
    for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True):
        if not row:
            continue
        rows += 1
        width = width or len(row)
        ragged += len(row) != width
        for col, value in enumerate(row, 1):
            if value.strip() in CELL_ERRORS and len(result["errors"]) < 5:
                result["errors"].append(f"Spreadsheet error at row {rows}, column {col}")
    result.update(rows=rows, columns=width)
    if not rows:
        result["errors"].append("No records")
    if ragged:
        result["warnings"].append(f"{ragged} rows differ from first row width")


def inspect_output(path):
    path = str(path)
    result = {"path": path[:1024], "ok": False, "bytes": 0, "errors": [], "warnings": []}
    errors, warnings = result["errors"], result["warnings"]
    kind = Path(path).suffix.lower()
    try:
        if not Path(path).is_file():
            errors.append("Missing or not a regular file")
            return result
        size = result["bytes"] = Path(path).stat().st_size
        if not size:
            errors.append("Empty file")
            return result
        with open(path, "rb") as stream:
            head = stream.read(8192)
            stream.seek(max(0, size - 8192))
            tail = stream.read(8192)
            stream.seek(0)
            if kind == ".py":
                if size > 2 * MIB:
                    warnings.append("Large script, skipped syntax check")
                else:
                    source = stream.read(2 * MIB)
                    compile(source, path, "exec", dont_inherit=True)
                    if not any(line.strip() and not line.lstrip().startswith(b"#")
                               for line in source.splitlines()):
                        errors.append("Script contains no statements")
            elif kind in OFFICE or kind in (".csv", ".tsv", ".json"):
                limit = 16 * MIB if kind in OFFICE else 4 * MIB
                if size > limit:
                    warnings.append("Large file, skipped deep checks")
                elif kind in OFFICE:
                    check_office(stream, kind, result)
                else:
                    check_table(stream.read(limit), kind, result)
            elif kind == ".pdf":
                if b"%PDF-" not in head[:1024] or b"%%EOF" not in tail:
                    errors.append("Missing PDF header or EOF marker")
                elif b"startxref" not in tail:
                    warnings.append("No PDF cross-reference pointer in last 8 KiB")
            elif kind in (".ifc", ".stp", ".step"):
                if b"ISO-10303-21;" not in head.upper() or b"END-ISO-10303-21;" not in tail.upper():
                    errors.append("Missing STEP header or terminator")
                if kind == ".ifc" and b"IFC" not in head.upper():
                    warnings.append("No IFC schema visible in first 8 KiB")
            elif kind == ".dxf":
                if head.startswith(b"AutoCAD Binary DXF"):
                    warnings.append("Binary DXF, signature check only")
                elif b"SECTION" not in head or not tail.rstrip().endswith(b"EOF"):
                    errors.append("Missing DXF section or EOF")
            elif kind == ".dwg":
                if not re.match(rb"AC10\d\d", head):
                    warnings.append("Unexpected DWG signature")
            elif size <= 8192 and not head.strip():
                errors.append("Whitespace only")
            else:
                warnings.append("Only basic file checks for this format")
    except SyntaxError as exc:
        errors.append(f"Python syntax error at line {exc.lineno}, column {exc.offset}")
    except json.JSONDecodeError as exc:
        errors.append(f"Malformed JSON at line {exc.lineno}, column {exc.colno}")
    except expat.ExpatError as exc:
        errors.append(f"Malformed XML at line {exc.lineno}, column {exc.offset}")
    except zipfile.BadZipFile:
        errors.append("Invalid ZIP archive or bad CRC")
    except UnicodeDecodeError:
        errors.append("Cannot decode text. Check encoding.")
    except OSError:
        errors.append("Cannot read file")
    except Exception as exc:
        # Keep one corrupt file from hiding other results. Do not print file contents.
        errors.append(f"Cannot parse {kind[:12]} ({type(exc).__name__})")
    result["ok"] = not errors
    return result


if __name__ == "__main__":
    if not 1 <= len(sys.argv[1:]) <= 32:
        sys.exit("Pass 1 to 32 file paths")
    print(json.dumps([inspect_output(p) for p in sys.argv[1:]], separators=(",", ":")))
