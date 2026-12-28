# Compare PLE development runs

Run this from the entry root with one or more completed or interrupted PLE run
directories. Each must contain `results.json` from Google's `eval/run.py`.
Place the primary run first. Choose a new output directory outside the entry
to keep the evaluated source tree unchanged.

```sh
python3 experiments/report.py --out ../analysis ../ple/runs/run-a ../ple/runs/run-b
```

* `report.md` compares model, judge, dataset revision, coverage, scores and
  per-task outcomes. Each run mean includes unmeasured rows as zeros. The
  matched comparison only includes IDs measured in every run. Check for all
  29 tasks, a common judge and a common dataset revision before drawing
  conclusions.
* `failures.svg` groups outcomes for the first run. Use the task table and
  verifier feedback to investigate specific causes. A partial score alone
  cannot distinguish a calculation error from a missing deliverable.
* `score-vs-cost.svg` plots matched mean scores against mean reported input
  plus output tokens. Runs with incomplete token counts or artifact replays
  are omitted. With no usable points the chart is skipped.

For estimated dollars, add `--rates ../rates.json`. Use a JSON object keyed
by each exact `model` in the results. Each value must be an object with
numeric `input`, `cache` and `output` prices in USD per million tokens.
The tool subtracts cache reads from total input before applying the uncached
rate. Estimates cover recorded harness usage only. They exclude judge calls,
discarded retries, infrastructure and any tiered pricing.

For scaling experiments, run the same model at multiple budgets with a
fixed judge and task set. Compare incremental score gains against added cost.
Repeat with another model family. Verify any apparent plateau with repeated
runs before describing it in the writeup.
