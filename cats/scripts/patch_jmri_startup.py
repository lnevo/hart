#!/usr/bin/env python3
"""Insert or remove a JMRI profile Start Up script perform tag (hartlib.control.jmri_profile does the edit).

Preserves the attribute order of the neighbouring PerformScript tag. The deploy ships this script with the part of
hartlib it needs (tools/hosts/deploy/stage.sh); the host apply scripts and ship_mac.sh run it.
"""

from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.control.jmri_profile import (  # noqa: E402
    StartupPatchError,
    insert_after,
    load_tables_from,
    remove_script,
    retarget_to_preference_jython,
)

__all__ = ["StartupPatchError", "insert_after", "load_tables_from", "remove_script", "retarget_to_preference_jython"]


def parse_edit(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description=__doc__,
        epilog="Several edits in one call are separated by a + word, each with its own arguments. All the arguments are "
        "checked first, then the edits run in order, each one written before the next; the first that fails ends the "
        "call with exit 1 and leaves the edits before it in place.",
    )
    ap.add_argument("action", choices=("insert", "remove", "retarget-jython", "load-tables"))
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument(
        "--script",
        action="append",
        default=[],
        help="Script path or basename (repeatable for retarget-jython)",
    )
    ap.add_argument("--after", help="Existing perform filename to insert after (insert only)")
    ap.add_argument("--tables", help="Tables path for load-tables")
    ap.add_argument("--or-go-on", action="store_true", help="When this edit fails, print why and carry on")
    args = ap.parse_args(argv)
    if args.action == "load-tables" and not args.tables:
        sys.exit("load-tables requires --tables")
    if args.action != "load-tables" and not args.script:
        sys.exit("--script is required")
    if args.action == "insert" and not args.after:
        sys.exit("insert requires --after")
    return args


def run_edit(args: argparse.Namespace) -> str:
    if args.action == "load-tables":
        return load_tables_from(args.profile, args.tables)
    if args.action == "insert":
        return insert_after(args.profile, args.script[0], args.after)
    if args.action == "remove":
        return remove_script(args.profile, args.script[0])
    return "\n".join(retarget_to_preference_jython(args.profile, args.script)) or "already"


def main() -> int:
    words = itertools.groupby(sys.argv[1:], lambda word: word == "+")
    edits = [parse_edit(list(group)) for plus, group in words if not plus] or [parse_edit([])]
    for args in edits:
        try:
            print(run_edit(args), flush=True)
        except StartupPatchError as exc:
            print(exc, file=sys.stderr)
            if not args.or_go_on:
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
