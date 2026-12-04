from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

MIN_TURNS = 5
PROGRESS = ".claude/progress"


def main_checkout(cwd: str) -> Path:
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd or None,
                            capture_output=True, text=True, timeout=10, check=True).stdout.strip()
    return Path(common).parent


def transcript(path: str) -> tuple[int, float | None]:
    turns: set[str] = set()
    start: float | None = None
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        for line in f:
            entry = json.loads(line)
            if start is None and entry.get("timestamp"):
                start = dt.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            message = entry.get("message") or {}
            if entry.get("type") == "assistant" and message.get("id"):
                turns.add(message["id"])
    return len(turns), start


def reason(payload: dict[str, object]) -> str:
    try:
        agent = str(payload.get("agent_type") or "")
        if payload.get("stop_hook_active") or not agent or "/" in agent:
            return ""
        root = main_checkout(str(payload.get("cwd") or ""))
        if not (root / ".claude/agents" / f"{agent}.md").is_file():
            return ""
        turns, start = transcript(str(payload.get("agent_transcript_path") or ""))
        if turns <= MIN_TURNS:
            return ""
        found = [p for p in (root / PROGRESS).glob(f"{agent}-*.md") if start is None or p.stat().st_mtime >= start]
        if found:
            return ""
        return (f"Before you stop: write your report and what is left to {root / PROGRESS}/{agent}-<topic>.md "
                f"(the topic from your brief), so a stop or a cleared context loses nothing. Then stop.")
    except Exception:
        return ""
