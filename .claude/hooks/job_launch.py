"""PostToolUse on Agent: the job record of a launched agent's worktree, from its brief's Lane line (archive/history/wiki/projects/rerail.md)."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

AGENT_ID = re.compile(r"a[0-9a-f]{16}")


def record(data: dict, project: Path) -> None:
    asked, got = data["tool_input"], data["tool_response"]
    agent = str(got.get("agentId") or "")
    sys.path[:0] = [str(project / "tools/hartlib/src"), str(project / "factory/repo")]
    import job_record  # noqa: PLC0415

    lane = job_record.lane_of(asked["prompt"])
    name = f"agent-{agent}"
    home = job_record.main_checkout(project) / ".claude/worktrees"
    if not all(lane) or not AGENT_ID.fullmatch(agent) or not (home / name).is_dir():
        return
    who = {
        "session": str(data.get("session_id") or ""),
        "agent": str(asked.get("subagent_type") or ""),
        "model": str(got.get("resolvedModel") or asked.get("model") or ""),
    }
    launched = got.get("status") == "async_launched"
    job_record.start(f"worktree-{name}", lane, str(asked.get("description") or ""), who, restart=launched)


def main() -> int:
    try:
        record(json.load(sys.stdin), Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()))
    except (Exception, SystemExit) as err:  # noqa: BLE001
        print(f"job_launch: no job record ({type(err).__name__}: {err})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
