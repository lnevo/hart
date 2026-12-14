#!/usr/bin/env hart-python
"""SessionEnd: one 'ended' row in the session events log, with the reason and the last context % (D1214-8f89)."""

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    try:
        data = json.load(sys.stdin)
        session, reason = str(data.get("session_id") or ""), str(data.get("reason") or "other")
        script = Path(__file__).resolve().parents[2] / "factory/agent/session_line.py"
        subprocess.run([sys.executable, str(script), "--session", session, "--ended", reason], timeout=10, check=False)
    except Exception as err:  # noqa: BLE001 - a session end never fails on its log row
        print(f"session_end: not logged ({type(err).__name__}: {err})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
