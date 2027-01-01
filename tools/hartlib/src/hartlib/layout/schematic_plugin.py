"""The public schematic-maps plugin, whose `schematic` package this repo builds with. Importing this module puts it on
the path, so a module that reads the package imports this one first."""

from __future__ import annotations

import os
from pathlib import Path

from .. import root

# This checkout's submodule, or SCHEMATIC_PLUGIN for a trial of other plugin code (publish_draft.plugin checks the pin).
PLUGIN = Path(
    os.environ.get("SCHEMATIC_PLUGIN") or root.REPO_ROOT / "external/model-railroad-skills/plugins/schematic-maps"
)
if PLUGIN.is_dir():
    root.use(".", root=PLUGIN)
