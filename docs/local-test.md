# What was tested locally

The offline test suite creates synthetic files and uses a simulated model endpoint. It exercises tool execution, real document parsing, repair logic, WebSocket messages, cancellation and report generation. Run it with `./run.sh test`.

A separate probe used **real local inference** on an Apple silicon Mac. The model was [MLX Community Qwen3 1.7B 4-bit](https://huggingface.co/mlx-community/Qwen3-1.7B-4bit/tree/3b1b1768f8f8cf8351c712464f906e86c2b8269e) at revision `3b1b1768f8f8cf8351c712464f906e86c2b8269e`, via mlx-lm 0.32.2 with thinking disabled. The model had to calculate average pressure, write a numeric text file, check the file, and return a response with units. This probe invokes the same solve function as the server, using a virtual task workspace without shell execution.

| Sample | Input | Expected file | Workflow | Model calls | Final check |
|---|---|---:|---|---:|---|
| A | 52 kN over 0.4 m² | 130 | Worker only | 5 | Pass |
| B | 96 kN over 1.5 m² | 64 | Worker only | 5 | Pass |
| A | 52 kN over 0.4 m² | 130 | Plan, work and review | 13 | Pass |
| B | 96 kN over 1.5 m² | 64 | Plan, work and review | 9 | Pass |

The checks require the correct digits in the file, at least one successful file inspection, and a final response containing the expected number and kPa. The short path had a nine-call limit. The long path allowed 28 calls and one repair.

Earlier iterations produced the wrong number even when the file existed. A calculator example appeared to anchor the small model to example values. A separate trial copied the time budget into the final response. The current interface accepts simple assignments with units and provides budget reminders only near the limit. Repeated identical batches are suppressed. These are **development cases used for debugging**, so the final passes are regression checks. They say nothing about unseen tasks, authentic project competency or Gemini performance.

## Reproduce on Apple silicon

From the entry directory, run this in a separate terminal. It downloads approximately 1 GB of local model weights on first use. For the exact revision, supply the path to a local snapshot of the linked model instead of the model name.

```bash
uv run --no-project --python 3.12 --with mlx-lm==0.32.2 mlx_lm.server \
  --model mlx-community/Qwen3-1.7B-4bit --host 127.0.0.1 --port 53421 \
  --chat-template-args '{"enable_thinking": false}'
```

Run each probe from another terminal in the same repository. The optional Hermes template reminder is specific to this local endpoint. It is disabled in the submitted configuration.

```bash
for options in "" "--variant" "--thorough" "--thorough --variant"; do
  HERMES_TOOLS=1 uv run --no-project --python 3.12 --with-requirements requirements.txt \
    python experiments/local_probe.py $options
done
```

Use Bash for that loop. Stop the server with Ctrl+C. For the official evaluation use the [host runbook](runbook.md).
