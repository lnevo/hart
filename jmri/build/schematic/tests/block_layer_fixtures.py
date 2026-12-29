"""Override rows and temporary files for the block_layer tests: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")
import block_layer as BL  # noqa: E402
import build_device_map as bdm  # noqa: E402
from hartlib.layout import devices  # noqa: E402

HEAD = ",".join(BL.block_override_rows.OVERRIDE_COLUMNS) + "\n"


def owned_switch_rows(files: devices.Files | None = None, path: Path | None = None) -> list[bdm.MasterCells]:
    """build_device_map.lower_level_switch_rows as master rows, the owner's values over them as owned_rows puts them."""
    files = files or bdm.device_files()
    field = devices.field_index(files)
    made = bdm.master_rows(bdm.lower_level_switch_rows(files, path))
    return [bdm.owner_over(r, field.get(devices.key_of(r))) for r in made]


def temp_file(name: str, text: str) -> Path:
    """`text` in a new file `name` in a new temporary folder, outside the repo."""
    p = Path(tempfile.mkdtemp()) / name
    p.write_text(text, encoding="utf-8")
    return p


def remove(p: Path) -> None:
    """The file and its folder, by full path (shutil.rmtree's relative unlinks look like repo writes to the guard)."""
    os.remove(p)
    os.rmdir(p.parent)
