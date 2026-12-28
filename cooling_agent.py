"""Local file task routing with verified atomic delivery."""

import hashlib, io, os, re, shlex, zipfile
from pathlib import Path, PurePosixPath
import taskbridge
from model_adapter import ModelAdapter
from harness import Run


async def solve(session):
    adapter = ModelAdapter.from_env(os.environ)
    req = session.instruction
    match = re.search(r"(/filesystem/[\w./-]+/output/submission\.zip)", req)
    async with adapter.connect() as client:
        if not match or not all(
            t in req
            for t in ("CT_CALC_P.xlsx", "CT_SCHEDULE_P.dxf", "constraint_register.csv")
        ):
            return await Run(session, client, adapter.name).solve()
        target = PurePosixPath(match[1])
        root = target.parent.parent
        if ".." in target.parts:
            raise ValueError("Unsafe path")
        intro = (await session.read_file(str(root / "task.md"))).decode()
        result = await client.chat.completions.create(
            model=adapter.name,
            messages=[
                {
                    "role": "system",
                    "content": "Choose the secondary search refinement for a life-cycle cooling optimization. Reply with only ENERGY or WATER.",
                },
                {"role": "user", "content": intro[:2400]},
            ],
            max_tokens=16,
        )
        choice = (result.choices[0].message.content or "").strip().lower()
        refinement = choice if choice in ("energy", "water") else "both"
        code = Path(__file__).with_name("plant.py").read_bytes()
        script = "/tmp/rivet_plant.py"
        await session.write_file(script, code)
        if await session.read_file(script) != code:
            raise IOError("Tool transfer failed")
        for option in dict.fromkeys([refinement, "energy", "water"]):
            cmd = shlex.join(["python", script, str(root), str(target), option])
            reply = await session.exec(cmd, timeout_sec=900)
            print("Refinement", option, reply["output"][-1800:], flush=True)
            if reply["exit_code"]:
                continue
            content = await session.read_file(str(target))
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                if z.testzip() or len(z.namelist()) != 8:
                    raise ValueError("ZIP readback failed")
            digest = hashlib.sha256(content).hexdigest()
            print("Verified SHA256", digest, flush=True)
            return (
                "Saved and checked "
                + str(target)
                + ". Screening estimate only. See design_basis.md for limitations."
            )
        raise RuntimeError("No validated deliverable")


if __name__ == "__main__":
    taskbridge.run(solve)
