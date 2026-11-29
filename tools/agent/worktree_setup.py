"""The steps `make wt` runs in a new worktree that need nothing from git: the status page and the merge
drivers. tools/agent/worktrees.py imports both and calls them from `new`."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

STATUS_PAGE = "tools/ops/status_counts.py"  # builds the gitignored wiki/STATUS.md from wiki/status/ (ADR-038)


def build_status_page(path: Path) -> bool:
    """Build wiki/STATUS.md in the new worktree from its own STATUS_PAGE, so readers by path find it there too. A
    checkout from before ADR-038 has no folder to build from. Warn on stderr and return False when it fails."""
    script = path / STATUS_PAGE
    if not (path / "wiki/status").is_dir() or not script.is_file():
        return True
    try:
        done = subprocess.run([sys.executable, str(script), "--quiet"], cwd=path, capture_output=True, text=True,
                              timeout=60)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"warning: wiki/STATUS.md not built ({err}); run make status", file=sys.stderr)
        return False
    if done.returncode != 0:
        print(f"warning: wiki/STATUS.md: {(done.stdout + done.stderr).strip()}; run make status", file=sys.stderr)
        return False
    return True


MERGE_DRIVERS = "tools/ops/merge_pipeline_map.py"  # sets the pipeline map's git merge drivers (--install)


def install_merge_drivers(path: Path) -> bool:
    """Set the repo's git merge drivers from the new worktree's own copy of MERGE_DRIVERS. git config is shared by
    every worktree, so this is a no-op once set. A checkout without the script has no driver to set. Warn on stderr
    and return False when it fails; what it changed goes to stderr too (stdout is the worktree path)."""
    script = path / MERGE_DRIVERS
    if not script.is_file():
        return True
    try:
        done = subprocess.run([sys.executable, str(script), "--install", "--repo", str(path)], capture_output=True,
                              text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"warning: could not set the git merge drivers ({err}); run python3 {MERGE_DRIVERS} --install",
              file=sys.stderr)
        return False
    if done.returncode != 0:
        print(f"warning: could not set the git merge drivers: {done.stderr.strip()}; run python3 {MERGE_DRIVERS} "
              f"--install", file=sys.stderr)
        return False
    if done.stdout.strip():
        print(done.stdout.strip(), file=sys.stderr)
    return True
