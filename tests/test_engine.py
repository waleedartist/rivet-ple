"""Exercise phase transitions without touching a model account or a project folder."""

import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import pint

import taskbridge
from harness import Run, trim
from quantities import calculate
from tools import script


def completion(text="", name=None, **args):
    turn = {"role": "assistant", "content": text}
    if name:
        turn["tool_calls"] = [
            {
                "id": "abc",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
        ]
    choice = SimpleNamespace(
        message=SimpleNamespace(model_dump=lambda **kw: turn),
        finish_reason="tool_calls" if name else "stop",
    )
    return SimpleNamespace(choices=[choice], usage=None)


def make_run(*steps, seconds=1800):
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock(side_effect=steps)))
    )
    session = SimpleNamespace(
        time_left=lambda: seconds,
        mcp_servers=[],
        workdir="/work",
        instruction="Determine pressure. Write p.csv.",
        final_message="",
        write_file=AsyncMock(return_value=8),
        read_file=AsyncMock(return_value=b"p\n130\n"),
        exec=AsyncMock(),
    )
    run = Run(session, client, "gemini-3.8-flash")
    run.max_calls = 100
    run.max_repairs = 2
    return run


class EngineTest(IsolatedAsyncioTestCase):
    async def test_python_error_feedback_preserves_diagnostics(self):
        run = make_run()
        for failure, advice in [
            ("TypeError: unexpected keyword argument 'x'", "inspect.signature"),
            ("AttributeError: 'dict' object has no attribute 'area'", "inspect type"),
        ]:
            run.session.exec.return_value = {
                "exit_code": 1, "output": "Traceback (most recent call last)\n" + failure
            }
            result = await run.tools.command("python3 calc.py")
            self.assertIn(failure, result)
            self.assertIn(advice, result)
        self.assertEqual(run.session.exec.await_count, 2)

    async def test_geometry_check_is_available_to_reviewer(self):
        run = make_run()
        args = dict(points="[[0,0,0],[4,0,0]]", obstacles="[[[1,3,0],[2,5,1]]]",
                    radius_mm=1, clearance_mm=1)
        reply = await run.tools.call({"name": "pipe_clearance", "arguments": json.dumps(args)}, False)
        self.assertEqual(json.loads(reply)["min_margin_mm"], 1)
        self.assertIn("Pipe clearance", run.tools.calculations[0])
        run.session.exec.assert_not_awaited()

    async def test_missing_path_gives_bounded_hints_once(self):
        run = make_run()
        run.session.read_file.side_effect = taskbridge.TaskError("No such file or directory")
        run.session.exec.return_value = {"exit_code": 0, "output": "./input/load.csv\n" + "x"*4000}
        for worker in (False, True):
            hint = await run.tools.dispatch("read_file", {"path": "$(touch something)"}, worker)
            self.assertIn("./input/load.csv", hint)
            self.assertLess(len(hint), 3500)
        run.session.exec.assert_awaited_once()
        self.assertNotIn("touch", run.session.exec.await_args.args[0])
        self.assertEqual(run.tools.inspections, 0)

    async def test_denied_read_does_not_list_files(self):
        run = make_run()
        run.session.read_file.side_effect = taskbridge.TaskError("Permission denied")
        with self.assertRaises(taskbridge.TaskError):
            await run.tools.dispatch("read_file", {"path": "private.csv"}, True)
        run.session.exec.assert_not_awaited()

    async def test_directory_listing_propagates_cancellation(self):
        run = make_run()
        run.session.read_file.side_effect = taskbridge.TaskError("Is a directory")
        run.session.exec.side_effect = taskbridge.Cancelled()
        with self.assertRaises(taskbridge.Cancelled):
            await run.tools.dispatch("read_file", {"path": "input"}, True)

    async def test_failed_file_triggers_repair_even_after_pass(self):
        calc = completion(
            name="quantity",
            expression="F/A",
            inputs='{"F":[52,"kN"],"A":[0.4,"m^2"]}',
            target="kPa",
        )

        def read():
            return completion(name="read_file", path="p.csv")

        def check():
            return completion(name="check_files", paths="p.csv")

        run = make_run(
            completion("Check units"),
            calc,
            check(),
            completion("Draft"),
            read(),
            completion("PASS"),
            completion(name="write_file", path="p.csv", content="p\n130\n", append=False),
            check(),
            completion("Corrected"),
            read(),
            completion("PASS"),
        )
        bad, good = (
            {"exit_code": 0, "output": json.dumps([{"path": "p.csv", "ok": ok}])}
            for ok in (False, True)
        )
        run.session.exec.side_effect = [bad, bad, good, good]
        self.assertEqual(await run.solve(), "Corrected")
        run.session.write_file.assert_awaited_once()
        self.assertEqual(run.session.read_file.await_count, 2)
        requests = run.client.chat.completions.create.await_args_list
        self.assertIn("130 kilopascal", requests[4].kwargs["messages"][1]["content"])
        self.assertNotIn("write_file", [t["function"]["name"] for t in requests[4].kwargs["tools"]])

    @patch.dict("os.environ", {"HERMES_TOOLS": "1"})
    async def test_local_math_fallback(self):
        arithmetic = json.dumps(
            {
                "name": "quantity",
                "arguments": {"expression": "a*b", "inputs": "a=2 V; b=3 A", "target": "W"},
            }
        )
        run = make_run(completion(arithmetic), completion("6 W"), seconds=60)
        self.assertEqual(await run.solve(), "6 W")
        self.assertIn("6 watt", run.tools.calculations[0])
        run.session.exec.assert_not_awaited()
        run.session.write_file.assert_not_awaited()

    @patch.dict("os.environ", {"HERMES_TOOLS": "1"})
    async def test_local_math_fallback_rejects_plain_shell_proposals(self):
        text = '{"name":"bash","arguments":{"command":"echo hello"}}'
        run = make_run(*[completion(text) for _ in range(3)], seconds=60)
        self.assertIn("incomplete", await run.solve())
        run.session.exec.assert_not_awaited()

    async def test_short_task_rejects_missing_file(self):
        run = make_run(
            completion(name="check_files", paths="p.csv"),
            completion("All done"),
            completion("All done"),
            seconds=90,
        )
        run.session.exec.return_value = {"exit_code": 0, "output": '[{"path":"p.csv","ok":false}]'}
        self.assertIn("Output checks failed: p.csv", await run.solve())

    async def test_mcp_name_conflicts_keep_the_search_interface(self):
        run = make_run()
        run.tools.servers = {"apps": "http://localhost/"}
        client = SimpleNamespace(call_tool=AsyncMock(return_value={"content": []}))
        run.tools.catalogs["apps"] = (
            client,
            {"bash": {"inputSchema": {"type": "object"}, "description": "application tool"}},
        )
        await run.tools.discover()
        self.assertFalse(run.tools.direct)
        self.assertIn("mcp_find", [s["function"]["name"] for s in run.tools.schemas(True)])
        self.assertIn("application tool", await run.tools.mcp("apps", query="bash"))
        await run.tools.mcp("apps", name="bash", arguments="{}")
        client.call_tool.assert_awaited_once_with("bash", {})

    async def test_resume_after_tool_failure(self):
        run = make_run()
        run.tools.outputs = ["p.csv"]
        run.session.exec.side_effect = taskbridge.TaskError("unavailable")
        self.assertIn("manually", (await run.audit_files())[1])

    async def test_plain_text_tool_proposal_is_not_executed(self):
        text = '{"name":"write_file","arguments":{"path":"p.csv","content":"wrong"}}'
        run = make_run(*[completion(text) for _ in range(3)], seconds=100)
        self.assertIn("incomplete", await run.solve())
        run.session.write_file.assert_not_awaited()

    async def test_bounded_repetition(self):
        steps = [
            completion(name="write_file", path="p.csv", content="entry", append=True)
            for _ in range(3)
        ]
        run = make_run(*steps, completion("Finished"), seconds=100)
        self.assertEqual(await run.solve(), "Finished")
        run.session.write_file.assert_awaited_once()
        self.assertEqual(
            run.client.chat.completions.create.await_args.kwargs["tool_choice"], "none"
        )

    async def test_malformed_call_and_write_gating(self):
        run = make_run()
        malformed = {"name": "write_file", "arguments": "not JSON"}
        self.assertIn("Bad JSON", await run.tools.call(malformed, True))
        self.assertEqual(malformed["arguments"], "{}")
        self.assertIn("unavailable", await run.tools.call(malformed, False))
        run.session.write_file.assert_not_awaited()

    async def test_clock_and_call_cap(self):
        run = make_run(
            completion(name="bash", command="false", seconds=600), completion("Stop"), seconds=60
        )
        run.max_calls = 2
        run.session.exec.return_value = {"exit_code": 1, "output": ""}
        self.assertEqual(await run.solve(), "Stop")
        self.assertLess(run.session.exec.await_args.kwargs["timeout_sec"], 60)
        self.assertEqual(run.calls, 2)


class UnitChecks(TestCase):
    def test_conversions_and_units(self):
        self.assertIn("130 kilopascal", calculate("F/A", '{"F":[52,"kN"],"A":[0.4,"m^2"]}', "kPa"))
        self.assertIn("25.4 millimeter", calculate("x", '{"x":[1,"inch"]}', "mm"))
        with self.assertRaises(pint.DimensionalityError):
            calculate("F+A", '{"F":[52,"kN"],"A":[0.4,"m^2"]}', "kPa")

    def test_plain_units(self):
        self.assertIn("64 kilopascal", calculate("F/A", "F=96 kN; A=1.5 m^2", "kPa"))
        self.assertIn("1 kilometer", calculate("L", "L=1e3 m", "km"))
        with self.assertRaises(ValueError):
            calculate("F", "F=1 N; F=2 N", "N")

    def test_grammar(self):
        for expr in ["f()", "a.b", "9**9", "x[0]", "False", "2**(2**8)"]:
            with self.assertRaises(ValueError):
                calculate(expr, "{}", "dimensionless")

    def test_mixed_context_keeps_pairs(self):
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
        for i in range(4):
            messages.extend(
                [
                    {"role": "assistant", "tool_calls": [{"id": i, "args": "x" * 80000}]},
                    {"role": "tool", "tool_call_id": i, "content": "ok"},
                ]
            )
        self.assertTrue(trim(messages))
        self.assertEqual(messages[1]["content"], "task")
        self.assertEqual(
            [m["tool_calls"][0]["id"] for m in messages if "tool_calls" in m],
            [m["tool_call_id"] for m in messages if m["role"] == "tool"],
        )

    def test_heredoc_quotes_paths(self):
        self.assertIn("'$HOME; test.txt'", script("inspect_outputs", "$HOME; test.txt"))
