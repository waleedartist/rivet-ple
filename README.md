# Rivet | Engineering checks for model-guided work

Rivet routes project instructions to a general tool loop or one of five Python workflows. An evaluator supplies the model through the PLE protocol. The submission target is `google-cloud/gemini-4-hydrogen`. We have no Gemini score.

## Development evidence

The unpacked [artifacts](artifacts/) are outputs of local PLE trials with a four-bit Qwen3 4B Instruct 2507 model. The same model judged the two document tasks. The offline artifact review recognized five of 29 tasks. A reviewer should distinguish these exploratory local grades from organizer scoring.

|Workflow|Model choice|Checks and limitations|
|---|---|---|
|Campus|Objective|IFC layout search and STEP readback within an assumed topology|
|Cooling|Refinement order|Workbook and CAD consistency, unresolved LAB savings|
|Electrical|Relevant requirements|Symbol matching and bill arithmetic, disputed equipment quantities|
|Drainage|Review steps|Estimate reconciliation and conditional memo|
|Soil|Review steps|Moisture and dry density limits, source traceability still open|

The other 24 tasks have no exports in this snapshot. The two-model comparison covers campus, cooling and electrical only. Four outputs precede a repair isolated to the soil report writer. The last output uses the repaired writer. The manifest preserves local run metadata. This clean distribution snapshot omits private development history. The generated manifest contains the original run identifiers.

## General worker checks

Projects that match no specialist use the general worker. After a local trial with Gemma 4 12B, it now keeps up to eight drawing views in context, stops reopening the same view after three attempts, runs delivered Python scripts on a disposable copy of the project, and sends crashes, outlines and unfinished responses back for repair. A clean exit does not establish that the engineering is correct. The five exports predate these changes, which do not touch the specialist workflows that produced them.

## Reproduction

Use the [Google PLE kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3). From its root, with this repository checked out alongside it as rivet-ple, review exports offline with `python -m kit artifacts ../rivet-ple`. For software tests in an environment with the pinned dependencies installed, run `python -m unittest discover -s tests` from this repository. The included local tests simulate model traffic.

For local open-weight trials use a separate working copy, set model_api to openai-compatible/default_model, set model_base_url to the local development endpoint and RIVET_MODE to development in the harness environment. Supply connection credentials externally. Use the kit's --model-base-url override for a local address reachable from Docker. Keep judge settings separate. Run eval/run.py with the selected task IDs, one trial and one attempt. The original development runs used prebuilt task images, the a10b6d1b5653 dataset revision and sequential execution. Model inference ran via MLX on a 16 GB Mac. Routing depends on task language and file conventions. Generalization to unseen layouts is unproven.

The full kit check requires a configured model endpoint. The earlier revision e0930b5 passed it for `google-cloud/gemini-4-hydrogen` using synthetic tasks only. The general worker changed after that check. Cloud services can incur charges. Do not include keys or source task bundles in the repository.

## Credit and licensing

The WebSocket bridge and build recipe derive from the [Google Research starter](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3/sample_submissions/plan-verify). See [NOTICE](NOTICE) and [Apache 2.0](LICENSE). Original documentation is offered under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The docs folder contains early development notes including an unused Writeup template. It is not the competition report. AI assistance was used in development and documentation.

## Public snapshot

Optional trajectory logs can contain original task instructions and are excluded from this public snapshot. All five graded deliverables, final messages and the kit manifest are unchanged. The kit's synthetic model, file-write and MCP tests were exercised separately with local Qwen3 4B. This does not establish compatibility with the sponsored endpoint.
