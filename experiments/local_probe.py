"""Optional synthetic calculation using an OpenAI-compatible localhost model.

The task workspace is virtual. Shell execution is unavailable, and the only
physical file a model can influence is the contents of a temporary text file.
This deliberately exercises a tiny task. No score or PLE artifacts are produced.
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inspect_outputs import inspect_output
from serve import solve
from taskbridge import TaskError
from tools import script


class Project:
    instruction = """Compute the average pressure from a force of 52 kN over 0.4 m^2.
Use quantity with expression F/A, inputs F and A using the supplied values and units, target kPa.
Write the numeric result in kPa (digits only) to the text file result.txt using write_file.
Use check_files to verify result.txt. Then return the result with units. No bash is available."""
    workdir = "/app"
    mcp_servers = ()
    final_message = ""
    data = None
    paths = ("result.txt", "/app/result.txt")

    def __init__(self, thorough):
        self.thorough = thorough
        self.calls = self.inspections = 0

    def time_left(self):
        return 1800 if self.thorough else 300

    async def usage(self, model, inputs, outputs, cache):
        self.calls += 1
        print(f"Call {self.calls} used {inputs} input and {outputs} output tokens", flush=True)

    async def write_file(self, path, data, append=False):
        if path not in self.paths or not isinstance(data, str):
            raise TaskError("Only result.txt is supported")
        self.data = (self.data if append and self.data else "") + data
        return len(self.data.encode())

    async def read_file(self, path):
        if path not in self.paths or self.data is None:
            raise TaskError("Missing file")
        return self.data.encode()

    async def exec(self, command, timeout_sec):
        for path in self.paths:
            if command == script("inspect_outputs", path):
                with TemporaryDirectory() as tmp:
                    output = Path(tmp) / "result.txt"
                    if self.data is not None:
                        output.write_text(self.data)
                    check = inspect_output(output)
                    check["path"] = path
                    self.inspections += int(check["ok"])
                    return {"exit_code": 0, "output": json.dumps([check])}
        raise TaskError("Only check_files is supported here")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=53421)
    parser.add_argument("--model", default="default_model")
    parser.add_argument("--thorough", action="store_true")
    parser.add_argument("--variant", action="store_true", help="Use a second load and contact area")
    args = parser.parse_args()
    os.environ.update(
        MODEL_API_KEY="local",
        MODEL_NAME=args.model,
        MODEL_BASE_URL=f"http://127.0.0.1:{args.port}/v1",
        NO_PROXY="127.0.0.1",
        MAX_CALLS="28" if args.thorough else "9",
        MAX_REPAIRS="1",
        MAX_OUTPUT_TOKENS="400" if args.thorough else "1400",
    )
    project = Project(args.thorough)
    expected = "130"
    if args.variant:
        project.instruction = project.instruction.replace("52 kN over 0.4", "96 kN over 1.5")
        expected = "64"
    summary = asyncio.run(solve(project))
    correct = str(project.data).strip() == expected
    print(f"Numeric file correct: {correct}. Successful structural checks: {project.inspections}.")
    print("Response includes value and units:", expected in summary and "kpa" in summary.lower())
    sys.exit(
        0
        if correct and project.inspections and expected in summary and "kpa" in summary.lower()
        else 1
    )
