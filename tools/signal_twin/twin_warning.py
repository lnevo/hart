#!/usr/bin/env python3
"""Print one line when a change touches what the signal twin validates; never fails, never runs the twin.

The signal twin (``make twin``) is a manual validation tool: a full run takes about an hour in a GUI PanelPro on
the Mac, so CI and ``make ready`` never run it (owner ruling, wiki/pipelines/signal-twin.md). When a changed path
is one of TRIGGERS, this prints

    signal twin: this change touches <reason>; run `make twin` (about an hour, on the Mac) before relying on the signals

and nothing otherwise. The paths come from git (the branch against its merge base with origin/main, plus
uncommitted and untracked files, as tools/ci/changed_kind.py reads them) or, with ``--stdin``, one per line on
stdin (tools/agent/ready.py passes the branch's paths). When git cannot say what changed it prints one line saying
so. ``--github`` (the plan job of .github/workflows/check.yml) also writes the line as a notice annotation and to
the job summary. It always exits 0: that job runs it as an always-passing step on every pull request.

    python3 tools/signal_twin/twin_warning.py [--base origin/main] [--stdin] [--github]
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("tools/audit")
from portal_inputs import ChangedFilesError, changed_files  # noqa: E402
from hartlib import block_numbering, devices, hand_lists, layer_files, paths, tables_sml  # noqa: E402


class Trigger(NamedTuple):
    pattern: str     # fnmatch pattern on a repo-relative path
    reason: str


def _rel(path: Path) -> str:
    return path.relative_to(paths.REPO_ROOT).as_posix()


# What the twin loads or judges: the tables file (Layout Editor panel and SML in one), the discovered SML it
# compares against, the layer data the tables are built from, the schematic plugin that builds them, and the twin.
TRIGGERS = (
    Trigger(_rel(paths.REPO_TABLES_XML), "the tables and Layout Editor panel output"),
    Trigger(_rel(tables_sml.DISCOVERED), "the discovered SML"),
    Trigger(_rel(layer_files.SCHEMATIC / hand_lists.OVERRIDES_NAME), "the block layer data"),
    Trigger(_rel(block_numbering.PATH), "the block layer data"),
    Trigger(_rel(layer_files.path("signals")), "the signal layer data"),
    Trigger(_rel(layer_files.path("plan_overrides")), "the schematic plan data"),
    Trigger(_rel(layer_files.path(layer_files.GENERATED)), "the schematic plan data"),
    Trigger(_rel(devices.master_path()), "the device data"),
    Trigger(_rel(devices.field_path()), "the device data"),
    Trigger(_rel(paths.WIRING), "the wiring data"),
    Trigger("external/model-railroad-skills", "the schematic plugin version"),
    Trigger("tools/signal_twin/*", "the signal twin itself"),
)


def reasons(changed: Iterable[str]) -> list[str]:
    """The distinct reasons the ``changed`` paths trigger, in TRIGGERS order."""
    found = {t.reason for p in changed for t in TRIGGERS if fnmatch.fnmatchcase(p, t.pattern)}
    return [r for r in dict.fromkeys(t.reason for t in TRIGGERS) if r in found]


def note(changed: Iterable[str]) -> str:
    """The one-line note, or "" when no path triggers."""
    found = reasons(changed)
    if not found:
        return ""
    return (f"signal twin: this change touches {', '.join(found)}; run `make twin` (about an hour, on the Mac) "
            "before relying on the signals")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main", help="the branch to diff against (default origin/main)")
    parser.add_argument("--stdin", action="store_true", help="read the changed paths from stdin, one per line")
    parser.add_argument("--github", action="store_true", help="also a notice annotation and a job summary line")
    args = parser.parse_args(argv)
    if args.stdin:
        changed = [line.strip() for line in sys.stdin if line.strip()]
    else:
        try:
            changed = changed_files(ROOT, args.base)
        except ChangedFilesError as exc:
            print(f"signal twin: cannot tell what changed ({exc}); no twin note")
            return 0
    line = note(changed)
    if line:
        print(line)
    if line and args.github:
        print(f"::notice title=Signal twin::{line}")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        try:
            if summary:
                with open(summary, "a", encoding="utf-8") as out:
                    out.write(f"{line}\n")
        except OSError as exc:
            print(f"signal twin: cannot write the job summary {summary}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
