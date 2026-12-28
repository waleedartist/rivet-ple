"""Synthetic extraction fixtures only. No model service or benchmark files."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import openpyxl
import pymupdf

from engineering_records import records


class RecordsTest(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def pdf(self, pages):
        path = self.folder / "Document with spaces.pdf"
        with pymupdf.open() as doc:
            for text in pages:
                doc.new_page().insert_text((30, 45), text)
            doc.save(path)
        return path

    def test_estimate_values_and_formula_gap(self):
        book = openpyxl.Workbook()
        tab = book.active
        for section in [3, 4]:
            tab.append([f"SECTION {section} - Supply"])
            tab.append(["Item","Description","Quantity","Unit","Unit Price","Extended Cost"])
            tab.append([f"{section}.12","Cable",0,"LF",5,"=1*0"])
        path = self.folder / "Items.xlsx"
        book.save(path)
        row, = records(path, "4")
        self.assertEqual(row["quantity"], 0)
        self.assertEqual(row["review_missing"], ["extended"])
        self.assertEqual(row["formulas"], {"F6":"=1*0"})

    def test_schedule_respects_units(self):
        book = openpyxl.Workbook()
        for unit in ["LF","m"]:
            tab = book.create_sheet(unit)
            tab.append(["Reach","From Node","To Node",f"Length ({unit})","Diameter (in)"])
            tab.append(["L1","A","B",42.2,24])
        path = self.folder / "Schedule.xlsx"
        book.save(path)
        row, = records(path)
        self.assertEqual((row["tab"],row["cells"],row["length_ft"]),("LF","A2:E2",42.2))

    def test_price_terms_and_page(self):
        path = self.pdf(["4.10\nCable\nLF\n$1,210.00", "4.11\nEquipment\nLS\nActual, minimum $90"])
        first, second = records(path,"4")
        self.assertEqual(first["rate"],"1210.00")
        self.assertIsNone(second["rate"])
        self.assertEqual(second["raw_rate"],"Actual, minimum $90")
        self.assertEqual(second["page"],2)

    def test_sheet_carry_and_boundary(self):
        path = self.pdf(["SHEET D-3 - TEST\nDepth 2 ft", '24" RCP from A to B (STA 0+10 to 1+00)\nSHEET D-4 - NEXT\nLength 8 ft'])
        data = list(records(path))
        profile, = (r for r in data if r["kind"] == "profile")
        self.assertEqual((profile["sheet"],profile["page"],profile["end"]),("D-3",2,"1+00"))
        self.assertEqual(data[-1]["sheet"], "D-4")

    def test_image_only_warning(self):
        row, = records(self.pdf([""]))
        self.assertEqual(row["kind"],"warning")

    def test_cli_pagination(self):
        path = self.pdf(["3.15\nWalk\nSY\n$2.00\n3.16\nCurb\nLF\n$1.00"])
        result = subprocess.run([sys.executable,"-I","-B","-",str(path),"3","price","2","1"],
            input=Path("engineering_records.py").read_text(),capture_output=True,text=True,check=True)
        self.assertEqual(json.loads(result.stdout)["item"],"3.16")
