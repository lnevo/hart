#!/usr/bin/env hart-python
"""R49's check (the submitted SOQ folder keeps its SHA-256 manifest): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
from portal_inputs import ChangedFilesError, git_lines, git_paths  # noqa: E402
from ratchet_base import BaseError, resolve, texts  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
FOLDER = "docs/ap/electrical/"
SUBMITTED = FOLDER + "SUBMITTED.md"
MANIFEST = "factory/audit/soq_frozen.sha256"
# why: shasum -a 256 output, "<sha256>  <path>" per line
LINE = re.compile(r"([0-9a-fA-F]{64}) [ *](\S.*)")


def read_manifest(text: str) -> tuple[dict[str, str], list[str]]:
    pins, bad = {}, []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        m = LINE.fullmatch(line.rstrip())
        if m is None:
            bad.append(f"{MANIFEST}:{n}: not '<sha256>  <path>': {line!r}")
        else:
            pins[m.group(2)] = m.group(1).lower()
    return pins, bad


def folder_problems(root: Path, pins: dict[str, str]) -> list[str]:
    files = {p for p in git_paths(root, "ls-files", "-co", "--exclude-standard", "--", FOLDER) if p != SUBMITTED}
    bad = [f"{rel}: in the folder but not in {MANIFEST}" for rel in sorted(files - pins.keys())]
    bad += [f"{rel}: in {MANIFEST} but not in the folder" for rel in sorted(pins.keys() - files)]
    for rel in sorted(files & pins.keys()):
        try:
            got = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        except OSError as e:
            bad.append(f"{rel}: cannot read it ({e})")
            continue
        if got != pins[rel]:
            bad.append(f"{rel}: SHA-256 {got} is not the {pins[rel]} that {MANIFEST} pins")
    return bad


def note_problems(root: Path, base: str, manifest: str) -> list[str]:
    git_lines(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    old = texts(root, base, [MANIFEST, SUBMITTED])
    if old[MANIFEST] is None or old[MANIFEST] == manifest:
        return []
    try:
        submitted = (root / SUBMITTED).read_text(encoding="utf-8")
    except OSError as e:
        return [f"{SUBMITTED}: cannot read it ({e})"]
    if submitted == old[SUBMITTED]:
        return [f"{MANIFEST} changed since {base[:12]} but {SUBMITTED} did not: note the evaluator's hand edit there"]
    return []


def problems(root: Path, base: str | None) -> list[str]:
    try:
        manifest = (root / MANIFEST).read_text(encoding="utf-8")
    except OSError as e:
        return [f"{MANIFEST}: cannot read it ({e})"]
    pins, bad = read_manifest(manifest)
    if not pins:
        bad.append(f"{MANIFEST}: pins no file")
    try:
        bad += folder_problems(root, pins)
        bad += note_problems(root, base if base is not None else resolve(root), manifest)
    except (ChangedFilesError, BaseError) as e:
        bad.append(f"git could not answer: {e}")
    return bad


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else ROOT
    bad = problems(root, argv[1] if argv and len(argv) > 1 else None)
    for line in bad:
        print(line, file=sys.stderr)
    if bad:
        print(
            f"The submitted SOQ is frozen (R49): put the files back, or for an evaluator's change update {MANIFEST} "
            f"(shasum -a 256) and note the hand edit in {SUBMITTED} in the same PR",
            file=sys.stderr,
        )
        return 1
    print(f"soq-frozen: the files under {FOLDER} match {MANIFEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
