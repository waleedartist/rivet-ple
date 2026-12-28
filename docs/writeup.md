# Rivet submission working notes

This is a draft for the Kaggle editor. Copy it outside the measured repository before filling in results. Replace every bracketed prompt with measured evidence. The synthetic probe is a development diagnostic and cannot stand in for a public task.

**Commit** [40-character SHA of the final commit containing artifacts]

**Project Links** [GitHub repository URL and pinned commit URL]

## Engineering evidence in an autonomous agent

[Lead with the strongest measured result. Name the model, judge, dataset revision, task count, mean score and per-task cost. Identify the most important limitation.]

Rivet separates producing a deliverable from checking it. A planner identifies the controlling project records and requested output paths. A worker uses the offline task environment to calculate and write the files. A fresh reviewer sees the original task, plan, worker summary, recent calculator inputs and results, and a structural report. The reviewer can inspect the project independently and return findings for up to two repairs. All three roles share a single model. Their mistakes can therefore be correlated.

![Architecture](architecture.svg)

The calculator checks unit compatibility and arithmetic. File checks look for missing paths, empty files, broken references and malformed packages. These checks have a specific blind spot. A pressure written with the wrong area can have valid pressure units and pass a file integrity check. The review step asks the model to trace inputs back to the source and repeat a controlling calculation.

## Failure analysis and experiments · 25 points

[Add a figure covering all 29 tasks. Label unmeasured runs separately. Identify causes from actual traces and grader feedback, rather than inferring them from scores. Show two concrete failures. For each, identify the first wrong action, its effect and the result of a controlled change. Include one unsuccessful idea.]

A useful control holds the model, judge, dataset revision and call cap fixed while changing the repair allowance. Track how often a requested correction actually improved the score, changed nothing or introduced a new error. A zero-repair configuration still runs the review, so it measures the effect of acting on feedback.

## Engineering reasoning · 25 points

[Choose one real public task. Compare Rivet's actions with a licensed engineer's workflow. Explain the governing revision, key source location, calculation, units, independent numerical check and resulting design decision. Identify where an engineer would have stopped or escalated the issue. Accurately attribute the reference workflow and avoid implying a professional review unless one took place.]

## Cross-model comparison · 15 points

[Insert a table comparing at least two models on the 29 tasks. Include measured coverage, mean score, cached and uncached input, output tokens and cost. Describe an improvement that transferred and one that did not. Document any difference between the model used to produce artifacts and the final target.]

## Efficiency and scaling · 20 points

[Add the score versus cost figure from multiple runs. Give prices, pricing date, observed token use, uncertainty and any exclusions. Identify the first budget where added compute stopped helping, or state that the observed range did not demonstrate a plateau.]

## Clarity and visuals · 15 points

[Use the cover in the Media Gallery. Include the architecture, score versus cost and failure figures. Define unfamiliar engineering terms, remove working instructions and verify the 2,000-word limit. Make sure the final entry is submitted rather than saved as a draft.]
