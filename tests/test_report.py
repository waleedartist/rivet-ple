"""Synthetic fixtures exercise the report format without storing dev data."""

import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from experiments.report import report


def row(name, score, kind="ok", measured=True):
    return {
        "id": name,
        "score": score,
        "measured": measured,
        "kind": kind,
        "tokens": {"input": 1000, "cache": 200, "output": 100},
    }


class ReportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "analysis"

    def run_file(self, tasks, model="alpha", **kwargs):
        path = self.root / model
        path.mkdir()
        results = dict(model=model, tasks=tasks, judge_model="mock", **kwargs)
        (path / "results.json").write_text(json.dumps(results))
        return path

    def test_match_and_price(self):
        one = self.run_file(
            [row("a", 1), row("b", 0, "grader failed", False), row("c", 0, "harness")]
        )
        two = self.run_file([row("a", 0.65), row("b", 1)], model="beta", tasks_revision="rev2")
        rates = {m: {"input": 2, "cache": 1, "output": 5} for m in ("alpha", "beta")}
        report([one, two / "results.json"], self.out, rates)
        doc = (self.out / "report.md").read_text()
        self.assertIn("2/3 | 0.333333", doc)
        self.assertIn("Matched comparison over 1 task measured", doc)
        self.assertIn("0.0023 |", doc)
        self.assertIn("0.650000", doc)
        self.assertIn("tasks_revision differs", doc)
        self.assertIn("Unmeasured (grader failed)", doc)
        self.assertIn("Harness exception", doc)
        for name in ("score-vs-cost.svg", "failures.svg"):
            ET.parse(self.out / name)

    def test_proxy_does_not_double_count_cache(self):
        report([self.run_file([row("a", 0.5)])], self.out)
        self.assertIn("1,100 |", (self.out / "report.md").read_text())
        self.assertIn("cost proxy", (self.out / "score-vs-cost.svg").read_text())

    def test_replay_and_no_usage(self):
        one = self.run_file([row("a", 0, "artifact")], artifacts=True)
        two = self.run_file([dict(row("a", 0.2), tokens=None)], model="beta")
        report([one, two], self.out)
        self.assertIn("Artifact rejected", (self.out / "report.md").read_text())
        self.assertFalse((self.out / "score-vs-cost.svg").exists())

    def test_unmeasured_run(self):
        report([self.run_file([row("a", 0, "no reward", False)])], self.out)
        self.assertIn("No tasks measured", (self.out / "report.md").read_text())

    def test_invalid_data_and_destinations(self):
        one = self.run_file([row("a", 0.1)])
        for rates in ({}, {"alpha": {"input": 1}}):
            with self.assertRaises(ValueError):
                report([one], self.out, rates)
        with self.assertRaises(ValueError):
            report([one], self.root / "artifacts" / "out")
        with self.assertRaises(FileExistsError):
            report([one], one)
        for i, tasks in enumerate(([], [row("a", 2)], [row("a", 0), row("a", 1)])):
            with self.assertRaises(ValueError):
                report([self.run_file(tasks, model=str(i))], self.out)
        self.assertFalse(self.out.exists())
