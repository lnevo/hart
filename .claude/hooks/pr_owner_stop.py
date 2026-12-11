"""Stop hook: an open PR the session owns and nobody lands is named once per PR (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
        hartlib.root.use("factory/agent", root=project)
        import pr_owner

        why = pr_owner.stop_reason(payload) if isinstance(payload, dict) else ""
    # why: a reminder, not a guard: an error or an offline GitHub lets the stop go
    except Exception as err:  # noqa: BLE001
        print(f"pr_owner_stop: not checked ({type(err).__name__}: {err})", file=sys.stderr)
        return 0
    if why:
        print(json.dumps({"decision": "block", "reason": why}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
