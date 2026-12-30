"""check.yml read as text for the tests beside this file: its jobs, and one step of a job."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"
JOB = re.compile(r"^  ([\w-]+):\s*$")


def jobs(workflow: Path = WORKFLOW) -> dict[str, str]:
    out: dict[str, list[str]] = {}
    inside, name = False, ""
    for line in workflow.read_text(encoding="utf-8").splitlines():
        if line.startswith("jobs:"):
            inside = True
        elif inside and (m := JOB.match(line)):
            name = m.group(1)
            out[name] = []
        elif inside and name and not line.lstrip().startswith("#"):
            out[name].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def step(job: str, name: str) -> str:
    # why: one step's text, from its `- ` line (holding `name: <name>` or `id: <name>`) to the next step
    parts = job.split("\n      - ")
    found = [p for p in parts if f"name: {name}\n" in p + "\n" or f"id: {name}\n" in p + "\n"]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} steps named {name!r}, not one")
    return found[0]
