"""Exercise real task-side checks on synthetic files only."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from inspect_outputs import inspect_output
from test_engine import make_run, completion


class Outputs(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "output").mkdir()
        self.path = self.root / "output" / "calc.py"

    async def command(self, cmd, timeout_sec):
        process = await asyncio.create_subprocess_exec(
            "bash", "-c", cmd, cwd=self.root, stdout=asyncio.subprocess.PIPE
        )
        out, _ = await asyncio.wait_for(process.communicate(), timeout_sec)
        return {"exit_code": process.returncode, "output": out.decode()}

    async def test_unchanged_starter_cannot_pass_review(self):
        self.path.write_text("pass\n")
        run = make_run(completion("Plan"), completion("Done"), completion("PASS"),
                       completion(name="write_file", path="output/calc.py", content="x = 42", append=False),
                       completion("Saved"), completion(name="read_file", path="output/calc.py"),
                       completion("PASS"))
        run.session.instruction = "Save the result in `output/calc.py`."
        run.session.exec = AsyncMock(side_effect=self.command)
        run.session.write_file.side_effect = lambda p, text, append: (self.root / p).write_text(text)
        self.assertEqual(await run.solve(), "Saved")
        self.assertEqual(self.path.read_text(), "x = 42")
        self.assertIn("No change", run.client.chat.completions.create.await_args_list[2].kwargs["messages"][1]["content"])

    async def test_missing_and_syntax_errors(self):
        run = make_run()
        run.session.exec = AsyncMock(side_effect=self.command)
        run.baseline = await run.snapshot(["output/calc.py"])
        self.assertEqual((await run.audit_files())[0], ["output/calc.py"])
        self.path.write_text("def bad(:\n")
        failed, report = await run.audit_files()
        self.assertTrue(failed)
        self.assertIn("syntax error", report)
        run.session.read_file = AsyncMock(side_effect=lambda p: (self.root / p).read_bytes())
        self.path.write_text("raise RuntimeError()")
        failed, report = await run.audit_files()
        self.assertEqual(failed, ["output/calc.py"])
        self.assertIn("crashes when run", report)
        self.path.write_text("print(42)")
        self.assertEqual((await run.audit_files())[0], [])

    async def test_scan_limits(self):
        self.path.symlink_to(self.root / "input")
        run = make_run()
        run.session.exec = AsyncMock(side_effect=self.command)
        self.assertEqual(await run.snapshot(["output/calc.py","/tmp/a","output/../a","input/file"]), {})

    def test_no_code_execution(self):
        mark = self.root / "marker"
        self.path.write_text(f"open({str(mark)!r}, 'w').close()")
        self.assertTrue(inspect_output(self.path)["ok"])
        self.assertFalse(mark.exists())
        self.path.write_text("# only comments\n")
        self.assertFalse(inspect_output(self.path)["ok"])
