#!/usr/bin/env hart-python
"""make land: lands a PR with one commit of origin/main. It stands alone: standard library only, nothing of the checkout."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

MAIN = "refs/remotes/origin/main"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE).stdout


def main(argv: list[str]) -> int:
    if argv[:1] != ["land"]:
        print("make land: use make land PR=N", file=sys.stderr)
        return 2
    try:
        git("fetch", "-q", "origin", f"+refs/heads/main:{MAIN}")
        commit = git("rev-parse", "--verify", f"{MAIN}^{{commit}}").decode().strip()
        code = git("-c", "core.autocrlf=false", "archive", commit, "factory", "tools/hartlib")
        with tempfile.TemporaryDirectory(prefix="hart-land-", ignore_cleanup_errors=True) as copy:
            subprocess.run(["tar", "-xf", "-", "-C", copy], input=code, check=True)
            env = {**os.environ, "HART_LAND_COMMIT": commit}
            return subprocess.run([sys.executable, "-I", f"{copy}/factory/ship.py", *argv], env=env).returncode
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"make land: nothing landed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
