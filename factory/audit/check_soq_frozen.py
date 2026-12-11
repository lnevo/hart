#!/usr/bin/env python3
"""R49's check (the submitted SOQ files keep their SHA-256): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SUBMITTED = "docs/ap/electrical/SUBMITTED.md"
# why: a table row of SUBMITTED.md that names a repo file under docs/ap/electrical/ and its SHA-256, both in backticks
PIN = re.compile(r"`(docs/ap/electrical/[^`\s]+)`.*?`([0-9a-f]{64})`")


def pins(text: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for line in text.splitlines() if (m := PIN.search(line))]


def problems(root: Path) -> list[str]:
    try:
        found = pins((root / SUBMITTED).read_text(encoding="utf-8"))
    except OSError as e:
        return [f"{SUBMITTED}: cannot read it ({e})"]
    if not found:
        return [f"{SUBMITTED}: no row names a docs/ap/electrical/ file with its SHA-256"]
    bad = []
    for rel, want in found:
        try:
            got = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        except OSError as e:
            bad.append(f"{rel}: cannot read it ({e})")
            continue
        if got != want:
            bad.append(
                f"{rel}: SHA-256 {got} is not the {want} that {SUBMITTED} pins. The submitted SOQ is frozen (R49): "
                f"put the file back, or for an evaluator's change note the hand edit and the new hash in {SUBMITTED}"
            )
    return bad


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else ROOT
    bad = problems(root)
    for line in bad:
        print(line, file=sys.stderr)
    if not bad:
        print(f"soq-frozen: the files {SUBMITTED} pins are unchanged")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
