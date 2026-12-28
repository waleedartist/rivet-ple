"""Optional real-file round trips. Requires pymupdf, ezdxf and openpyxl, respectively."""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from inspect_outputs import inspect_output
from inspect_sources import inspect_source
from render_page import render


class FormatsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    @unittest.skipUnless(importlib.util.find_spec("pymupdf"), "needs pymupdf")
    def test_pdf_text_crop_and_structure(self):
        import pymupdf

        path = self.folder / "plan set.pdf"
        with pymupdf.open() as document:
            document.new_page(width=400, height=200)
            sheet = document.new_page(width=400, height=200)
            sheet.draw_rect((0, 0, 200, 200), fill=(0, 0, 1))
            sheet.draw_rect((200, 0, 400, 200), fill=(1, 0, 0))
            sheet.insert_text((30, 30), "Service 320 kN")
            document.save(str(path))
        source = inspect_source(path)
        self.assertIn("[page 1] No text layer", source)
        self.assertIn("[page 2, line 1] Service 320 kN", source)
        self.assertTrue(inspect_output(path)["ok"])

        # Only the right half of the second sheet is red.
        image = Path(render(str(path), 2, [0.5, 0, 1, 1]))
        self.addCleanup(image.unlink, missing_ok=True)
        self.assertTrue(image.read_bytes().startswith(b"\xff\xd8"))
        pix = pymupdf.Pixmap(str(image))
        self.assertEqual((pix.width, pix.height), (1800, 1800))
        red, green, blue = pix.pixel(900, 900)
        self.assertGreater(red, 240)
        self.assertLess(max(green, blue), 15)
        # The bridge combines stderr and stdout and needs just the path.
        snippet = Path(__file__).resolve().parents[1] / "render_page.py"
        output = subprocess.run(
            [sys.executable, "-I", "-B", "-", str(image), "1", "[0,0,1,1]"],
            input=snippet.read_text(),
            text=True,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ).stdout.strip()
        self.assertRegex(output, r"^/tmp/rivet-[a-zA-Z0-9_-]+\.jpg$")
        self.addCleanup(Path(output).unlink, missing_ok=True)
        self.assertTrue(Path(output).is_file())
        with self.assertRaises(ValueError):
            render(str(path), 3, [0, 0, 1, 1])
        with self.assertRaises(ValueError):
            render(str(path), 2, [0, 0, 1.1, 1])
        path.write_bytes(path.read_bytes().split(b"%%EOF")[0])
        self.assertFalse(inspect_output(path)["ok"])

    @unittest.skipUnless(importlib.util.find_spec("ezdxf"), "needs ezdxf")
    def test_dxf_layer_units_and_structure(self):
        import ezdxf

        path = self.folder / "layout.dxf"
        document = ezdxf.new("R2010")
        document.units = 4
        document.layers.add("FEEDERS")
        layout = document.modelspace()
        layout.add_line((10, 20), (35, 60), dxfattribs={"layer": "FEEDERS"})
        note = layout.add_mtext("Main panel", dxfattribs={"layer": "FEEDERS"})
        document.saveas(str(path))
        source = inspect_source(path)
        self.assertIn("$INSUNITS=4", source)
        self.assertIn("LINE layer=FEEDERS start=(10.0, 20.0, 0.0)", source)
        self.assertIn(f"[Model, handle {note.dxf.handle}] MTEXT", source)
        self.assertIn("Main panel", source)
        self.assertTrue(inspect_output(path)["ok"])
        path.write_bytes(path.read_bytes().rstrip()[:-3])
        self.assertFalse(inspect_output(path)["ok"])

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "needs openpyxl")
    def test_xlsx_cell_citations_formula_and_errors(self):
        import openpyxl

        path = self.folder / "loads.xlsx"
        book = openpyxl.Workbook()
        self.addCleanup(book.close)
        sheet = book.create_sheet("Loads")
        sheet["B4"], sheet["C4"] = 0, "=B4*2"
        book.save(path)
        source = inspect_source(path, query="B4")
        self.assertIn("[sheet 'Loads', row 4] B4: 0 | C4: =B4*2", source)
        result = inspect_output(path)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["sheets"], 2)
        self.assertEqual(result["formulas"], 1)
        self.assertEqual(result["uncached"], 1)
        sheet["C4"] = "=#REF!*2"
        book.save(path)
        result = inspect_output(path)
        self.assertFalse(result["ok"])
        self.assertIn("C4", str(result["errors"]))
