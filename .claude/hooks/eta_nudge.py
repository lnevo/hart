"""UserPromptSubmit: factory/agent/eta.py reminds a project's lead of a passed ETA (wiki/projects/process-reset.md)."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path


def main() -> int:
    sys.stdin.read()
    tool = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()) / "factory/agent/eta.py"
    try:
        spec = importlib.util.spec_from_file_location("hart_eta_nudge", tool)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return int(module.nudge())
    except Exception as err:  # why: a reminder never stops the owner's prompt; the error shows in the hook log
        print(f"eta_nudge: no reminder ({type(err).__name__}: {err})", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
