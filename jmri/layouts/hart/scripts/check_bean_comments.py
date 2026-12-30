#!/usr/bin/env hart-python
"""Check the lower level signal heads' wiring comments in the device master against wiring.csv; writes nothing.

main exits 1 naming each head whose device-master wiring (build_device_map.py writes it) is not wiring.csv's.
tables.xml is generated (build_tables.py, ADR-029), so nothing here edits it.
"""

from __future__ import annotations

import csv
import sys
from collections import OrderedDict
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices, levels  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402
from hartlib.layout.railroad_facts import FactsError  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
from bean_comment_format import comment_from_port_ids, jmri_head_user_name  # noqa: E402

WIRING = paths.WIRING  # wiring.csv: the wired heads (hartlib.layout.wiring.digicon_rows)
SIGNAL_HEAD_PLAN = paths.SIGNAL_HEAD_PLAN


def load_fitted_single_heads(path: Path | None = None) -> dict[str, str]:
    """Mast userName → packed ID for masts built as one head in JMRI.

    signal_head_plan.csv carries the fitted build; wiring.csv holds the
    wired heads. A planned two-head mast fitted as a dwarf (Mast 6LB,
    IH432 only) has a JMRI head named `Head 6LB`, not `Head 6LB Top`.
    """
    csv_path = path or SIGNAL_HEAD_PLAN
    if not csv_path.is_file():
        return {}
    out: dict[str, str] = {}
    with csv_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row.get("heads") or "").strip() == "1":
                out[(row.get("mast_user_name") or "").strip()] = (row.get("packed_ids") or "").strip()
    return out


def load_wiring_head_comments(path: Path | None = None, head_plan: Path | None = None) -> dict[str, str]:
    """JMRI head userName → LCOS port comment from wiring.csv's wired heads.

    Match by public head name, not packed IH. The wiring plan lists wired heads
    only (ADR-024); the lower level's other heads are internal names and get no port comment.
    """
    from hartlib.layout import wiring

    csv_path = path or WIRING
    singles = load_fitted_single_heads(head_plan)
    ports: OrderedDict[str, list[str]] = OrderedDict()  # head -> its LCOS pins, in file order
    signal: dict[str, str] = {}  # head -> its LCOS signal object index
    if not csv_path.is_file():
        return {}
    for row in wiring.digicon_rows(csv_path):
        mast = (row.get("mast_user_name") or "").strip()
        role = row.get("disc_role") or ""
        if singles.get(mast) == (row.get("packed") or "").strip():
            role = "S"
        uname = jmri_head_user_name(mast, role)
        if not uname:
            continue
        ports.setdefault(uname, []).append((row.get("port_id") or "").strip())
        if not signal.get(uname):
            signal[uname] = (row.get("signal_index") or "").strip()
    out: dict[str, str] = {}
    for name, pins in ports.items():
        comment = comment_from_port_ids(pins, label="Signal", index=signal[name])
        if comment:
            out[name] = comment
    return out


def stale_head_comments(files: devices.Files | None = None, path: Path | None = None) -> list[str]:
    """The lower level head rows of the device master whose wiring is not the comment wiring.csv gives them
    (load_wiring_head_comments of `path`), one line each; [] when they agree. build_device_map.py writes the head
    rows' wiring from wiring.csv, so a line here means it has not been run since wiring.csv changed. DevicesError
    when the master cannot be read; FactsError when wiring.csv or signal_head_plan.csv is missing (with no
    wiring.csv every head would pass unchecked)."""
    wiring_path = path or WIRING
    for need in (wiring_path, SIGNAL_HEAD_PLAN):
        if not need.is_file():
            raise FactsError(f"{core_paths.rel(need)} is missing: the lower level head check reads it")
    comments = load_wiring_head_comments(wiring_path)
    heads = {r.user_name: r for r in devices.load(files) if r.level == levels.LOWER and r.layer == "head"}
    out = [
        f"{name}: wiring.csv gives {want!r}, the device master has {heads[name].wiring!r}"
        for name, want in sorted(comments.items())
        if name in heads and heads[name].wiring != want
    ]
    out += [
        f"{name}: in wiring.csv but no lower level head row of the device master"
        for name in sorted(set(comments) - set(heads))
    ]
    return out


def main() -> int:
    """Check the wiring comments of the lower level signal heads in the device master against wiring.csv
    (stale_head_comments): 0 when they agree, 1 naming each head that differs (run
    jmri/build/schematic/build_device_map.py), 2 when the master, wiring.csv or signal_head_plan.csv cannot be read."""
    paths.exit_if_overridden(Path(__file__).name)
    try:
        stale = stale_head_comments()
    except (devices.DevicesError, FactsError) as exc:
        print(f"check_bean_comments.py: {exc}", file=sys.stderr)
        return 2
    for line in stale:
        print(f"check_bean_comments.py: {line}", file=sys.stderr)
    if stale:
        print("check_bean_comments.py: run python3 jmri/build/schematic/build_device_map.py", file=sys.stderr)
        return 1
    print("device master: head comments current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
