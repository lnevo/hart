#!/usr/bin/env hart-python
"""PostToolUse hook: warns, never blocks, with the quick CI checks for the saved file; wiki/projects/ci-repeat-work.md."""

import contextlib
import json
import os
import re
import subprocess
import sys
import time

CEILING = "factory/audit/check_factory_ceiling.py"
AGENT_DOCS = "factory/audit/check_agent_docs.py"
LOG = ".claude/logs/edit_fastcheck.log"
TIMEOUT = 5.0
SHOWN = 1500
CEILING_FILES = re.compile(r"\.py$|(^|/)factory/audit/factory_ceiling\.csv$")
DOC_FILES = re.compile(r"\.md$|(^|/)\.claude/(skills|agents)/")
CHECKS = (("factory-ceiling", CEILING_FILES, CEILING), ("agent-docs", DOC_FILES, AGENT_DOCS))


def toplevel(directory: str) -> str:
    done = subprocess.run(
        ["git", "-C", directory, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=TIMEOUT
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def run_one(root: str, script: str) -> tuple[str, str, float]:
    started = time.monotonic()
    try:
        done = subprocess.run(
            [sys.executable, script],
            cwd=root,
            env=dict(os.environ, JMRI_LAYOUT="hart"),
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return "skipped", "", time.monotonic() - started
    seconds = time.monotonic() - started
    if done.returncode == 0:
        return "ok", "", seconds
    # why: exit 1 is a failing check; exit 2 is a check that could not run (no base commit, no git), which says nothing
    if done.returncode == 1:
        return "warn", done.stdout.strip()[-SHOWN:], seconds
    return "skipped", "", seconds


def note(root: str, line: str) -> None:
    path = os.path.join(root, LOG)
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def warnings_for(root: str, rel: str) -> list[str]:
    out = []
    for name, pattern, script in CHECKS:
        if not pattern.search(rel) or not os.path.isfile(os.path.join(root, script)):
            continue
        status, text, seconds = run_one(root, script)
        note(root, f"{time.strftime('%Y-%m-%dT%H:%M:%S')}\t{name}\t{status}\t{seconds:.2f}\t{rel}")
        if status == "warn":
            out.append(f"edit_fastcheck: {name} would fail ready after editing {rel} ({seconds:.1f}s):\n{text}")
    return out


def check_edit(payload: object) -> list[str]:
    tool_input = payload.get("tool_input") if isinstance(payload, dict) else None
    path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(path, str) or not path:
        return []
    full = os.path.realpath(path)
    top = toplevel(os.path.dirname(full))
    if not top or not os.path.isfile(full):
        return []
    root = os.path.realpath(top)
    rel = os.path.relpath(full, root).replace(os.sep, "/")
    return [] if rel.startswith("..") else warnings_for(root, rel)


def report(root: str) -> str:
    times: dict[str, list[float]] = {}
    with contextlib.suppress(OSError, ValueError), open(os.path.join(root, LOG), encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 5 and parts[2] != "skipped":
                times.setdefault(parts[1], []).append(float(parts[3]))
    lines = []
    for name, _, _ in CHECKS:
        t = times.get(name)
        lines.append(f"{name}: {len(t)} run(s), {sum(t) / len(t):.2f} s a save" if t else f"{name}: no run logged")
    return "\n".join(["edit_fastcheck covers:", *lines, "not covered: boundaries (about 11 s)"])


def main() -> int:
    try:
        # why: a hook that only warns stays silent on stderr
        with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stderr(sink):
            if sys.argv[1:] == ["--report"]:
                print(report(toplevel(os.getcwd()) or os.getcwd()))
                return 0
            found = check_edit(json.loads(sys.stdin.read()))
        if found:
            context = {"hookEventName": "PostToolUse", "additionalContext": "\n".join(found)}
            print(json.dumps({"hookSpecificOutput": context}))
    except BaseException:  # noqa: BLE001  # why: advice only; nothing that fails here may fail or block the edit
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
