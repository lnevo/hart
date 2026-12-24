#!/usr/bin/env hart-python
"""Agent-launch brief check: lane agents stop at make ready and use make triage (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import json
import os
import re
import sys

AGENTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agents")
AGENT_TOOLS = ("Agent", "Task")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)
WORKTREE = re.compile(r"^isolation:\s*worktree\s*$", re.M)
NAME = re.compile(r"^[A-Za-z0-9_-]+$")
CLAUSE_END = re.compile(r"(?<=\S)[.!?;:]+(?:\s+|$)|\n+\s*|\s+(?:but|so)\s+")
JOIN_MAKE = re.compile(r"\bmake[ \t]*\n\s*")
LAND = re.compile(r"\bmake\s+(?:-C\s+\S+\s+)?(?:land(?:-wait)?|highball(?:-wait)?)\b|\bpython3?\s+(?:\S*/)?land\.py\b")
WINDOW = 5  # why: words before the step that can negate it or name its runner; a farther word belongs to another clause
AFTER_RUNNER = re.compile(r"`?(?:\s*PR=\S+)?`?\s+(?:is|are|stays|belongs)\b", re.I)
VERIFIER = re.compile(r"\bfinding-verifier\b")
TRIAGE = re.compile(r"\bmake\s+triage\b")
NEGATION = re.compile(r"\b(?:not|never|no|cannot|without|instead\s+of|nor)\b|\w+n['\u2019]t\b", re.I)
OTHER_RUNNER = re.compile(r"\b(?:main\s+session|coordinator|lander|guard\s+blocks?|is\s+blocked)\b", re.I)
LAND_FIX = (
    "it is told to run make land, which the subagent guard blocks: lane agents stop at make ready and report "
    "`ready #N <head>`; the main session runs make land"
)
TRIAGE_FIX = (
    "it is told to send findings to finding-verifier, which it cannot launch: lane agents verify with "
    "make triage PR=N FINDINGS=<file>"
)


def is_editing_agent(name: str, agents_dir: str = AGENTS_DIR) -> bool:
    if not NAME.match(name):
        return False
    try:
        with open(os.path.join(agents_dir, f"{name}.md"), encoding="utf-8") as fh:
            head = FRONTMATTER.match(fh.read(8192))
    except OSError:
        return False
    return bool(head and WORKTREE.search(head.group(1)))


def clauses(text: str) -> list[str]:
    return [c for c in CLAUSE_END.split(JOIN_MAKE.sub("make ", text)) if c.strip()]


def handed_off(clause: str, found: re.Match[str]) -> bool:
    near = " ".join(clause[: found.start()].rsplit(",", 1)[-1].split()[-WINDOW:])
    after = clause[found.end() :].split(",", 1)[0]
    if NEGATION.search(near) or OTHER_RUNNER.search(near):
        return True
    return bool(AFTER_RUNNER.match(after) and OTHER_RUNNER.search(after))


def asks_for(text: str, step: re.Pattern[str]) -> bool:
    for clause in clauses(text):
        found = step.search(clause)  # why: the first mention decides, so "never run make land or make land-wait" holds
        if found and not handed_off(clause, found):
            return True
    return False


def slips(prompt: str) -> list[str]:
    out = []
    if asks_for(prompt, LAND):
        out.append(LAND_FIX)
    if not TRIAGE.search(prompt) and asks_for(prompt, VERIFIER):
        out.append(TRIAGE_FIX)
    return out


def warning(payload: object, agents_dir: str = AGENTS_DIR) -> str | None:
    if not isinstance(payload, dict) or payload.get("tool_name") not in AGENT_TOOLS:
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    name, prompt = tool_input.get("subagent_type"), tool_input.get("prompt")
    if not isinstance(name, str) or not isinstance(prompt, str) or not is_editing_agent(name, agents_dir):
        return None
    found = slips(prompt)
    if not found:
        return None
    return (
        f"Brief check ({name}): " + "; ".join(found) + ". The launch went ahead; send the agent a correction "
        "if it reaches that step (coordinate skill, brief-reference.md)."
    )


def main() -> int:
    try:
        text = warning(json.loads(sys.stdin.read() or "null"))
    except Exception as exc:  # noqa: BLE001 - why: a warning hook never stops a launch
        print(f"brief_check: not run ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 0
    if text:
        print(
            json.dumps(
                {
                    "systemMessage": text,
                    "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text},
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
