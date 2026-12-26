"""Hook for the context gauge, forecast push and recap draft: lane L1 of archive/history/wiki/projects/factory-features.md."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

LIB = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()) / "factory/agent/context_monitor.py"


def load() -> Any:
    spec = importlib.util.spec_from_file_location("hart_context_monitor", LIB)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def respond(data: dict[str, Any], now: datetime, mod: Any) -> dict[str, Any] | None:
    event, session = data.get("hook_event_name"), str(data.get("session_id") or "")
    if event == "PreToolUse":
        return spend_ready(data)
    if event == "SessionStart":
        # why: after a /clear or compact the old reading is stale; the line says so when none is fresh
        line = mod.gauge_line(mod.reading(session, now))
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": line}}
    if event == "PostToolUse":
        text = mod.check_forecast(session, now, cwd=Path(str(data.get("cwd") or ".")))
        return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}} if text else None
    if event in ("PreCompact", "Stop"):
        pct = mod.reading(session, now)
        if pct is not None and pct >= mod.NAME_HANDOFF:
            mod.write_draft(Path(str(data.get("cwd") or ".")), session, rebuild=event == "PreCompact")
    return None


def spend_ready(data: dict[str, Any]) -> dict[str, Any] | None:
    # why: a tool call after make clear-self spends its ready marker, so the waiter and the recap refuse it (D1214-a2b3)
    hartlib.root.use("factory/agent", root=LIB.parents[2])
    import clear_session

    text = clear_session.spend(str(data.get("tool_name") or "a tool"), clear_session.World())
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}} if text else None


def main() -> int:
    try:
        data = json.loads(sys.stdin.read())
        out = respond(data, datetime.now().astimezone(), load()) if isinstance(data, dict) else None
    except Exception as err:  # noqa: BLE001  # why: advice only; the error shows in the hook log
        print(f"context_monitor: skipped ({type(err).__name__}: {err})", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
