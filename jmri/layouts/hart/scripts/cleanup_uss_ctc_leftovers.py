#!/usr/bin/env python3
"""Rename USS CTC internals to live Switch N and drop unreferenced leftovers.

IS*: systemNames stay frozen. userNames were still CTC 100/101/… after convert.
OpenLCB leftover sensors go away. MTT OpenLCB turnout aliases stay.

Parked with the USS CTC machine. tables.xml is generated since R9c (ADR-029), so --apply refuses to write it
(hartlib.layout.tables_build.refuse_generated); on unpark the USS internals go into the sources instead.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables_build  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
from check_bean_comments import refresh_comments  # noqa: E402

ROOT = paths.REPO_ROOT
TABLES = [paths.TABLES_XML]

# Unreferenced after the 20-col pack. OpenLCB leftover sensors only.
# MTT* LCC aliases of MQTT plants are required (device map DCC Switch N).
DELETE_SYSTEM_NAMES = frozenset(
    {
        "MS01.01.02.00.00.FF.00.EA;01.01.02.00.00.FF.00.EB",
        "MS01.01.02.00.00.FF.00.EC;01.01.02.00.00.FF.00.ED",
    }
)
assert not any(name.startswith("MTT") for name in DELETE_SYSTEM_NAMES), (
    "LCC MTT* aliases are required; do not list them in DELETE_SYSTEM_NAMES"
)

BEAN_RE = re.compile(
    r"    <(sensor|turnout)\b[^>]*>.*?</\1>\n",
    re.S,
)


def system_name_of(block: str) -> str:
    match = re.search(r"<systemName>(.*?)</systemName>", block, re.S)
    return match.group(1).strip() if match else ""


def delete_orphans(text: str) -> tuple[str, int]:
    removed = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal removed
        sn = system_name_of(match.group(0))
        if sn.startswith("MTT"):
            return match.group(0)
        if sn in DELETE_SYSTEM_NAMES:
            removed += 1
            return ""
        return match.group(0)

    return BEAN_RE.sub(repl, text), removed


def main() -> int:
    write = "--apply" in sys.argv
    if write:
        paths.exit_if_overridden(Path(__file__).name)
    from hartlib.layout import parked

    if "uss" in parked.PARKED:  # its sensors and panel are in the parked file (hartlib.layout.parked)
        print("SKIPPED: the USS CTC machine is parked (hartlib.layout.parked.PARKED); tables.xml holds none of it")
        return 0
    for path in TABLES:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        updated, n_refresh = refresh_comments(text)
        updated, n_delete = delete_orphans(updated)
        rel = path.relative_to(ROOT)
        print(f"{rel}: refresh={n_refresh} deleted={n_delete}")
        leftover = [name for name in DELETE_SYSTEM_NAMES if f"<systemName>{name}</systemName>" in updated]
        if leftover:
            print(f"  still present: {leftover}")
        if write:
            try:
                tables_build.refuse_generated(path, Path(__file__).name)
            except tables_build.GeneratedTablesError as exc:
                print(exc, file=sys.stderr)
                return 1
            path.write_text(updated, encoding="utf-8")
    if not write:
        print("dry-run (pass --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
