#!/usr/bin/env python3
"""make reviewed PR=N TEXT=...: PR N's Reviewed: line (lane P-L37 of wiki/projects/process-reset.md)."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import land  # noqa: E402
from ready import unescape  # noqa: E402

PREFIX = "Reviewed:"
LINE = re.compile(r"^[ \t]*Reviewed:.*$", re.I | re.M)


def review_line(text: str) -> str:
    text = text.strip()
    if "\n" in text or "\r" in text:
        raise ValueError("the Reviewed: text is one line")
    if not text.lower().startswith(PREFIX.lower()):
        text = f"{PREFIX} {text}"
    if not text[len(PREFIX) :].strip():
        raise ValueError("the Reviewed: text is empty")
    if not land.REVIEWED.fullmatch(text):
        raise ValueError(f"'{text}' names no count of findings (such as '3 findings' or '0 finding(s)')")
    if text == land.REVIEWED_EXAMPLE:
        raise ValueError("that is make land's example line; give your review's own numbers")
    return text


def with_line(body: str, line: str) -> str:
    lines = body.splitlines()
    at = [i for i, x in enumerate(lines) if LINE.fullmatch(x)]
    if not at:
        return f"{body.rstrip()}\n\n{line}\n" if body.strip() else f"{line}\n"
    lines[at[0]] = line
    kept = [x for i, x in enumerate(lines) if i not in at[1:]]
    return "\n".join(kept) + "\n"


def write(number: int, text: str, gh: Callable[[list[str]], str] = land.run_gh) -> str:
    line = review_line(text)
    view = ["pr", "view", str(number), "--json", "body"]
    body = str(json.loads(gh(view)).get("body") or "")
    new = with_line(body, line)
    if new != body:
        with tempfile.NamedTemporaryFile("w", suffix=f"-body-{number}.md", encoding="utf-8") as f:
            f.write(new)
            f.flush()
            gh(["pr", "edit", str(number), "--body-file", f.name])
    after = str(json.loads(gh(view)).get("body") or "")
    if line not in [m.group(0).strip() for m in LINE.finditer(after)]:
        raise land.LandError(f"PR #{number}'s description does not hold the line after gh pr edit")
    return line


def main(argv: list[str] | None = None, gh: Callable[[list[str]], str] = land.run_gh) -> int:
    p = argparse.ArgumentParser(description="Write PR N's Reviewed: line (make reviewed PR=N TEXT=...).")
    p.add_argument("pr", type=int)
    p.add_argument("text")
    p.add_argument("--escaped", action="store_true", help="TEXT carries the Makefile's backslash escapes")
    args = p.parse_args(argv)
    if args.pr < 1:
        p.error("PR is a positive number")
    try:
        line = write(args.pr, unescape(args.text) if args.escaped else args.text, gh)
    except (ValueError, land.LandError) as e:
        print(f"make reviewed: refused: {e}", file=sys.stderr)
        return 1
    print(f"PR #{args.pr}: {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
