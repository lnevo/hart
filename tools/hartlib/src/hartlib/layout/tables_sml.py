"""The Signal Mast Logic of the generated tables: the file of the logic and mast properties stock discovery wrote
(DISCOVERED, taken from a discovery Store by build_tables.py --discovered-from; the plugin's schematic.jmri_sml has its
form and merges it into the tables), and the Digicon boot rule (the Digicon masts' destinations stored disabled:
disable_digicon).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from . import paths
from . import schematic_plugin  # noqa: F401  puts the plugin on the path
from schematic import jmri_sml
from schematic.core import SchematicError
from ..core import paths as core_paths
from . import tables
from .tables_sections import TablesBuildError

DISCOVERED = paths.LAYOUT_DATA / "schematic" / "discovered_sml.xml"


def write_discovered(doc: ET.Element, path: Path = DISCOVERED) -> bool:
    """Write the discovered document (read_discovered reads it back); True when the bytes changed."""
    _checked(doc, path)  # never write what cannot be read back
    return tables.Tables(root=doc, path=path, prolog=jmri_sml.DISCOVERED_PROLOG, epilog=b"\n").save(path)


def read_discovered(path: Path = DISCOVERED) -> tuple[list[ET.Element], dict[str, ET.Element]]:
    """([<signalmastlogic>, ...], {mast user name: <properties>}) of the discovered file."""
    try:
        root = tables.read(path)
    except OSError as exc:
        raise TablesBuildError(
            f"{core_paths.rel(path)}: cannot read it ({exc.strerror}); run jmri/layouts/hart/scripts/run_sml_discover.sh"
        ) from exc
    except ET.ParseError as exc:
        raise TablesBuildError(f"{core_paths.rel(path)}: not XML ({exc})") from exc
    return _checked(root, path)


def _checked(root: ET.Element, path: Path) -> tuple[list[ET.Element], dict[str, ET.Element]]:
    """The discovered document at `root` read (schematic.jmri_sml.read_discovered), its error a TablesBuildError."""
    try:
        logics, props = jmri_sml.read_discovered(root, core_paths.rel(path))
    except SchematicError as exc:
        raise TablesBuildError(str(exc)) from exc
    return logics, props


# ---------------------------------------------------------------- Digicon boot rule

_LCOS_HEAD = re.compile(r"\(IH\d+\)")


def digicon_masts(root: ET.Element, wiring: Path = paths.WIRING) -> set[str]:
    """The masts signal_coordinator.py takes over: with a wired head in wiring.csv (hartlib.layout.wiring.digicon_rows) and
    standing on wired LCOS heads (IH and digits) in `root`. A mast wiring.csv names that is on internal heads is never
    taken over."""
    from . import wiring as wiring_source  # here, not at the top: wiring imports railroad_facts
    from .railroad_facts import FactsError

    try:
        planned = {r["mast_user_name"] for r in wiring_source.digicon_rows(wiring)}
    except FactsError as exc:
        raise TablesBuildError(str(exc)) from exc
    wired = {tables.user_name(m) for m in tables.masts(root) if _LCOS_HEAD.search(tables.system_name(m))}
    return planned & wired


def disable_digicon(root: ET.Element, masts: set[str]) -> tuple[int, int]:
    """Set <enabled>no</enabled> on every destination of the logic whose source is one of `masts`, so they boot
    disabled until signal_coordinator.py takes control. (flipped, already disabled)."""
    flipped = already = 0
    for logic in tables.mast_logics(root):
        if logic.get("source") not in masts:
            continue
        for dest in logic.findall("destinationMast"):
            en = dest.find("enabled")
            if en is None:
                raise TablesBuildError(f"logic {logic.get('source')} -> {dest.get('destination')} has no <enabled>")
            if en.text == "no":
                already += 1
            else:
                en.text = "no"
                flipped += 1
    return flipped, already


def enabled_digicon(root: ET.Element, masts: set[str]) -> list[tuple[str, str]]:
    """(source, destination) of each Digicon destination still enabled."""
    return [
        (logic.get("source") or "", d.get("destination") or "")
        for logic in tables.mast_logics(root)
        if logic.get("source") in masts
        for d in logic.findall("destinationMast")
        if (d.findtext("enabled") or "") != "no"
    ]
