"""Rivet: plan, execute, audit and repair within one PLE task."""

import asyncio
import json
import os
import re
from time import monotonic

import openai

import completeness
import prompts
import taskbridge
from tools import Toolbox, clip, script

CONTEXT = re.compile(
    r"context.?length|context.?window|prompt is too long|exceed.{0,40}tokens", re.IGNORECASE
)
IMAGE = re.compile(
    r"image_url|image input|multimodal|image format|unsupported image", re.IGNORECASE
)


def trim(messages, force=False):
    """Keep the task, plan, tool-call pairs and signed provider fields intact."""
    size = sum(
        len(str(m.get("content", ""))) for m in messages if isinstance(m.get("content"), str)
    )
    changed = False
    # Sheets are often opened one per turn. Dropping them too early causes endless re-reading.
    keep_images = 0 if force else 8
    for m in reversed(messages[2:]):
        if m["role"] == "user" and isinstance(m["content"], list):
            if keep_images:
                keep_images -= 1
            else:
                m["content"] = "Drawing omitted. Reinspect if needed, or use text or bash."
                changed = True
    for m in messages[2 : None if force else -5]:
        if size < 180000 and not force:
            break
        if m["role"] == "tool" and len(m["content"]) > 1200:
            size -= len(m["content"]) - 1050
            m["content"] = clip(m["content"], 1000)
            changed = True
    # Scripts in tool arguments may dominate context. Remove whole exchanges,
    # keeping tool replies with the corresponding assistant and provider signatures.
    size += sum(len(str(m["tool_calls"])) for m in messages if "tool_calls" in m)
    if (force and not changed) or size > 300000:
        starts = [i for i, m in enumerate(messages) if m.get("tool_calls")]
        if len(starts) > 1:
            end = starts[len(starts) // 2]
            messages[2:end] = [
                {
                    "role": "user",
                    "content": "Earlier exchanges omitted. Existing files persist. Recheck state before writing.",
                }
            ]
            changed = True
    return changed


def mark_cache(messages, model):
    if "claude" not in model.lower():
        return messages
    result = list(messages)
    for idx in {0, len(messages) - 1}:
        msg = messages[idx]
        if isinstance(msg.get("content"), str) and msg["content"]:
            result[idx] = {
                **msg,
                "content": [
                    {"type": "text", "text": msg["content"], "cache_control": {"type": "ephemeral"}}
                ],
            }
    return result


class Run:
    """Mutable state is private to a single WebSocket session."""

    def __init__(self, session, client, model):
        self.session, self.client, self.model = session, client, model
        self.tools = Toolbox(session, model.lower().startswith(("gemini", "claude", "gpt-4"))
                             or os.getenv("VISION_INPUT") == "1")
        self.calls = 0
        self.max_calls = max(1, int(os.getenv("MAX_CALLS", "180")))
        self.max_repairs = max(0, int(os.getenv("MAX_REPAIRS", "2")))
        self.tokens = int(os.getenv("MAX_OUTPUT_TOKENS", "24000"))
        self.baseline = {}
        self.script_runs = {}
        self.total = session.time_left()
        if self.total is None:
            self.total = 21600
        self.end = monotonic() + self.total - min(8, self.total * 0.05)

    def conversation(self, role, extra=""):
        context = (
            f"Working directory: {self.session.workdir}\n"
            f"Application servers: {json.dumps(list(self.tools.servers))}\n"
        )
        base = prompts.BASE
        if self.tools.vision:
            base += ("For drawing inputs list paths first, then use view_page on up to three "
                     "sheets per turn. Record dimensions and labels before viewing more. "
                     "Recheck small text with crops.\n")
        if self.tools.direct:
            base = base.replace(
                "For MCP use mcp_find, then request the exact tool schema.",
                "The MCP tools are available directly. Invoke them by name.",
            )
        # Local Qwen endpoints use the Hermes chat template. Small models can
        # emit raw JSON unless the template's call delimiters are reinforced.
        if os.getenv("HERMES_TOOLS") == "1":
            role += (
                "\nTool format: <tool_call> followed by one JSON object with name and arguments, "
                "then </tool_call>. Stop and wait for the tool response. Use one tool per turn. "
                "After all actions, reply with ordinary text."
            )
        return [
            {"role": "system", "content": base + context + role},
            {"role": "user", "content": self.session.instruction + extra},
        ]

    async def request(self, messages, worker, wrap, stop_at):
        """Retry only transport failures and requests that can be corrected."""
        waits = iter((2, 5, 15, 30, 60))
        trim(messages)
        while self.calls < stop_at:
            self.calls += 1
            try:
                reply = await self.client.chat.completions.create(
                    model=self.model,
                    messages=mark_cache(messages, self.model),
                    tools=self.tools.schemas(worker),
                    tool_choice="none" if wrap else "auto",
                    max_completion_tokens=self.tokens,
                )
            except openai.APIError as exc:
                status = getattr(exc, "status_code", None)
                if status == 400 and CONTEXT.search(str(exc)) and trim(messages, True):
                    continue
                if status == 400 and IMAGE.search(str(exc)) and self.tools.vision:
                    self.tools.vision = False
                    trim(messages, True)
                    continue
                delay = next(waits, None)
                if delay is None or (
                    status is not None and status < 500 and status not in (408, 409, 429)
                ):
                    raise
                await asyncio.sleep(delay)
                continue
            if reply.usage:
                usage = reply.usage
                await self.session.usage(
                    self.model,
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    getattr(usage.prompt_tokens_details, "cached_tokens", 0) or 0,
                )
            if reply.choices and reply.choices[0].finish_reason:
                return reply.choices[0]
            delay = next(waits, None)
            if delay is None:
                return None
            await asyncio.sleep(delay)
        return None

    async def phase(self, messages, worker, deadline, stop_at):
        """Deadlines are absolute so a slow request cannot consume the next phase."""
        reserve = min(150, max(0, deadline - monotonic()) * 0.12)
        fragments = ""
        empty = 0
        last_batch, repeats = None, 0
        views = {}
        while self.calls < stop_at and monotonic() < deadline:
            wrap = (
                repeats >= 2 or monotonic() >= deadline - reserve or self.calls == stop_at - 1
            ) and len(messages) > 2
            if wrap:
                messages.append(
                    {
                        "role": "user",
                        "content": "Budget almost exhausted. "
                        "Finish with an accurate response now. State any gaps.",
                    }
                )
            try:
                async with asyncio.timeout_at(deadline if wrap else deadline - reserve):
                    choice = await self.request(messages, worker, wrap, stop_at)
            except TimeoutError:
                if wrap or len(messages) == 2:
                    break
                continue
            if choice is None:
                break
            turn = choice.message.model_dump(exclude_none=True)
            calls = turn.get("tool_calls") or []
            if wrap or not calls:
                turn.pop("tool_calls", None)
                text = turn.get("content") or ""
                fragments += text
                if text:
                    messages.append(turn)
                if re.fullmatch(r'\s*\{\s*"name"\s*:\s*"pass"\s*\}\s*', text, re.IGNORECASE):
                    if not worker:
                        return "PASS"
                    if wrap or empty >= 2:
                        return ""
                    messages.append(
                        {
                            "role": "user",
                            "content": "You are the engineer. Return the requested final result with units, not a review.",
                        }
                    )
                    fragments = ""
                    empty += 1
                    continue
                if re.match(r'^\s*(?:<tool_call>|\{\s*"name"\s*:\s*"\w+"\s*,\s*"arguments")', text):
                    if wrap or empty >= 2:
                        return ""
                    # Some local endpoints surface proposed calls as plain text.
                    # The only fallback for plain text is local arithmetic. Never
                    # execute file, application or shell operations from text.
                    messages.pop()
                    if os.getenv("HERMES_TOOLS") == "1":
                        try:
                            proposal = json.loads(text)
                        except ValueError:
                            proposal = {}
                        if (
                            isinstance(proposal, dict)
                            and proposal.get("name") == "quantity"
                            and isinstance(proposal.get("arguments"), dict)
                        ):
                            args = proposal["arguments"]
                            result = await self.tools.call(
                                {"name": "quantity", "arguments": json.dumps(args)}, worker
                            )
                            messages.append(
                                {
                                    "role": "user",
                                    "content": "Local dimensional calculator result: "
                                    + result
                                    + "\nContinue the task with the actual tools.",
                                }
                            )
                            fragments = ""
                            empty += 1
                            continue
                    fragments = ""
                    empty += 1
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "No function executed. Wrap the JSON for exactly one function in "
                                "<tool_call> and </tool_call> tags. Start with <tool_call>."
                                if os.getenv("HERMES_TOOLS") == "1"
                                else "No functions were invoked. Use the function interface one call at a time. "
                                "Wait for the returned result before continuing."
                            ),
                        }
                    )
                    continue
                if (
                    worker
                    and not wrap
                    and empty == 0
                    and re.fullmatch(r"\s*[-+]?\d+(?:\.\d+)?(?:[Ee][-+]?\d+)?\s*", text)
                    and re.search(
                        r"\bwith (?:the |appropriate )?units\b",
                        self.session.instruction,
                        re.IGNORECASE,
                    )
                ):
                    messages.append(
                        {
                            "role": "user",
                            "content": "The task requests units. Return the answer with the correct units.",
                        }
                    )
                    fragments = ""
                    empty += 1
                    continue
                if wrap or (text.strip() and choice.finish_reason != "length") or empty >= 2:
                    return fragments.strip()
                empty += 1
                messages.append({"role": "user", "content": "Continue and finish the response."})
                continue
            if choice.finish_reason == "length":
                # Never execute a partial batch of writes or feed truncated JSON back to a provider.
                messages.append(
                    {"role": "user", "content": "Tool batch truncated. Retry in smaller pieces."}
                )
                continue
            fragments, empty = "", 0
            messages.append(turn)
            self.tools.deadline = deadline - reserve
            batch = json.dumps([call["function"] for call in calls], sort_keys=True)
            repeats = repeats + 1 if batch == last_batch else 0
            last_batch = batch
            for call in calls:
                if repeats:
                    content = (
                        "Duplicate call suppressed. Use the previous result. Try a different "
                        "verification method or finish now."
                    )
                elif views.get(key := json.dumps(call["function"], sort_keys=True), 0) >= 3:
                    content = (
                        "This view was already opened three times. Do not open it again. Use what "
                        "you recorded, choose a different crop, or write the deliverable now."
                    )
                else:
                    if call["function"]["name"] == "view_page":
                        views[key] = views.get(key, 0) + 1
                    content = await self.tools.call(call["function"], worker)
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
            if deadline - monotonic() < 90 or stop_at - self.calls <= 3:
                messages[-1]["content"] += (
                    f"\n[Phase remaining: {max(0, int(deadline - monotonic()))}s, "
                    f"{stop_at - self.calls} model calls]"
                )
            if self.tools.images:
                messages.append({"role": "user", "content": self.tools.images})
                self.tools.images = []
        return fragments.strip()

    async def snapshot(self, paths):
        if not paths:
            return {}
        try:
            result = await self.session.exec(script("output_state", *paths), timeout_sec=10)
            if result["exit_code"] or result.get("truncated") or result.get("timed_out"):
                return {}
            data = json.loads(result["output"])
            return {
                p: data[p] for p in paths
                if isinstance(data, dict) and isinstance(data.get(p), str)
                and re.fullmatch(r"missing|[0-9a-f]{64}", data[p])
            }
        except (KeyError, ValueError, TypeError, taskbridge.TaskError, TimeoutError):
            return {}

    async def audit_files(self):
        self.tools.deadline = self.end
        paths = list(dict.fromkeys(self.tools.outputs + list(self.baseline)))[:32]
        if not paths:
            return [], "No final file list registered. Locate the actual deliverables."
        try:
            raw = await self.tools.dispatch("check_files", {"paths": "\n".join(paths)}, False)
            rows = json.loads(raw)
            failed = [r["path"] for r in rows if not r["ok"]]
            current = await self.snapshot(list(self.baseline))
            unchanged = [p for p in self.baseline if current.get(p) == self.baseline[p]
                         and p not in failed]
            if unchanged:
                failed.extend(unchanged)
                raw += ("\nNo change from the starting workspace for " + ", ".join(unchanged)
                        + ". Confirm which paths are required. Write the requested files with "
                        "write_file or bash. A response in chat does not create files. "
                        "Leave reference files alone.")
            broken, notes = await self.audit_scripts([p for p in paths if p not in failed])
            return list(dict.fromkeys(failed + broken)), clip(notes + raw, 5000)
        except (ValueError, TypeError, KeyError, RuntimeError, taskbridge.TaskError):
            return [], "Automated file check unavailable. Inspect manually."

    async def audit_scripts(self, paths):
        """Run delivered scripts on a copy and look for outlines. Unknown is never a failure."""
        broken, notes = [], []
        for path in [p for p in paths if p.lower().endswith(".py")][:4]:
            try:
                data = await self.session.read_file(path)
                source = data.decode("utf-8-sig")
            except (taskbridge.TaskError, UnicodeDecodeError, TimeoutError):
                continue
            gaps = completeness.script_gaps(source)
            if gaps:
                broken.append(path)
                notes.append(f"{path} looks unfinished: " + "; ".join(gaps))
            row = self.script_runs.get((path, data))
            seconds = int(min(300, (self.end - monotonic()) * 0.15))
            if row is None and seconds >= 5:
                row = {"status": "unchecked", "detail": "Script check unavailable"}
                try:
                    result = await self.session.exec(
                        script("run_script", seconds, path), timeout_sec=seconds + 45)
                    if not result["exit_code"] and not result.get("timed_out"):
                        row = json.loads(result["output"])[0]
                        self.script_runs[path, data] = row
                except (KeyError, ValueError, TypeError, IndexError, taskbridge.TaskError, TimeoutError):
                    pass
            if row and row["status"] == "failed":
                broken.append(path)
                notes.append(f"{path} crashes when run. Fix it and run it again. {row['detail']}")
            elif row and row["status"] != "ok":
                notes.append(f"{path} was not run to completion. {row['detail']}")
        return broken, "".join(n + "\n" for n in notes)

    async def workflow(self):
        if self.total > 30:
            await self.tools.discover()
        thorough = self.total >= 900 and self.max_calls >= 12
        plan = ""
        if thorough:
            # Hints only. Do not infer arbitrary absolute paths from task text.
            candidates = re.findall(
                r"(?<![\w./-])(?:\./)?((?:outputs?|deliverables)/"
                r"(?:[\w-]+/)*[\w.-]+\.[a-zA-Z0-9]{1,8})(?![\w/-])",
                self.session.instruction,
            )
            self.baseline = await self.snapshot(list(dict.fromkeys(candidates))[:12])
            plan = await self.phase(
                self.conversation(prompts.PLAN),
                False,
                self.end - self.total * 0.89,
                max(3, self.max_calls // 10),
            )
        work = self.conversation(prompts.WORK)
        if self.baseline:
            work[0]["content"] += (
                "\nPossible deliverable paths found in the request: " + ", ".join(self.baseline)
                + ". Verify against the user request. Save required outputs in the workspace "
                "before review. Code in the response alone is not a saved file."
            )
        if plan:
            work[1]["content"] = (
                "Planning notes (verify independently):\n"
                + plan
                + "\n\nOriginal task, which takes priority:\n"
                + self.session.instruction
            )
        deadline = self.end - self.total * 0.28 if thorough else self.end
        cap = int(0.68 * self.max_calls) if thorough else self.max_calls
        summary = await self.phase(work, True, deadline, cap)
        if not thorough:
            if self.tools.outputs:
                failed, report = await self.audit_files()
                if failed and self.calls < cap and self.end - monotonic() > 5:
                    work.append(
                        {
                            "role": "user",
                            "content": "The output check failed. Create or repair the missing outputs now, "
                            "then verify them and give the requested final response.\n" + report,
                        }
                    )
                    summary = await self.phase(work, True, self.end, cap)
                    failed, _ = await self.audit_files()
                if failed:
                    return "Output checks failed: " + ", ".join(failed)
            return summary
        if summary:
            self.session.final_message = summary

        for step in range(self.max_repairs + 1):
            if self.end - monotonic() < 15 or self.calls >= self.max_calls:
                break
            failed, report = await self.audit_files()
            promised = completeness.message_gaps(summary)
            if promised:
                failed = failed + ["final response"]
                report += ("\nThe response describes work as still to come: " + "; ".join(promised)
                           + ". Do that work now, or state plainly why it cannot be done.")
            remaining = self.max_calls - self.calls
            if step == self.max_repairs:
                fraction = 1
            else:
                fraction = 0.32 if self.max_repairs - step > 1 else 0.46
            calculations = "\n".join(self.tools.calculations[-8:])
            brief = (
                "\n\nPlanning notes:\n"
                + plan
                + "\nProposed response:\n"
                + summary
                + "\nCalculator records (verify inputs and compare with files):\n"
                + calculations
                + "\nStructural checks:\n"
                + report
            )
            review = self.conversation(prompts.REVIEW, brief)
            prior = self.tools.inspections
            verdict = await self.phase(
                review,
                False,
                monotonic() + (self.end - monotonic()) * fraction,
                self.calls + max(1, int(remaining * fraction)),
            )
            inspected = self.tools.inspections > prior
            passed = verdict.strip("*_. \n\t").upper() == "PASS"
            if passed and inspected and not failed and summary:
                break
            if (
                step >= self.max_repairs
                or self.calls >= self.max_calls
                or self.end - monotonic() < 10
            ):
                break
            if passed or not verdict:
                verdict = "Recheck deliverables directly and resolve any missing files or response."
            work.append(
                {
                    "role": "user",
                    "content": (
                        "Resolve the following findings. Verify changes, then give a complete updated response.\n"
                        + verdict
                        + "\nPrior calculations to check:\n"
                        + calculations
                        + "\nAutomated checks:\n"
                        + report
                    ),
                }
            )
            fraction = 0.75 if step + 1 == self.max_repairs else 0.50
            cap = self.calls + max(1, int((self.max_calls - self.calls) * fraction))
            updated = await self.phase(
                work, True, monotonic() + (self.end - monotonic()) * fraction, cap
            )
            if updated:
                summary = self.session.final_message = updated
        return summary

    async def solve(self):
        try:
            async with asyncio.timeout_at(self.end):
                answer = await self.workflow()
                if answer:
                    return answer
        except TimeoutError:
            pass
        if self.session.final_message:
            return self.session.final_message
        if self.tools.outputs or self.tools.written:
            return "Verification incomplete. Check these paths: " + ", ".join(
                (self.tools.outputs or self.tools.written)[-32:]
            )
        return "Task incomplete. No deliverables confirmed."
