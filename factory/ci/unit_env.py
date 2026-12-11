#!/usr/bin/env hart-python
from __future__ import annotations

import sys
from collections.abc import Mapping

# why: #2005's test passed on the Mac and the PR run, failed on main's push run (GITHUB_EVENT_NAME=push; #2009)
CLEARED = (
    "GITHUB_ACTIONS",
    "GITHUB_EVENT_NAME",
    "GITHUB_EVENT_PATH",
    "GITHUB_REF",
    "GITHUB_HEAD_REF",
    "GITHUB_BASE_REF",
    "HART_PR_BODY",
    "HART_TABLES",
    # why: a check.sh run with CHECK_ONLY (make ready's remote heavy pass, F16) leaked it into unit jobs whose tests run
    # why: check.sh themselves, so test_check_sh_guards ran the wrong jobs (11 of 13 failed)
    "CHECK_ONLY",
)


def unit_env(environ: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in environ.items() if k not in CLEARED}


def main() -> int:
    print("\n".join(CLEARED))
    return 0


if __name__ == "__main__":
    sys.exit(main())
