"""The status build's two reads of the Pi over one ssh login: the lamps' services, then what it holds unsaved."""

from __future__ import annotations

import contextlib
import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import headquarters
import layout

WAIT = 30  # why: seconds for both reads together, as long as each alone had


def read(repo: Path, run: Callable[..., Any] = subprocess.run) -> tuple[dict[str, str], list[str] | None]:
    end = time.monotonic() + WAIT
    # why: /tmp, not $TMPDIR: a socket's path must stay under about 104 bytes
    with tempfile.TemporaryDirectory(prefix="hart-ssh.", dir="/tmp", ignore_cleanup_errors=True) as folder:
        socket = Path(folder) / "pi"  # why: the name and the two settings below are ssh_opts_init's in deploy/common.sh
        shared = ("-o", "ControlMaster=auto", "-o", f"ControlPath={socket}", "-o", "ControlPersist=120")
        try:
            checks = layout.pi_checks(run, shared, WAIT)
            if checks == layout.UNKNOWN:  # why: a Pi that gave no answer is not waited for twice
                return checks, None
            env = {**os.environ, "HART_SSH_MUX_DIR": folder, "HART_SSH_MUX_PI": "1"}
            return checks, headquarters.pi_unsaved(repo, run, env, max(1.0, end - time.monotonic()))
        finally:
            if socket.exists():
                close(socket, run)


def close(socket: Path, run: Callable[..., Any]) -> None:
    with contextlib.suppress(OSError, subprocess.SubprocessError):  # why: else ControlPersist ends it
        run(["ssh", "-o", f"ControlPath={socket}", "-O", "exit", "pi"], capture_output=True, timeout=5)
