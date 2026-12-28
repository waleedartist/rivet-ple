"""Select a workflow from the requested operation and data formats."""
import os
from importlib import import_module

import taskbridge
from harness import Run
from model_adapter import ModelAdapter


def route(instruction):
    text = instruction.casefold()
    signatures = {
        "campus": ("agent_view.json", "submission/model.ifc", "wetland"),
        "cooling_agent": ("ct_calc_p.xlsx", "ct_schedule_p.dxf", "constraint_register.csv"),
        "electrical": ("device takeoff", "bill of materials", "/output/submission.zip"),
        "materials": ("fill compaction", "field density", "verification register", ".docx"),
        "drainage": ("drainage", "estimate", "surety", ".docx"),
    }
    matches = [key for key, terms in signatures.items() if all(s in text for s in terms)]
    return matches[0] if len(matches) == 1 else None


async def solve(session):
    adapter = ModelAdapter.from_env(os.environ)
    workflow = route(session.instruction)
    if workflow:
        return await import_module(workflow).solve(session)
    async with adapter.connect() as client:
        return await Run(session, client, adapter.name).solve()


if __name__ == "__main__":
    taskbridge.run(solve)
