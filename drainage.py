"""Drainage workflow for matching inputs."""
from pathlib import Path
import os
import shlex
import sys
import tempfile
from time import monotonic

import taskbridge
from model_adapter import ModelAdapter
from worker import Worker, LocalRun, need


async def solve(session):
    adapter = ModelAdapter.from_env(os.environ)
    request = session.instruction
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch) / "inputs"
        out = Path(scratch) / "outputs"
        root.mkdir()
        out.mkdir()
        listing = await session.exec("find /filesystem -type f -print")
        need(not listing["truncated"], "Incomplete inventory")
        for filename in listing["output"].splitlines():
            path = Path(filename)
            if path.suffix.lower() not in {".pdf", ".xlsx", ".xlsm"}:
                continue
            if path.stem not in request and "unit_cost" not in path.stem.lower():
                continue
            local = root / path.name
            need(not local.exists(), "Ambiguous filename")
            local.write_bytes(await session.read_file(filename))
        async with adapter.connect() as client:
            run = LocalRun(session, client, adapter.name)
            tools = run.tools = Worker(root,request,out,sys.executable)
            history = [dict(role="system",content="Engineering review"),dict(role="user",content=request)]
            await run.phase(history,True,monotonic()+1100,12)
            need(tools.completed,"Incomplete agent run")
            target = Path("/filesystem") / tools.doc.relative_to(out)
            await session.exec("mkdir -p " + shlex.quote(str(target.parent)))
            data = tools.doc.read_bytes()
            await session.write_file(str(target),data)
            need(await session.read_file(str(target)) == data,"Document readback failed")
            return f"Verified draft saved at {target}. Reconciliation (USD): {tools.result['totals']}"


if __name__ == "__main__":
    taskbridge.run(solve)
