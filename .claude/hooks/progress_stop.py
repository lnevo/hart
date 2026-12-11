from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

MIN_TURNS = 5
PROGRESS = ".claude/progress"


def rev_parse(cwd: str, *args: str) -> Path:
    return Path(
        subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", *args],
            cwd=cwd or None,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    )


def main_checkout(cwd: str) -> Path:
    return rev_parse(cwd, "--git-common-dir").parent


def own_checkout(cwd: str) -> Path:
    return rev_parse(cwd, "--show-toplevel")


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


def finished_run(agent: str, path: str, root: Path, own: Path) -> bool:
    hartlib.root.use("factory/agent")
    import progress_prune

    if agent.lower() not in progress_prune.read_only_agents(root):
        return False
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        text = f.read()
    progress_prune.finished_run(agent, text, [root, own], transcript(path)[1])
    return True


def reason(payload: dict[str, object]) -> str:
    try:
        agent = str(payload.get("agent_type") or "")
        if not agent or "/" in agent:
            return ""
        cwd = str(payload.get("cwd") or "")
        root, own = main_checkout(cwd), own_checkout(cwd)
        # why: a read-only agent's report goes back to its caller, so its progress file is done when it stops
        if finished_run(agent, str(payload.get("agent_transcript_path") or ""), root, own) or payload.get(
            "stop_hook_active"
        ):
            return ""
        if not (root / ".claude/agents" / f"{agent}.md").is_file():
            return ""
        turns, start = transcript(str(payload.get("agent_transcript_path") or ""))
        if turns <= MIN_TURNS:
            return ""
        found = [
            p
            for folder in {root, own}
            for p in (folder / PROGRESS).glob(f"{agent}-*.md")
            if start is None or p.stat().st_mtime >= start
        ]
        if found:
            return ""
        return (
            f"Before you stop: write your report and what is left to {own / PROGRESS}/{agent}-<topic>.md "
            f"(the topic from your brief; the worktree sweep keeps it), so a stop or a cleared context loses "
            f"nothing. Then stop."
        )
    except Exception:
        return ""
