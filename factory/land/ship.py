#!/usr/bin/env hart-python
"""make land: lands a PR with one commit of origin/main. It stands alone: standard library only, nothing of the checkout."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

MAIN = "refs/remotes/origin/main"
LOGIN = ("GIT_SSH", "GIT_SSH_COMMAND", "GIT_ASKPASS", "GIT_TERMINAL_PROMPT")
ENV = {k: v for k, v in os.environ.items() if k in LOGIN or not k.startswith(("GIT_", "GH_REPO", "GH_HOST"))}
ENV["GIT_NO_REPLACE_OBJECTS"] = "1"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE, env=ENV).stdout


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
            env = {**ENV, "HART_LAND_COMMIT": commit}
            return subprocess.run([sys.executable, "-I", f"{copy}/factory/ship.py", *argv], env=env).returncode
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"make land: nothing landed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
