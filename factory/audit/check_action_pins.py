#!/usr/bin/env hart-python

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import GitError, tracked_files  # noqa: E402

hartlib.root.use("factory/audit")
from verdict import fail, verdict  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCAN_GLOBS = (".github/workflows/*",)
USES = re.compile(r"""^\s*(?:-\s+)?uses:\s*["']?([^\s"'#]+)""")
PINNED = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
FIX = (
    "pin it to the full commit SHA of its tag, with the tag as a trailing comment, e.g.\n"
    "  uses: actions/checkout@<40-hex sha> # v4\n"
    "find the SHA with `gh api repos/<owner>/<repo>/git/ref/tags/<tag>` (an annotated tag's object is a tag: "
    "read `gh api repos/<owner>/<repo>/git/tags/<that sha>` for its commit); dependabot updates the pin"
)


def unpinned(text: str) -> list[tuple[int, str]]:
    bad = []
    for number, line in enumerate(text.splitlines(), 1):
        match = USES.match(line)
        if match is None:
            continue
        ref = match.group(1)
        if ref.startswith("./") or PINNED.match(ref):
            continue
        bad.append((number, ref))
    return bad


def main(root: Path = ROOT) -> int:
    try:
        files = tracked_files(root, *(f":(glob){g}" for g in SCAN_GLOBS))
    except GitError as err:
        return fail(f"FAIL: {err}", 1, stdout=True)
    failures = [
        f"{rel}:{number}: uses: {ref} is not pinned to a commit SHA"
        for rel in files
        for number, ref in unpinned((root / rel).read_text(encoding="utf-8"))
    ]
    ok = f"OK: every action in {len(files)} workflow file(s) is pinned to a commit SHA"
    return verdict(failures, ok, head="FAIL: workflow actions not pinned to a full commit SHA:", prefix="  ", hint=FIX)


if __name__ == "__main__":
    sys.exit(main())
