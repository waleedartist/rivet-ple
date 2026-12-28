import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import inspect_outputs as checks


class Inspection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def inspect(self, name, payload):
        path = self.root / name
        path.write_bytes(payload)
        result = checks.inspect_output(path)
        self.assertEqual(path.read_bytes(), payload)
        return result

    def test_inline_cli_handles_mixed_paths(self):
        good = self.root / "odd ' name.json"
        good.write_bytes(b"{}")
        (self.root / "empty").touch()
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-", good.name, "empty", "missing", "."],
            input=Path(checks.__file__).read_bytes(),
            capture_output=True,
            check=True,
            cwd=self.root,
        )
        reports = json.loads(result.stdout)
        self.assertEqual([r["ok"] for r in reports], [True, False, False, False])
        self.assertEqual(reports[0]["bytes"], 2)
        self.assertEqual(reports[0]["path"], good.name)

    def test_text_formats(self):
        self.assertTrue(self.inspect("data.json", b'{"a": 10}')["ok"])
        for value in (b"NaN", b'{"oops":}', b"\x00", b"Infinity"):
            self.assertFalse(self.inspect("data.json", value)["ok"])
        table = self.inspect("loads.csv", b'\xef\xbb\xbfA,B\r\n"C,D",2\r\n3\r\n')
        self.assertEqual((table["rows"], table["columns"]), (3, 2))
        self.assertTrue(table["warnings"])
        self.assertFalse(self.inspect("bad.tsv", b"a\t#DIV/0!")["ok"])
        self.assertFalse(self.inspect("bad.csv", b'"unterminated')["ok"])
        self.assertFalse(self.inspect("empty.md", b"\r\n")["ok"])

    def test_pdf_cad_signatures(self):
        for filename, data in [
            ("plan.pdf", b"%PDF-1.7\nstartxref\n42\n%%EOF"),
            ("site.IFC", b"ISO-10303-21;\nFILE_SCHEMA(('IFC4'));\nEND-ISO-10303-21;"),
            ("site.dxf", b"0\nSECTION\n2\nENTITIES\n0\nENDSEC\n0\nEOF\n"),
        ]:
            with self.subTest(filename):
                self.assertTrue(self.inspect(filename, data)["ok"])
                self.assertFalse(self.inspect(filename, data[:-4])["ok"])

    def workbook(self, sheet):
        path = self.root / "output.xlsx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("_rels/.rels", "<Relationships/>")
            archive.writestr("xl/workbook.xml", "<workbook/>")
            archive.writestr("xl/worksheets/sheet1.xml", sheet)
        return path

    def test_formulas_and_cache(self):
        path = self.workbook(
            '<worksheet><c r="A1"><f>2+2</f><v>4</v></c><c r="B2"><f>A1*2</f><v/></c></worksheet>'
        )
        report = checks.inspect_output(path)
        self.assertTrue(report["ok"])
        self.assertEqual((report["sheets"], report["formulas"], report["uncached"]), (1, 2, 1))
        self.assertTrue(report["warnings"])
        path = self.workbook(
            '<x:worksheet xmlns:x="test"><x:c r="A2" t="e"><x:v>#DIV/0!</x:v></x:c>'
            '<x:c r="B3"><x:f>SUM(#REF!)</x:f></x:c></x:worksheet>'
        )
        errors = checks.inspect_output(path)["errors"]
        self.assertEqual(len(errors), 2)
        self.assertIn("A2", errors[0])
        self.assertIn("B3", errors[1])

    def test_office_corruption(self):
        self.assertFalse(self.inspect("report.docx", b"PK...")["ok"])
        path = self.workbook("<worksheet/>")
        damaged = path.read_bytes().replace(b"worksheet/>", b"workSheet/>")
        self.assertFalse(self.inspect("broken.xlsx", damaged)["ok"])
        for invalid in ("<worksheet>", "<!DOCTYPE root><worksheet/>"):
            self.assertFalse(checks.inspect_output(self.workbook(invalid))["ok"])

    def test_bounded_output(self):
        self.assertEqual(len(self.inspect("load.csv", b"#REF!\n" * 100)["errors"]), 5)
        large = self.root / "large.json"
        with large.open("wb") as stream:
            stream.truncate(5 * checks.MIB)
        self.assertTrue(checks.inspect_output(large)["warnings"])
