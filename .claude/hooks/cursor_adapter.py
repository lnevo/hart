#!/usr/bin/env hart-python
"""Runs a Claude Code hook for Cursor: wiki/decisions/ADR-043-cursor-mirror.md."""

from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
TAIL = 2000


def load_map() -> ModuleType:
    spec = importlib.util.spec_from_file_location("hart_cursor_map", HERE / "cursor_map.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {HERE / 'cursor_map.py'}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MAP = load_map()


def project_dir(data: Mapping[str, object]) -> str:
    roots = data.get("workspace_roots")
    first = roots[0] if isinstance(roots, list) and roots else ""
    return os.environ.get("CURSOR_PROJECT_DIR") or str(first or "") or os.getcwd()


def given_path(found: Mapping[str, object]) -> str:
    return next((v for k in MAP.PATH_KEYS if isinstance(v := found.get(k), str) and v), "")


def tool_input(data: Mapping[str, object]) -> dict[str, object]:
    if data.get("hook_event_name") == MAP.SHELL_EVENT:
        return {"command": data.get("command", "")}
    given = data.get("tool_input")
    found = dict(given) if isinstance(given, Mapping) else {}
    path = given_path(found)
    if path and not found.get("file_path"):
        found["file_path"] = path
    return found


def to_claude(data: Mapping[str, object]) -> dict[str, object]:
    event = str(data.get("hook_event_name", ""))
    claude = MAP.CLAUDE_EVENTS.get(event)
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
        tool = str(data.get("tool_name", ""))
        out["tool_name"] = "Bash" if event == MAP.SHELL_EVENT else MAP.CLAUDE_TOOLS.get(tool, tool)
        found = tool_input(data)
        out["tool_input"] = found
        if event == "preToolUse" and out["tool_name"] == "Write" and not given_path(found):
            given = data.get("tool_input")
            keys = sorted(map(str, given)) if isinstance(given, Mapping) else []
            raise ValueError(
                f"Cursor Write payload has no known path key; keys seen: {', '.join(keys) or 'none'}; "
                "add the right one to PATH_KEYS in .claude/hooks/cursor_map.py"
            )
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


def deny(why: str) -> dict[str, object]:
    return {"permission": "deny", "user_message": why, "agent_message": why}


def to_cursor(event: str, code: int, stdout: str, stderr: str) -> dict[str, object]:
    said = specific(stdout) if code == 0 else {}
    if event in MAP.PERMISSION_EVENTS:
        if code == 2:
            return deny(stderr.strip() or "Blocked by the repo guard (AGENTS.md).")
        if code != 0:
            return deny(f"The guard failed (exit {code}), so the action is blocked.\n{stderr.strip()[-TAIL:]}".strip())
        decision = said.get("permissionDecision")
        if decision in ("deny", "ask"):
            why = str(said.get("permissionDecisionReason", ""))
            return {"permission": decision, "user_message": why, "agent_message": why}
        return {"permission": "allow"}
    context = stderr.strip() if code == 2 else str(said.get("additionalContext", "") or "")
    return {"additional_context": context} if context else {}


def stop(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        proc.communicate(timeout=MAP.REAP)
    except subprocess.TimeoutExpired:
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()


def run(hook: str, data: Mapping[str, object], argv: list[str] | None = None) -> dict[str, object]:
    event = str(data.get("hook_event_name", ""))
    mapped = MAP.load().find(hook, event)
    payload = json.dumps(to_claude(data))
    limit = mapped.timeout - MAP.MARGIN
    env = dict(os.environ, CLAUDE_PROJECT_DIR=project_dir(data))
    proc = subprocess.Popen(
        argv or ["/bin/sh", str(HERE / "run_hook.sh"), mapped.script],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=project_dir(data),
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(payload, timeout=limit)
    except subprocess.TimeoutExpired:
        stop(proc)
        raise TimeoutError(f"{hook} ran past {limit} s and was stopped") from None
    return to_cursor(event, proc.returncode, out, err)


def main(argv: list[str]) -> int:
    hook = argv[1] if len(argv) > 1 else ""
    data: dict[str, object] = {}
    try:
        loaded = json.load(sys.stdin)
        data = loaded if isinstance(loaded, dict) else {}
        reply = run(hook, data)
    except Exception as exc:  # noqa: BLE001 - a broken adapter must block a guarded action, not wave it through
        why = f"The Cursor hook adapter failed ({type(exc).__name__}): {exc}. See .claude/hooks/cursor_adapter.py."
        closed = hook in MAP.GUARDS or data.get("hook_event_name") in MAP.PERMISSION_EVENTS
        reply = deny(why) if closed else {"additional_context": why}
    print(json.dumps(reply))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
