#!/usr/bin/env hart-python
"""The deploy lock's old path, for a checkout that still calls it (archive/history/wiki/projects/multi-lead.md ML-L2)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "tools/hosts/deploy")
from deploy_lock import (  # noqa: E402, F401  # why: the lock's helpers; the tests reach them here too
    DEPLOY,
    HELD,
    HOLDS_ENV,
    SESSIONS_ENV,
    add_commands,
    Hold,
    HoldError,
    ancestors,
    deploy_take,
    holds_dir,
    live,
    process_start,
    read,
    release,
    session_name,
    take,
    wait_seconds,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    add_commands(sub)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "deploy-take":
            return deploy_take(a.pid, a.what, a.where, wait_seconds())
        release(holds_dir() / DEPLOY, a.pid)  # why: a nested deploy's release finds its ancestor's lock; silent
        return 0
    except (HoldError, OSError) as err:
        print(f"holds: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
