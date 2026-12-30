"""The counts behind/agents.html states, read from the checkout; www/scripts/agents_page.py fills them in."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_rulings  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class PageError(Exception):
    pass


def counts(root: Path = ROOT) -> dict[str, int]:
    try:
        rows = check_rulings.parse(
            check_rulings.current(root, check_rulings.REGISTRY), check_rulings.REGISTRY, "ruling"
        )[0]
        steps = tomllib.loads((root / check_rulings.CHECKS).read_text(encoding="utf-8"))["step"]
        settings = json.loads((root / ".claude/settings.json").read_text(encoding="utf-8"))
        hooks = {
            re.findall(r"[\w-]+\.py", h["command"])[-1]
            for matchers in settings["hooks"].values()
            for m in matchers
            for h in m["hooks"]
        }
        guards = re.search(r"^GUARDS=\((.*)\)$", (root / "factory/ci/guards.sh").read_text(encoding="utf-8"), re.M)
        found = {
            "agents": len(list((root / ".claude/agents").glob("*.md"))),
            # why: /done is a command, and the page counts it with the skills
            "skills": len(list((root / ".claude/skills").glob("*/SKILL.md")))
            + (root / ".claude/commands/done.md").is_file(),
            "workflows": len(list((root / ".claude/workflows").glob("*.js"))),
            "hooks": len(hooks),
            "checks": len(steps),
            "guards": len(guards.group(1).split()) if guards else 0,
            "rulings": len(rows),
            "owner": sum(r["kind"] == "owner" for r in rows),
            "safety": sum(r["kind"] == "safety" for r in rows),
            "judgment": sum(check_rulings.judged(r) for r in rows),
        }
    except (OSError, ValueError, KeyError, IndexError, check_rulings.RulingsError) as err:
        raise PageError(f"cannot count for behind/agents.html: {err}") from err
    found["enforced"] = found["rulings"] - found["judgment"]
    if empty := [name for name in ("agents", "skills", "hooks", "checks", "guards", "rulings") if not found[name]]:
        raise PageError(f"cannot count for behind/agents.html: none found of {', '.join(empty)}")
    return found


def gather() -> dict[str, int]:
    return counts()
