# Run the public benchmark

## 1. Prepare the host

Use a Linux x86-64 machine with local Docker, Git, Bash and uv. The official [evaluation guide](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/eval/README.md) budgets up to **6 CPUs and 16.25 GB available to Docker** for one trial. A practical target is 8 CPUs, 32 GB RAM and 80 GB or more of free SSD space to leave room for Docker images, project data and trial logs. Actual storage needs vary. The runner uses one trial at a time. At six hours per problem, 29 tasks could take up to 174 agent hours, plus setup, retries and grading.

Extract the portable archive and work from its `rivet` folder. Keep the neighboring `ple` folder. If you transferred only the Rivet Git repository, setup fetches the pinned Google kit in the parent folder. Do not run from inside the kit itself.

```bash
docker info --format '{{.NCPU}} CPUs and {{.MemTotal}} bytes RAM'
df -h .
git status --short
./run.sh setup
./run.sh test
./run.sh validate
```

Setup installs Harbor 0.20.0 with websockets in `../.rivet-harbor`. It uses Google Research PLE commit `40357c967e22240509792623c54ffd4a61e044d3`. Check for organizer updates before final evaluation.

## 2. Configure access outside Git

1. Sign in to [Hugging Face](https://huggingface.co/datasets/google/physical-engineerings-last-exam), review and accept the dataset terms and obtain a read token. Do not distribute the dataset with the entry.
2. Use an OpenAI-compatible proxy serving the target and judge models. For Google Cloud, enable Vertex AI, configure billing and application default credentials, then follow the [official model guide](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/docs/models.md). Confirm model access and spending limits first. Local inference and judging may be billed. The default judge uses the Claude Opus 5.5 judge route. Record any different judge.
3. Set real secrets only in the process environment or a protected file **one directory above** the entry named `local.env`. Use one assignment per line. The script passes this file directly to the official kit, without shell evaluation.

```text
HF_TOKEN=<read token>
MODEL_PROXY_URL=http://localhost:4000
MODEL_PROXY_KEY=<proxy secret>
```

Use `chmod 600 ../local.env`. An optional separate judge needs `JUDGE_BASE_URL`, `JUDGE_API_KEY` and `JUDGE_MODEL`. For the included Vertex proxy, run `../ple/kit/model_proxy/start.sh` in a separate terminal with `VERTEXAI_PROJECT` and the same `MODEL_PROXY_KEY` exported. This script reads the shell environment directly. Keep the proxy reachable from Docker and restrict access from other networks. Keep credentials out of the submission, screenshots and experiment output.

## 3. Check and measure

```bash
./run.sh check
./run.sh pilot
./run.sh full
```

* The check builds the image and tests model access, startup, a file task, MCP and cancellation. An initial warning about missing artifacts is expected. Resolve other problems first.
* The pilot runs one checks-based routing task and uses `--no-export`. Inspect cost, completion, logs and generated geometry before scaling.
* The full run evaluates all 29 tasks. It writes **real** outputs to `artifacts/` and the run directory in `../ple/runs/`. It can update previous exports. Preserve any prior work in Git first. Check for 29 measured tasks with no unusable artifacts. A score of zero and a missing measurement are different.
* To recover a judge failure, run the official regrade command from `../ple` with the actual run path, for example `uv run python eval/run.py --regrade runs/RUN --env-file ../local.env`. Review its export report. To replace only missing trials use `uv run python eval/run.py ../rivet --tasks ID1,ID2 --trials 1 --env-file ../local.env` on the identical source tree. Never hand-edit the exported manifest.

## 4. Compare without changing the target

Before exporting the final target, run comparisons if budget permits. These commands each run the entire public set and can incur substantial costs. Each creates a separate sibling clone of the current **committed** source and uses `--no-export` so comparison runs do not replace the target's outputs.

```bash
./run.sh compare claude-opus-5-5 180
./run.sh compare gemini-3.8-flash 60
./run.sh compare gemini-3.8-flash 120
```

Use the 180-call target run as the primary series. Compare matched tasks and measured token use with [experiments/report.py](../experiments/README.md). Keep dataset revision and judge fixed. Add real prices for dollar estimates. The call cap alone does not determine cost.

## 5. Freeze and submit

```bash
./run.sh artifacts
git status --short
git add -- artifacts/
git diff --cached --stat
git commit -m "Add measured development artifacts"
./run.sh check
git rev-parse HEAD
```

Review the staged files before committing. Make sure the last check reports **ready to submit**. The manifest binds artifacts to the source. Keep reports, writeup edits and pricing files outside the measured tree. If source changes, regenerate matching artifacts. Push only the entry to GitHub, link its exact 40-character commit in the [Kaggle Writeup](https://www.kaggle.com/competitions/physical-engineerings-last-exam), and verify that the writeup is submitted. A private entry requires the competition GitHub app during evaluation and public release at close.
