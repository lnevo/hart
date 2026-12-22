# why: the audit for the incremental site build (JOB 32): an incremental build must equal a full one, byte for byte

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
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")

# why: (dest, full): build the site into dest, ignoring the cache when full
Build = Callable[[Path, bool], None]


class Edit(NamedTuple):
    path: Path
    change: Callable[[str], str]


def tree_diff(a: Path, b: Path, ignore: Iterable[str] = ()) -> list[str]:
    # why: files that differ, or are in only one folder; paths are relative, `ignore` are path prefixes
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
    # why: {source path: differences} for each edit; an empty list means that edit gave the same tree both ways, and the
    # why: first build leaves the cache an earlier build would
    build(work / "base", False)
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

    def walk(node: Any) -> bool:
        items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
        for k, v in list(items):
            if isinstance(v, str) and len(v) > 3 and "/" not in v:
                node[k] = v + " probe"
                return True
            if walk(v):
                return True
        return False

    walk(data)
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Edit each source, build incrementally and in full, and name every file that differs"
    )
    ap.add_argument("sources", nargs="+", help="repo-relative page (.html) or data (.json) files to edit one at a time")
    args = ap.parse_args(argv)
    root = hartlib.root.REPO_ROOT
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
