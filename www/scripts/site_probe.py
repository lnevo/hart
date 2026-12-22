"""The audit for the incremental site build (JOB 32): an incremental build must equal a full build, byte for byte.

probe() edits one source at a time, builds incrementally (the cache the earlier builds left) and builds in full into
two folders, and names every file that differs. Any difference is a source a stage reads but does not declare, or a
reuse that went stale. Run on the real repo (python3 www/scripts/site_probe.py www/about/index.html data/about.json)
and, with a small fixture, by the www tests that CI runs on every change to the site build code.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

Build = Callable[[Path, bool], None]  # (dest, full): build the site into dest, ignoring the cache when full


class Edit(NamedTuple):
    path: Path
    change: Callable[[str], str]  # the edited text of the source


def tree_diff(a: Path, b: Path, ignore: Iterable[str] = ()) -> list[str]:
    """Files that differ, or are in only one folder; paths are relative, `ignore` are path prefixes."""
    skip = tuple(ignore)

    def files(root: Path) -> dict[str, bytes]:
        found = {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}
        return {k: p.read_bytes() for k, p in found.items() if not k.startswith(skip)}

    left, right = files(a), files(b)
    return sorted(
        [f"only in the incremental build: {n}" for n in left.keys() - right.keys()]
        + [f"only in the full build: {n}" for n in right.keys() - left.keys()]
        + [f"differs: {n}" for n in left.keys() & right.keys() if left[n] != right[n]]
    )


def probe(build: Build, edits: Iterable[Edit], work: Path, ignore: Iterable[str] = ()) -> dict[str, list[str]]:
    """{source path: differences} for each edit; an empty list means that edit gave the same tree both ways."""
    build(work / "base", False)  # the cache an earlier build leaves
    found: dict[str, list[str]] = {}
    for edit in edits:
        original = edit.path.read_text(encoding="utf-8")
        edit.path.write_text(edit.change(original), encoding="utf-8")
        try:
            for name, full in (("incremental", False), ("full", True)):
                shutil.rmtree(work / name, ignore_errors=True)
                build(work / name, full)
        finally:
            edit.path.write_text(original, encoding="utf-8")
        found[edit.path.as_posix()] = tree_diff(work / "incremental", work / "full", ignore)
    return found


def append_line(text: str) -> str:
    # why: a visible line before </body> changes a page's text the way an author's edit does
    i = text.rfind("</body>")
    return text[:i] + "<p>probe edit</p>\n" + text[i:] if i >= 0 else text + "\n<p>probe edit</p>\n"


def change_first_text(text: str) -> str:
    import json

    data = json.loads(text)

    def walk(node: object) -> bool:
        items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
        for k, v in list(items):
            if isinstance(v, str) and len(v) > 3 and "/" not in v:
                node[k] = v + " probe"  # type: ignore[index]
                return True
            if walk(v):
                return True
        return False

    walk(data)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sources", nargs="+", help="repo-relative page (.html) or data (.json) files to edit one at a time")
    args = ap.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    env = {**os.environ, "SOURCE_DATE_EPOCH": "946684800"}  # why: the build time in the index must not differ

    def build(dest: Path, full: bool) -> None:
        cmd = [sys.executable, str(root / "www/scripts/prepare_site.py"), str(dest), *(["--full"] if full else [])]
        subprocess.run(cmd, check=True, env=env, cwd=root, stdout=subprocess.DEVNULL)

    # why: a SIGTERM (a timeout, a CI cancel) skips no `finally` once it raises SystemExit, so the sources are restored
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    edits = [Edit(root / s, append_line if s.endswith(".html") else change_first_text) for s in args.sources]
    with tempfile.TemporaryDirectory() as tmp:
        result = probe(build, edits, Path(tmp), ignore=("assets/search/",))
    for source, diffs in result.items():
        print(f"{source}: {'same tree' if not diffs else str(len(diffs)) + ' difference(s)'}")
        for line in diffs[:10]:
            print("  " + line)
    return 1 if any(result.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
