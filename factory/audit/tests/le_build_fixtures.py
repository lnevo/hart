"""build_layout_le and the panel scripts loaded once, with level counts: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root as hl_root  # noqa: E402
from hartlib.layout import paths  # noqa: E402

ROOT, TABLES = hl_root.REPO_ROOT, paths.TABLES_XML  # TABLES: the generated tables.xml, which the build no longer reads


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


B = _load("build_layout_le", ROOT / "jmri/build/schematic/build_layout_le.py")
hl_root.use(paths.LAYOUT_SCRIPTS.name, root=paths.LAYOUT_SCRIPTS.parent)
AUDIT = _load("audit_panel_contracts", paths.LAYOUT_SCRIPTS / "audit_panel_contracts.py")
RENDER = _load("render_le_layout", paths.LAYOUT_SCRIPTS / "render_le_layout.py")


def _level_counts() -> tuple[int, int, int, int]:
    """(blocks, sensors, masts, heads) of the main and upper levels in the committed data: the blocks the build adds,
    the device map's block rows (the 107 Loop's halves, 225's corners and Track 227-241's halves among them) less the
    helix blocks, which are staging's beans (Track <plan name>, 2026-11-20/21), and the parts (links inside an OS block,
    each a block of its own, step 5 part 2); a virtual sensor for every block row, the helix blocks' too, which the
    parts share with their OS blocks; and masts.csv."""
    from hartlib.layout import devices

    helix = {h["block"] for h in sys.modules["plan_bands"].read_helix_tracks().values()}
    rows = [r["user_name"] for _n, r in devices.device_map_lines(("2", "3"), B.DEVICE_MAP) if r["layer"] == "block"]
    parts = devices.part_lines(("2", "3"), B.DEVICE_MAP)
    masts = B.read_level_masts()
    return (
        len([r for r in rows if r not in helix]) + len(parts),
        len(rows),
        len(masts),
        sum(len(r["heads"]) for r in masts),
    )


LEVEL_BLOCKS, LEVEL_SENSORS, LEVEL_MASTS, LEVEL_HEADS = _level_counts()


def anchor_panel(*anchors) -> str:
    """A panel of separate W|E boundaries, one anchor each (A1, A2, ...), the anchor's east slot holding `anchors`."""
    parts = []
    for i, mast in enumerate(anchors, 1):
        y = 100 * i
        east = f' eastboundsignalmast="{mast}"' if mast else ""
        parts += [
            f'<positionablepoint ident="EB{i}a" type="END_BUMPER" x="0" y="{y}" connect1name="T{i}a"/>',
            f'<positionablepoint ident="A{i}" type="ANCHOR" x="100" y="{y}" connect1name="T{i}a" '
            f'connect2name="T{i}b"{east}/>',
            f'<positionablepoint ident="EB{i}b" type="END_BUMPER" x="200" y="{y}" connect1name="T{i}b"/>',
            f'<tracksegment ident="T{i}a" blockname="W" connect1name="EB{i}a" type1="POS_POINT" '
            f'connect2name="A{i}" type2="POS_POINT"/>',
            f'<tracksegment ident="T{i}b" blockname="E" connect1name="A{i}" type1="POS_POINT" '
            f'connect2name="EB{i}b" type2="POS_POINT"/>',
        ]
    return "<LayoutEditor>" + "".join(parts) + "</LayoutEditor>"
