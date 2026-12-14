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
        import clear_session

        text = clear_session.recap(payload, clear_session.World()) if isinstance(payload, dict) else ""
    # why: not a guard; a hook that fails leaves the cleared session without a recap and writes no signal
    except Exception as err:  # noqa: BLE001
        print(f"clear_recap: no recap ({type(err).__name__}: {err})", file=sys.stderr)
        return 0
    if text:
        context = f"Recap from before /clear (the handover this session wrote with make clear-ready):\n\n{text}"
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
