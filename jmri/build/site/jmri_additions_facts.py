"""The counts, host lists and script parts behind/jmri-additions.html states, read from the checkout;
www/scripts/jmri_additions_page.py fills them in."""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import coordinator  # noqa: E402
from hartlib.core import paths  # noqa: E402
from hartlib.layout import tables as T  # noqa: E402
from hartlib.layout import devices  # noqa: E402
from hartlib.layout.levels import LOWER_TEXT, MAIN_UPPER_TEXTS  # noqa: E402

ROOT = paths.REPO_ROOT
DATA = "jmri/layouts/hart/data"  # the master is under it (devices.master_path)
DEVICE_LEVELS = {"main and upper": MAIN_UPPER_TEXTS, "staging": (LOWER_TEXT,)}  # each group of masts' levels
COORDINATOR = "jmri/scripts/signal_coordinator.py"
PANEL_STATUS = "jmri/layouts/hart/scripts/panel_status.py"
TABLES = "jmri/layouts/hart/output/tables.xml"
SPLIT_SCRIPTS = (COORDINATOR, PANEL_STATUS)  # the Jython scripts whose code is split into parts beside them
# Every host installs the jython of one list (tools/hosts/pi/jython_scripts.txt, read by jython_list.sh; Windows reads
# it with tools/hosts/windows/jython_list.ps1): the rows of these roles are each host's scripts; the sibling and part
# rows are parts of the split scripts.
JYTHON_LIST = "tools/hosts/pi/jython_scripts.txt"
JYTHON_READER = "tools/hosts/pi/jython_list.sh"
LIST_ROLES = {"Pi": ("startup", "macpi", "pi"), "Windows": ("startup",), "Mac": ("startup", "macpi")}


class PageError(Exception):
    pass


# The loader both split scripts import their modules with (jmri/scripts/jython_siblings.py): shipped beside them.
SIBLING_LOADER = "jython_siblings.py"


def _siblings(root: Path) -> set[str]:
    """The .py files of the modules signal_coordinator.py loads and of the parts panel_status.py runs
    (hartlib.layout.coordinator), and the loader they share: shipped as parts of those scripts."""
    try:
        return {f"{m}.py" for script in SPLIT_SCRIPTS for m in coordinator.sibling_modules(root / script)} | {
            SIBLING_LOADER
        }
    except coordinator.CoordinatorError as e:
        raise PageError(str(e)) from e


def _lcos(root: Path) -> coordinator.LcosRule:
    """signal_coordinator.py's LCOS head rule, imported from the sml_lcos.py under `root`."""
    try:
        return coordinator.lcos_rule(root / coordinator.LCOS_RULE.relative_to(paths.REPO_ROOT))
    except coordinator.CoordinatorError as e:
        raise PageError(str(e)) from e


def lcos_heads(sys_name: str, rule: coordinator.LcosRule) -> list[str]:
    """The LCOS heads in a mast's system name: each "(IH<digits>)" the rule finds, without its brackets, that the
    rule enrols."""
    return [h for h in (m[1:-1] for m in rule.in_mast.findall(sys_name)) if rule.is_head(h)]


def jython_rows(root: Path = ROOT) -> list[tuple[str, str]]:
    """The (role, path) rows of JYTHON_LIST as its reader, jython_list.sh, prints them; PageError with the reader's
    message when it refuses the list."""
    try:
        done = subprocess.run(
            [
                "bash",
                "-c",
                'source "$1" && jython_list "$2"',
                "jython_list",
                str(root / JYTHON_READER),
                str(root / JYTHON_LIST),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise PageError("cannot run %s: %s" % (JYTHON_READER, e)) from e
    if done.returncode != 0:
        raise PageError("%s: %s" % (JYTHON_LIST, done.stderr.strip() or "jython_list.sh failed"))
    return [(role, path) for role, path in (line.split(" ", 1) for line in done.stdout.splitlines())]


def host_lists(root: Path = ROOT) -> dict[str, set[str]]:
    """The Jython scripts each host's deploy copies into its profile's jython folder. The modules
    signal_coordinator.py loads and the parts panel_status.py runs are parts of them, not scripts of their own,
    so they are left out."""
    parts = _siblings(root)
    rows = jython_rows(root)
    out = {
        host: {Path(path).name for role, path in rows if role in roles} - parts for host, roles in LIST_ROLES.items()
    }
    return out


def facts(root: Path = ROOT) -> dict:
    """Every number the page shows; a missing column or an unreadable file stops with a PageError."""
    try:
        return _facts(root)
    except KeyError as e:
        raise PageError("a column the page needs is missing: %s" % e) from e
    except ET.ParseError as e:
        raise PageError("%s does not parse: %s" % (TABLES, e)) from e


def _facts(root: Path) -> dict:
    planned = {}
    for label, levels in DEVICE_LEVELS.items():
        planned[label] = [
            r for _line, r in devices.device_map_lines(levels, devices.master_path(root / DATA)) if r["layer"] == "mast"
        ]
    masts = [m for rows in planned.values() for m in rows]
    hidden = [m for m in masts if m["role"] == "hidden"]

    rule = _lcos(root)
    tab = T.read(root / TABLES)
    field, field_masts = set(), 0
    for el in tab.iter():
        if isinstance(el.tag, str) and el.tag.endswith("signalmast") and el.find("systemName") is not None:
            sys_name = T.system_name(el)
            if lcos_heads(sys_name, rule):
                field.add(sys_name)
                field_masts += 1
                if T.user_name(el):
                    field.add(T.user_name(el))
    sources = tab.findall(".//signalmastlogics/signalmastlogic")
    if not sources:
        raise PageError("tables.xml has no Signal Mast Logic")
    wired_src = [s for s in sources if (s.findtext("sourceSignalMast") or "") in field]
    dests = lambda group: sum(len(s.findall("destinationMast")) for s in group)  # noqa: E731

    plant = {
        T.system_name(t)
        for t in tab.findall("./turnouts/turnout")  # the turnout table, as JMRI's manager
        if T.system_name(t).startswith(("M2T", "MTT")) and t.get("sensor1") and t.get("sensor2")
    }
    return {
        "planned": len(masts),
        "planned-mu": len(planned["main and upper"]),
        "planned-staging": len(planned["staging"]),
        "lit": len(masts) - len(hidden),
        "hidden": len(hidden),
        "wired": field_masts,
        "wired-dests": dests(wired_src),
        "other": len(sources) - len(wired_src),
        "other-dests": dests(sources) - dests(wired_src),
        "plant": len(plant),
        "hosts": host_lists(root),
        "parts": _parts(root),
    }


def _parts(root: Path) -> dict[str, tuple[str, ...]]:
    """Each split script's parts, in load order, keyed by the script's file name."""
    try:
        return {Path(script).name: coordinator.sibling_modules(root / script) for script in SPLIT_SCRIPTS}
    except coordinator.CoordinatorError as e:
        raise PageError(str(e)) from e


def gather(root: Path = ROOT) -> dict:
    """facts() as JSON holds it."""
    found = facts(root)
    return {**found, "hosts": {host: sorted(names) for host, names in found["hosts"].items()}}
