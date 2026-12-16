"""UserPromptSubmit: decisions 4 and 5 of wiki/projects/housekeeping-rest.md (owner questions and alarms)."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402


def main() -> int:
    raw = sys.stdin.read()
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
    try:
        hartlib.root.use(".claude/hooks", root=project)
        importlib.import_module("yardmaster").record_grant(raw)
    # why: D1215-b8e3: a grant that cannot be logged is no grant; the prompt still goes on
    except (OSError, ValueError, ImportError, AttributeError, TypeError) as err:
        print(f"owner_questions: yardmaster grant not logged ({type(err).__name__}: {err})", file=sys.stderr)
    # why: the questions (decisions.py) and the alarms (owner_notify.py); one failing still lets the other print
    for name in ("decisions", "owner_notify"):
        try:
            hartlib.root.use("factory/agent", root=project)
            importlib.import_module(name).hook(raw)
        # why: a reminder never stops the prompt; an error not listed exits 1, which Claude Code also lets through
        except (OSError, ValueError, ImportError, AttributeError, KeyError, TypeError, RuntimeError) as err:
            print(f"owner_questions: no {name} list ({type(err).__name__}: {err})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
