"""Exercise the snippet without installing task-container packages."""

import io
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, patch

import inspect_sources as source


class SourcesTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def sample(self, suffix, text=""):
        path = self.folder / ("project inputs." + suffix)
        path.write_text(text, encoding="utf-8")
        return path

    def test_heredoc_cli_and_pagination(self):
        path = self.sample("CSV", 'Name,Load\n"zone, A",50\nshop,70\nZone B,80\n')
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-", str(path), "1", "1", "ZONE"],
            input=Path(source.__file__).read_text(),
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("[row 2] zone, A | 50", result.stdout)
        self.assertIn("start=2", result.stdout)
        self.assertNotIn("Zone B", result.stdout)
        self.assertIn("[row 4] Zone B | 80", source.inspect_source(path, 2, 1, "Zone"))

    def test_large_input_and_bad_limits(self):
        path = self.sample("ifc", "#80=IFCBEAM('Column');\n" + "a" * 20000 + "\n#81=IFCWALL();")
        out = source.inspect_source(path, 1, 100)
        self.assertLessEqual(len(out), source.MAX_CHARS)
        self.assertIn("More results", out)
        self.assertIn("[IFC line 3] #81=", source.inspect_source(path, query="ifcwall"))
        for start, limit in [(0, 1), (1, 0), (1, 101)]:
            with self.assertRaises(ValueError):
                source.inspect_source(path, start, limit)

    def test_excel_citations_preserve_formulas_and_zero(self):
        cells = [
            Obj(coordinate="A1", value=0),
            Obj(value=None),
            Obj(coordinate="C1", value="=A1*2"),
        ]
        sheet = Obj(title="Loads", sheet_state="visible", iter_rows=lambda: [cells])
        excel = MagicMock()
        excel.load_workbook.return_value.worksheets = [sheet]
        path = self.sample("xlsx")
        with patch.dict(sys.modules, openpyxl=excel):
            out = source.inspect_source(path, query="A1*2")
        excel.load_workbook.assert_called_once_with(
            path, read_only=True, data_only=False, keep_links=False
        )
        excel.load_workbook.return_value.close.assert_called_once()
        self.assertIn("[sheet 'Loads', row 1] A1: 0 | C1: =A1*2", out)

    def test_pdf_text_and_blank_pages(self):
        fitz = MagicMock()
        doc = fitz.open.return_value.__enter__.return_value
        doc.needs_pass = False
        page, scan = MagicMock(), MagicMock()
        page.get_text.return_value = "loads\nservice 320 kN"
        scan.get_text.return_value = ""
        doc.__iter__.return_value = [page, scan]
        with patch.dict(sys.modules, pymupdf=fitz):
            out = source.inspect_source(self.sample("pdf"))
        self.assertIn("[page 1, line 2] service 320 kN", out)
        self.assertIn("[page 2] No text layer", out)

    def test_dxf_layout_and_handle(self):
        attrs = {"insert": "(20, 10, 0)", "layer": "FEEDERS"}
        dxf = Obj(handle="F9", hasattr=attrs.__contains__, get=attrs.get)
        text = Obj(dxf=dxf, dxftype=lambda: "MTEXT", plain_text=lambda: "Main panel")
        layout = MagicMock()
        layout.name = "Model"
        layout.__iter__.return_value = [text]
        ezdxf = MagicMock()
        ezdxf.readfile.return_value = Obj(layouts=[layout], header={"$INSUNITS": 4})
        with patch.dict(sys.modules, ezdxf=ezdxf):
            out = source.inspect_source(self.sample("dxf"))
        self.assertIn("$INSUNITS=4", out)
        self.assertIn("[Model, handle F9] MTEXT layer=FEEDERS insert=(20, 10, 0) Main panel", out)

    def test_poppler_page_boundaries(self):
        proc = MagicMock()
        proc.stdout = io.StringIO("Detail 1\n\f\fDetail 3\n\f")
        proc.wait.return_value = 0
        with (
            patch.dict(sys.modules, pymupdf=None, fitz=None),
            patch.object(source.shutil, "which", return_value="/bin/pdftotext"),
            patch.object(source.subprocess, "Popen") as popen,
        ):
            popen.return_value.__enter__.return_value = proc
            out = source.inspect_source(self.sample("pdf"))
        self.assertIn("[page 2] No text layer", out)
        self.assertIn("[page 3, line 1] Detail 3", out)

    def test_missing_dependencies(self):
        with (
            patch.dict(sys.modules, pymupdf=None, fitz=None, ezdxf=None, openpyxl=None),
            patch.object(source.shutil, "which", return_value=None),
        ):
            for ext, hint in [("pdf", "pdftotext"), ("dxf", "ezdxf"), ("xlsx", "openpyxl")]:
                with self.assertRaisesRegex(ValueError, hint):
                    source.inspect_source(self.sample(ext))
