"""Read PLE eval/run.py results offline and compare matched tasks."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from dataclasses import dataclass
from html import escape
from pathlib import Path
from statistics import mean

TASK_COUNT = 29
OUTCOMES = (
    "Unmeasured",
    "Artifact rejected",
    "Harness exception",
    "Zero score",
    "Partial credit",
    "Full credit",
)
COLORS = ("#627388", "#813C6A", "#B3383C", "#C35E2E", "#20689B", "#007963")


def number(value):
    return type(value) in (float, int) and math.isfinite(value) and value >= 0


def task_count(n):
    return f"{n} task" if n == 1 else f"{n} tasks"


def label(value):
    return escape(" ".join(str(value or "unknown").split())).replace("|", "&#124;")


@dataclass
class Run:
    name: str
    meta: dict
    tasks: dict

    @staticmethod
    def read(path, index):
        file = path / "results.json" if path.is_dir() else path
        meta = json.loads(file.read_text(encoding="utf-8"))
        if (
            not isinstance(meta, dict)
            or not isinstance(meta.get("tasks"), list)
            or not meta["tasks"]
        ):
            raise ValueError(f"{file} needs a nonempty eval/run.py tasks list")
        tasks = {}
        for row in meta["tasks"]:
            task = row.get("id") if isinstance(row, dict) else None
            if not isinstance(task, str) or not task or task in tasks:
                raise ValueError(f"{file} contains a missing or duplicate task ID")
            if (
                type(row.get("measured")) is not bool
                or not number(row.get("score"))
                or row["score"] > 1
            ):
                raise ValueError(f"{file} has invalid score or measurement status for {task}")
            if not row["measured"] and row["score"]:
                raise ValueError(f"{file} has nonzero score for unmeasured task {task}")
            tasks[task] = row
        return Run(f"R{index}", meta, tasks)

    def measured(self):
        return {task for task, row in self.tasks.items() if row["measured"]}

    def usage(self, ids):
        """PLE omits zero token fields. Require both input and output for comparisons."""
        if not ids or self.meta.get("artifacts"):
            return None
        total = Counter()
        for task in ids:
            tokens = self.tasks[task].get("tokens")
            if not isinstance(tokens, dict) or not {"input", "output"} <= tokens.keys():
                return None
            counts = {k: tokens.get(k, 0) for k in ("input", "cache", "output")}
            if (
                any(type(n) is not int or n < 0 for n in counts.values())
                or counts["cache"] > counts["input"]
            ):
                return None
            total.update(counts)
        return {k: v / len(ids) for k, v in total.items()}


def outcome(row):
    if not row["measured"]:
        return OUTCOMES[0]
    if row.get("kind") == "artifact":
        return OUTCOMES[1]
    if row.get("kind") == "harness":
        return OUTCOMES[2]
    return OUTCOMES[3 if row["score"] == 0 else 5 if row["score"] == 1 else 4]


def cost(tokens, rates, model):
    if rates is None:
        return tokens["input"] + tokens["output"]
    rate = rates.get(model) if isinstance(rates, dict) else None
    if not isinstance(rate, dict) or not all(
        number(rate.get(k)) for k in ("input", "cache", "output")
    ):
        raise ValueError(
            f"Expected input, cache and output USD rates per million tokens for {model}"
        )
    return (
        sum(rate[k] * n for k, n in dict(tokens, input=tokens["input"] - tokens["cache"]).items())
        / 1e6
    )


def text(x, y, content, size=15, anchor="start", weight=400):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
        f'font-weight="{weight}">{escape(str(content))}</text>'
    )


def svg(title, subtitle, parts, height=432):
    return "\n".join(
        [
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {height}" '
                f'font-family="Arial, sans-serif" fill="#152D40">'
            ),
            f"<title>{escape(title)}</title>",
            '<rect width="100%" height="100%" fill="white"/>',
            text(30, 44, title, 26, weight=700),
            text(30, 73, subtitle),
            *parts,
            "</svg>",
        ]
    )


def breakdown(run):
    counts = Counter(map(outcome, run.tasks.values()))
    parts = []
    for i, (category, color) in enumerate(zip(OUTCOMES, COLORS)):
        y = 102 + 46 * i
        n = counts[category]
        parts.extend(
            [
                text(30, y + 19, category, 16),
                f'<rect x="215" y="{y}" width="590" height="26" fill="#EDF1F5"/>',
                f'<rect x="215" y="{y}" width="{590 * n / len(run.tasks)}" height="26" fill="{color}"/>',
                text(850, y + 19, n, 17, "end", 700),
            ]
        )
    parts.append(
        text(
            30,
            401,
            "Artifact and harness errors take precedence over score bands. Partial credit means a score between 0 and 1.",
        )
    )
    return svg(
        f"Task outcomes for {run.name}",
        f"{task_count(len(run.tasks))} listed out of {TASK_COUNT} public tasks",
        parts,
    )


def scatter(points, matched, unit):
    # Keep labels in a separate legend so close scores remain legible.
    ceiling = max(p[1] for p in points) * 1.1 or 1
    parts = [
        text(64, 109, "Mean score", 14, weight=700),
        text(645, 108, "Run     Score        Cost per task", 14, weight=700),
    ]
    for i in range(5):
        y = 356 - 57 * i
        parts.extend(
            [
                f'<path d="M64 {y}h540" stroke="#D6DFE5"/>',
                text(54, y + 5, f"{i / 4:.2f}", 14, "end"),
                text(64 + 135 * i, 379, f"{ceiling * i / 4:.3g}", 14, "middle"),
            ]
        )
    for i, (name, x, score) in enumerate(points):
        y, color = 136 + 28 * i, COLORS[(i + 4) % len(COLORS)]
        parts.extend(
            [
                f'<circle cx="{64 + x * 540 / ceiling}" cy="{356 - 228 * score}" r="7" fill="{color}" fill-opacity=".8"><title>{name}</title></circle>',
                f'<circle cx="630" cy="{y - 5}" r="6" fill="{color}"/>',
                text(645, y, name),
                text(695, y, f"{score:.3f}"),
                text(865, y, f"{x:,.5g}", anchor="end"),
            ]
        )
    parts.append(text(335, 410, unit, 15, "middle", 700))
    return svg(
        "Score versus inference cost",
        f"Mean over {task_count(matched)} measured in every run. {unit}.",
        parts,
        max(432, 145 + len(points) * 28),
    )


def report(paths, out, rates=None):
    runs = [Run.read(path, i) for i, path in enumerate(paths, 1)]
    matched = set.intersection(*(r.measured() for r in runs))
    unit = (
        "Estimated USD per task"
        if rates is not None
        else "Input + output tokens per task (cost proxy)"
    )
    lines = [
        "# PLE development results",
        "",
        f"Means include all listed rows, counting unmeasured rows as zero. Subsets of the {TASK_COUNT} tasks are exploratory.",
        "",
        "| Run | Folder | Model | Judge | Revision | Measured / listed | Mean |",
        "|---|---|---|---|---|---:|---:|",
    ]
    for r, path in zip(runs, paths):
        fields = [label(r.meta.get(key)) for key in ("model", "judge_model", "tasks_revision")]
        folder = path.name if path.is_dir() else path.parent.name
        avg = mean(row["score"] for row in r.tasks.values())
        lines.append(
            f"| {r.name} | {label(folder)} | {' | '.join(fields)} | {len(r.measured())}/{len(r.tasks)} | {avg:.6f} |"
        )
    for key in ("judge_model", "tasks_revision"):
        values = {r.meta.get(key) for r in runs}
        if len(values) != 1 or not all(values):
            lines.extend(["", f"**Check comparability.** {key} differs or is missing."])
    lines.extend(
        [
            "",
            f"## Matched comparison over {task_count(len(matched))} measured in every run",
            "",
            unit,
            "",
        ]
    )
    points = []
    if matched:
        lines += [
            "| Run | Score | Input | Cached within input | Output | Cost |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for r in runs:
            avg = mean(r.tasks[k]["score"] for k in matched)
            usage = r.usage(matched)
            cells = "— | — | — | —"
            if usage:
                x = cost(usage, rates, r.meta.get("model"))
                points.append((r.name, x, avg))
                cells = " | ".join(f"{v:,.2f}" for v in usage.values()) + f" | {x:,.6g}"
            lines.append(f"| {r.name} | {avg:.6f} | {cells} |")
    else:
        lines.append("No tasks measured in every run.")
    if len(points) != len(runs):
        lines.extend(["", "Omitted cost points lack matched usage or come from artifact replay."])
    if points:
        lines.extend(["", "![Matched scores and cost](score-vs-cost.svg)"])
        if rates is not None:
            lines.extend(
                [
                    "",
                    "Rates used in USD per million tokens, excluding judge calls and infrastructure",
                    "",
                    "| Run | Uncached input | Cached input | Output |",
                    "|---|---:|---:|---:|",
                ]
            )
            for r in runs:
                if r.usage(matched):
                    rate = rates[r.meta["model"]]
                    lines.append(
                        f"| {r.name} | {rate['input']} | {rate['cache']} | {rate['output']} |"
                    )
    lines.extend(
        [
            "",
            "## Outcomes",
            "",
            "![First run outcomes](failures.svg)",
            "",
            "Review grader feedback and trajectories before assigning causes. Unmeasured rows have no graded score.",
            "",
            "| Task | " + " | ".join(r.name for r in runs) + " |",
            "|---|" + "---|" * len(runs),
        ]
    )
    for task in sorted(set.union(*(set(r.tasks) for r in runs))):
        cells = []
        for r in runs:
            row = r.tasks.get(task)
            if not row:
                cells.append("—")
            elif not row["measured"]:
                cells.append(f"Unmeasured ({label(row.get('kind'))})")
            else:
                cells.append(f"{row['score']:.4f} · {outcome(row)}")
        lines.append(f"| {label(task)} | " + " | ".join(cells) + " |")

    if any(p.lower() == "artifacts" for p in out.resolve().parts):
        raise ValueError("Write the report outside artifacts/")
    out.mkdir(parents=True, exist_ok=False)
    (out / "failures.svg").write_text(breakdown(runs[0]), encoding="utf-8")
    if points:
        (out / "score-vs-cost.svg").write_text(
            scatter(points, len(matched), unit), encoding="utf-8"
        )
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "runs",
        type=Path,
        nargs="+",
        help="Run directories or results.json files, primary run first",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="New output directory outside the entry"
    )
    parser.add_argument(
        "--rates", type=Path, help="Model rates in USD per million input, cache and output tokens"
    )
    args = parser.parse_args()
    try:
        rates = json.loads(args.rates.read_text(encoding="utf-8")) if args.rates else None
        if args.rates and not isinstance(rates, dict):
            raise ValueError("Supply a JSON object keyed by model name")
        report(args.runs, args.out, rates)
    except (OSError, ValueError) as err:
        parser.error(str(err))
