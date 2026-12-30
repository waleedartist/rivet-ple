"""Regression: a multi-sheet drawing set must not cause endless re-reading."""
import json
from time import monotonic
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

import harness
from test_engine import make_run


def sheet(n):
    return {"role": "user", "content": [{"type": "text", "text": f"sheet {n}"}]}


class ViewLoopTest(IsolatedAsyncioTestCase):
    def test_seven_sheets_stay_visible(self):
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "t"}]
        messages += [sheet(n) for n in range(7)]
        harness.trim(messages)
        self.assertTrue(all(isinstance(m["content"], list) for m in messages[2:]))
        harness.trim(messages, True)
        self.assertTrue(all(isinstance(m["content"], str) for m in messages[2:]))

    async def test_cycle_is_cut_off(self):
        run = make_run()
        run.calls = 0
        run.tools.call = AsyncMock(return_value="Image follows the tool results.")

        async def request(messages, worker, wrap, stop_at):
            run.calls += 1
            fn = {"name": "view_page", "arguments": json.dumps({"path": f"{run.calls % 3}.png"})}
            turn = {"role": "assistant", "content": "done" if wrap else ""}
            if not wrap:
                turn["tool_calls"] = [{"id": str(run.calls), "type": "function", "function": fn}]
            return SimpleNamespace(finish_reason="stop" if wrap else "tool_calls",
                                   message=SimpleNamespace(model_dump=lambda exclude_none: turn))

        run.request = request
        messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "t"}]
        await run.phase(messages, True, monotonic() + 600, 25)
        self.assertEqual(run.tools.call.await_count, 9)
        self.assertTrue(any("already opened three times" in str(m["content"]) for m in messages))
