"""Digicon turnout IO: each switch's JMRI M2T address and user name.

The turnout and its hardware are switch facts in jmri/layouts/hart/data/ (switches.csv, the device master).
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")

import layout_facts as facts  # noqa: E402

ROOT = paths.REPO_ROOT
HART_PANEL = paths.TABLES_XML


def load_turnouts(root: ET.Element | None = None, switches: dict | None = None) -> dict[str, tuple[str, str]]:
    """layout_ident → (DECADDR, USER_NAME) for M2T, one per lower level switch in switches.csv.

    The address is the switch's M2T hardware (its turnout row's system_name in the device master); the user name is
    its public name, Switch N. A switch whose hardware is not an M2T turnout in
    tables.xml is skipped with a message. `switches`: the switches when the caller
    loaded them already (hartlib.layout.railroad), else layout_facts.load_switches().
    """
    m2t = {
        tables.system_name(t)
        for t in tables.turnouts(root if root is not None else tables.read(HART_PANEL))
        if tables.system_name(t).startswith("M2T")
    }
    out: dict[str, tuple[str, str]] = {}
    for sw in (facts.load_switches() if switches is None else switches).values():
        if sw.hardware not in m2t:
            print(f"TURNOUT SKIP: {sw.le_ident} unresolved {sw.hardware or sw.turnout}", file=sys.stderr)
            continue
        out[sw.le_ident] = (sw.hardware[3:], sw.turnout)
    return out
