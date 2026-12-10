"""Control's paths outside the layout: wiki/decisions/ADR-044-platform-domains.md"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from ..core import paths as core_paths
from ..root import REPO_ROOT


def lcos_bridge() -> Path:
    """The LCOS bridge source: the external/lcos-bridge submodule, else a sibling clone."""
    sub = REPO_ROOT / "external" / "lcos-bridge"
    if (sub / "serial_to_mqtt.py").is_file():
        return sub
    sibling = REPO_ROOT.parent / "LCOS_ESP32_MQTT_Client"
    return sibling if sibling.is_dir() else sub


def pulled_stores_dir(root: Path | None = None) -> Path:
    """Where PanelPro Stores taken off a host are kept: ``HART_PULLED_DIR``, else <main checkout>/media/pulled-stores.
    Raises ValueError for a folder in a linked worktree or another repo, or in the main checkout but not git-ignored
    (a sweep would delete an unsplit Store, or it could reach a commit); a folder outside every checkout is fine.
    Nothing is made. The shell twin is hart_pulled_dir."""
    main = core_paths.main_checkout(root)
    value = os.environ.get("HART_PULLED_DIR", "").strip()
    folder = Path(value).expanduser() if value else main / "media" / "pulled-stores"
    probe = folder
    while not probe.is_dir():
        probe = probe.parent
    top = core_paths._git(probe, "rev-parse", "--show-toplevel")
    if top is not None:
        if Path(top).resolve() != main.resolve():
            raise ValueError(
                f"{folder} is inside the git checkout {top}; pulled Stores live in the main checkout's "
                "gitignored media/ (HART_PULLED_DIR), never in a worktree a sweep removes"
            )
        if (
            subprocess.run(["git", "-C", str(probe), "check-ignore", "-q", str(folder)], capture_output=True).returncode
            != 0
        ):
            raise ValueError(
                f"{folder} is inside the main checkout and not git-ignored; pulled Stores live in its "
                "gitignored media/ (HART_PULLED_DIR)"
            )
    return folder
