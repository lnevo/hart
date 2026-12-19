#!/usr/bin/env hart-python

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import clear_session  # noqa: E402
import plan_pct  # noqa: E402
import session_watch  # noqa: E402

OPEN = "## Open"
HUMAN = ("standing rules", "superintendent", "notes", "queue")
LINE_MAX = 110
GH_TIMEOUT = 30


def open_prs() -> list[str]:
    try:
        res = subprocess.run(
            ["gh", "pr", "list", "--state", "open", "--limit", "60", "--json", "number,title,isDraft"],
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT,
            check=False,
        )
        if res.returncode != 0:
            return ["PRs: gh pr list failed; run it by hand"]
        prs = json.loads(res.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return ["PRs: gh pr list failed; run it by hand"]
    return [f"PR #{p['number']}{' (draft)' if p.get('isDraft') else ''}: {p['title']}" for p in prs]


def running_jobs(base: Path) -> list[str]:
    return [
        f"Job {r['id']} ({r.get('agent', '?')}): {r['status'] or 'running'}"
        for r in session_watch.ledger_rows(base)
        if r.get("status", "") not in session_watch.DONE
    ]


def plan_ask() -> list[str]:
    ask = plan_pct.ask_line(plan_pct.log_path(), datetime.now().astimezone())
    return [ask] if ask else []


def sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    head, parts = [], []
    for line in text.splitlines(keepends=True):
        if line.startswith("## "):
            parts.append((line.strip(), line))
        elif parts:
            parts[-1] = (parts[-1][0], parts[-1][1] + line)
        else:
            head.append(line)
    return "".join(head), parts


def queue_lines(parts: list[tuple[str, str]]) -> list[str]:
    for name, body in parts:
        if name[3:].strip().lower().startswith("queue"):
            return [ln[2:].strip() for ln in body.splitlines()[1:] if ln.startswith("- ")]
    return []


def short(line: str) -> str:
    line = " ".join(line.split())
    return line if len(line) <= LINE_MAX else line[: LINE_MAX - 1] + "…"


def open_section(items: list[str], limit: int = clear_session.MAX_HANDOVER) -> str:
    out = f"{OPEN} (rebuilt by factory/agent/desk_state.py; edit the other sections)\n"
    for i, item in enumerate(items):
        line = f"- {short(item)}\n"
        rest = len(items) - i - 1
        tail = f"- and {rest} more: make orient\n" if rest else ""
        if len(out) + len(line) + len(tail) > limit and i:
            return out + f"- and {len(items) - i} more: make orient\n"
        out += line
    return out if items else out + "- nothing open\n"


def rebuild(text: str, items: Callable[[list[tuple[str, str]]], list[str]]) -> tuple[str, str]:
    head, parts = sections(text)
    keep = [b for n, b in parts if n[3:].strip().lower().startswith(HUMAN)]
    gone = [b for n, b in parts if b not in keep and n != OPEN and not n.startswith(OPEN + " (rebuilt by")]
    new = head.rstrip("\n") + "\n\n" + "".join(b.rstrip("\n") + "\n\n" for b in keep) + open_section(items(parts))
    return new, "".join(gone)


def run(path: Path, base: Path, dry: bool) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = "# Desk state\n"
    new, gone = rebuild(text, lambda parts: [*plan_ask(), *open_prs(), *running_jobs(base), *queue_lines(parts)])
    if dry:
        return new
    if gone.strip():
        arc = base / "desk-archive"
        arc.mkdir(parents=True, exist_ok=True)
        with (arc / f"desk-state-{datetime.now():%Y%m%d-%H%M%S}.md").open("w", encoding="utf-8") as f:
            f.write(gone)
    path.write_text(new, encoding="utf-8")
    return new


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Rebuild the Open list of desk-state.md; other dated sections go to the archive"
    )
    ap.add_argument("--file", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="print the new file, write nothing")
    args = ap.parse_args(argv)
    base = session_watch.base_dir()
    print(run(args.file or base / "desk-state.md", base, args.dry_run), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
