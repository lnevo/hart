#!/usr/bin/env python3
"""make close-project: a done project drops its Coordinator line, ETAs and home link (wiki/projects/ux-eight.md, U-L7)."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent", "tools/ops", root=hartlib.root.find_root(__file__))
import events  # noqa: E402
import lanes  # noqa: E402
import orient_pages  # noqa: E402


def closed_text(text: str, day: date) -> str:
    page = orient_pages.parse_page("page.md", text)
    if page.status_line is None:
        raise lanes.LaneError("the page has no Status line to mark done")
    lines = text.splitlines(keepends=True)
    if page.status != "done":
        end = "\n" if lines[page.status_line - 1].endswith("\n") else ""
        lines[page.status_line - 1] = f"Status: done ({day:%Y-%m-%d}){end}"
    # why: a done page's Coordinator line is no queue (orient_pages); the lines directly under Status hold it
    under = page.status_line
    while under < len(lines) and (
        orient_pages.CLAIM_LIKE.match(lines[under]) or orient_pages.COORDINATOR_LIKE.match(lines[under])
    ):
        under += 1
    keep = lines[: page.status_line] + [
        ln for ln in lines[page.status_line : under] if not orient_pages.COORDINATOR_LIKE.match(ln)
    ]
    return "".join(keep + lines[under:])


HOME = Path("wiki/home.md")
ACTIVE = "**Active projects:**"
SEP = " · "


def home_text(text: str, slug: str) -> str:
    link = re.compile(rf"\[[^\]]*\]\(projects/{re.escape(slug)}\.md\)")
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if not line.startswith(ACTIVE):
            continue
        body = line[len(ACTIVE) :].rstrip("\r\n")
        tail = body[len(body.rstrip()) :]  # why: two trailing spaces are a Markdown line break; keep them
        items = [item.strip() for item in body.split(SEP.strip()) if item.strip()]
        kept = [item for item in items if not link.fullmatch(item)]
        if len(kept) == len(items):
            return text
        end = line[len(line.rstrip("\r\n")) :]
        lines[i] = f"{ACTIVE} {SEP.join(kept) or 'none'}{tail}{end}"
        return "".join(lines)
    return text


def close(slug: str, root: Path = lanes.ROOT, now: datetime | None = None) -> list[str]:
    if lanes.main_checkout(root):
        raise lanes.LaneError(
            "the main checkout is read-only: run make close-project in a worktree (make wt TOPIC=...)"
        )
    now = now or events.now()
    path = root / lanes.PROJECTS / f"{slug}.md"
    text = lanes.page_text(slug, root)
    new = closed_text(text, now.date())
    try:  # why: the event first, so the page never says done while the portal still shows the project's ETAs
        events.append("project", f"{slug} done", at=now, project=slug, status="done")
    except OSError as err:
        raise lanes.LaneError(f"the project event was not logged, so nothing changed: {err}") from err
    if new != text:
        path.write_text(new, encoding="utf-8")
    home = root / HOME
    home_old = home.read_text(encoding="utf-8") if home.is_file() else ""
    home_new = home_text(home_old, slug)
    if home_new != home_old:
        home.write_text(home_new, encoding="utf-8")
    return [
        f"{slug}: done; its ETAs ended",
        f"  {lanes.PROJECTS}/{slug}.md: "
        + (
            "Status done, no Coordinator line; it ships with this worktree's PR"
            if new != text
            else "already done with no Coordinator line"
        ),
        f"  {HOME}: "
        + ("link removed from Active projects" if home_new != home_old else "no Active projects link to remove"),
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("project", help="the wiki/projects page slug")
    args = ap.parse_args(argv)
    try:
        lines = close(lanes.require_project(args.project))
    except lanes.LaneError as err:
        print(f"close-project: {err}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
