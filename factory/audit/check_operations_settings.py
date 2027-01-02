#!/usr/bin/env hart-python
"""The Operations.xml mainMenu and closeOnSave check: archive/history/wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: the one Operations.xml a deploy installs; the copy under archive/ is a record and installs nowhere
FILES = ("jmri/layouts/hart/operations/Operations.xml",)
SETTINGS = ("mainMenu", "closeOnSave")


def problems(path: Path) -> list[str]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as e:
        return [f"{path}: cannot read it ({e})"]
    found = root.findall("./operations/settings")
    if len(found) != 1:
        return [f"{path}: {len(found)} <operations><settings> elements, expected 1"]
    return [
        f'{path}: settings {name}={found[0].get(name)!r}, must be "true" (set it in Operations Pro, then make ops-pull)'
        for name in SETTINGS
        if found[0].get(name) != "true"
    ]


def main(argv: list[str] | None = None) -> int:
    paths = [Path(a) for a in argv] if argv else [ROOT / f for f in FILES]
    bad = [line for p in paths for line in problems(p)]
    for line in bad:
        print(line, file=sys.stderr)
    if not bad:
        print(f"operations-settings: {', '.join(SETTINGS)} true in {len(paths)} file(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
