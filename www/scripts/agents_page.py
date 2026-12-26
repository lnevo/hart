# why: the counts on behind/agents.html are filled into the published copy from the checkout: the committed page holds {{name}} where a count goes and {{name?one|many}} where words follow the count, so
# why: no number is typed; a name fill() does not know stops the site build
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
PAGE_REL = Path("behind/agents.html")
TOKEN = re.compile(r"\{\{(\w+)(?:\?([^|{}]*)\|([^{}]*))?\}\}")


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
        raise PageError(f"cannot count for {PAGE_REL}: {err}") from err
    found["enforced"] = found["rulings"] - found["judgment"]
    if empty := [name for name in ("agents", "skills", "hooks", "checks", "guards", "rulings") if not found[name]]:
        raise PageError(f"cannot count for {PAGE_REL}: none found of {', '.join(empty)}")
    return found


def fill(page: str, found: dict[str, int]) -> str:
    def sub(m: re.Match[str]) -> str:
        name, one, many = m.groups()
        if name not in found:
            raise PageError(f"unknown count {{{{{name}}}}} in {PAGE_REL}")
        if one is None:
            return str(found[name])
        return one if found[name] == 1 else many

    return TOKEN.sub(sub, page)


def write(www: Path, root: Path = ROOT) -> None:
    path = Path(www) / PAGE_REL
    path.write_text(fill(path.read_text(encoding="utf-8"), counts(root)), encoding="utf-8")
