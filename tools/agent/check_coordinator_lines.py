#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/ops")
import orient_pages  # noqa: E402

PROJECTS = hartlib.root.REPO_ROOT / "wiki" / "projects"


def fix_hint(page: orient_pages.Page, slug: str) -> str:
    if page.status in ("done", "archived"):
        return f"run make close-project PROJECT={slug}"
    if page.status != "active":
        return "remove the Coordinator line, or set the Status back to active"
    return f"the form is: {orient_pages.COORDINATOR_FORMAT}"


def findings(projects: Path = PROJECTS) -> list[str]:
    out = []
    for path in sorted(projects.glob("*.md")):
        rel = f"wiki/projects/{path.name}"
        try:
            page = orient_pages.parse_page(path.name, path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            out.append(f"{rel}: cannot read the page: {exc}")
            continue
        hint = fix_hint(page, path.stem)
        for no, msg in page.queue_problems:
            out.append(f"{rel}:{no}: {msg}; {hint}" if hint not in msg else f"{rel}:{no}: {msg}")
    return out


def main() -> int:
    found = findings()
    for line in found:
        print(line, file=sys.stderr)
    print(f"check_coordinator_lines: {len(found)} problem(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
