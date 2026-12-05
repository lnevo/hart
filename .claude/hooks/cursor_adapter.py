#!/usr/bin/env python3
"""Runs a Claude Code hook for Cursor: wiki/decisions/ADR-043-cursor-mirror.md."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVENTS = {"beforeShellExecution": "PreToolUse", "preToolUse": "PreToolUse", "postToolUse": "PostToolUse",
          "sessionStart": "SessionStart"}
PERMISSION_EVENTS = ("beforeShellExecution", "preToolUse")
TOOLS = {"Shell": "Bash", "Write": "Write", "Read": "Read"}
PATH_KEYS = ("file_path", "path", "target_file")
TIMEOUT = 590


def project_dir(data: Mapping[str, object]) -> str:
    roots = data.get("workspace_roots")
    first = roots[0] if isinstance(roots, list) and roots else ""
    return os.environ.get("CURSOR_PROJECT_DIR") or str(first or "") or os.getcwd()


def tool_input(data: Mapping[str, object]) -> dict[str, object]:
    if data.get("hook_event_name") == "beforeShellExecution":
        return {"command": data.get("command", "")}
    given = data.get("tool_input")
    found = dict(given) if isinstance(given, Mapping) else {}
    path = next((found[k] for k in PATH_KEYS if found.get(k)), None)
    if path and "file_path" not in found:
        found["file_path"] = path
    return found


def to_claude(data: Mapping[str, object]) -> dict[str, object]:
    event = str(data.get("hook_event_name", ""))
    claude = EVENTS.get(event)
    if claude is None:
        raise ValueError(f"no Claude event for Cursor's {event!r}")
    given = data.get("tool_input")
    workdir = given.get("working_directory") if isinstance(given, Mapping) else None
    out: dict[str, object] = {
        "hook_event_name": claude,
        "session_id": data.get("conversation_id") or data.get("session_id") or "",
        "transcript_path": data.get("transcript_path") or "",
        "cwd": data.get("cwd") or workdir or project_dir(data),
    }
    if claude in ("PreToolUse", "PostToolUse"):
        name = "Bash" if event == "beforeShellExecution" else TOOLS.get(str(data.get("tool_name", "")),
                                                                       str(data.get("tool_name", "")))
        out["tool_name"] = name
        out["tool_input"] = tool_input(data)
    if claude == "PostToolUse" and "tool_output" in data:
        out["tool_response"] = data["tool_output"]
    if claude == "SessionStart":
        out["source"] = "startup"
    return out


def specific(stdout: str) -> dict[str, object]:
    try:
        answer = json.loads(stdout) if stdout.strip() else {}
    except json.JSONDecodeError:
        return {}
    found = answer.get("hookSpecificOutput") if isinstance(answer, dict) else None
    return found if isinstance(found, dict) else {}


def to_cursor(event: str, code: int, stdout: str, stderr: str) -> dict[str, object]:
    said = specific(stdout) if code == 0 else {}
    if event in PERMISSION_EVENTS:
        if code == 2:
            why = stderr.strip() or "Blocked by the repo guard (AGENTS.md)."
            return {"permission": "deny", "user_message": why, "agent_message": why}
        decision = said.get("permissionDecision")
        if decision in ("deny", "ask"):
            why = str(said.get("permissionDecisionReason", ""))
            return {"permission": decision, "user_message": why, "agent_message": why}
        return {"permission": "allow"}
    context = stderr.strip() if code == 2 else str(said.get("additionalContext", "") or "")
    return {"additional_context": context} if context else {}


def run(hook: str, data: Mapping[str, object]) -> dict[str, object]:
    script = HERE / hook
    if script.parent != HERE or not script.is_file():
        raise ValueError(f"{hook} is not a hook in {HERE}")
    event = str(data.get("hook_event_name", ""))
    env = dict(os.environ, CLAUDE_PROJECT_DIR=project_dir(data))
    done = subprocess.run([sys.executable, str(script)], input=json.dumps(to_claude(data)), capture_output=True,
                          text=True, env=env, cwd=project_dir(data), timeout=TIMEOUT)
    return to_cursor(event, done.returncode, done.stdout, done.stderr)


def main(argv: list[str]) -> int:
    data: dict[str, object] = {}
    try:
        data = json.load(sys.stdin)
        reply = run(argv[1], data)
    except Exception as exc:  # noqa: BLE001 - a broken adapter must block a guarded action, not wave it through
        why = f"The Cursor hook adapter failed ({exc!r}); see .claude/hooks/cursor_adapter.py."
        reply = ({"permission": "deny", "user_message": why, "agent_message": why}
                 if data.get("hook_event_name") in PERMISSION_EVENTS or not data else {"additional_context": why})
    print(json.dumps(reply))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
