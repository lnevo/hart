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
# why: tests that ran ready.main() wrote fake "ready" rows into ~/.cache/hart/events (2026-12-14, #2629, #2634);
# why: HART_EVENTS_DIR=off makes factory/agent/events.py write nothing. A caller's own value wins; "" counts as unset,
# why: since events.py reads HART_EVENTS_DIR="" as the real log
DEFAULTS = (("HART_EVENTS_DIR", "off"),)
# why: a unit run always gets a Windows box name that cannot resolve, even when the shell exported a real one: unit_env()
# why: and the --forced lines that check.sh and docs_checks.sh set. A test that needs a value passes it in its own env dict
# why: and an empty HART_STEP_TIMINGS_LOG: the step-timings writers (step_timings.sh, run_progress.py) then write nothing,
# why: so a test's fake ready or review rows never reach the real log (2026-12-22, timings lane T1). A test that reads
# why: rows sets its own log in its env or with mock.patch.dict
FORCED = (("HART_WIN_SSH", "unit@x.invalid"), ("HART_STEP_TIMINGS_LOG", ""))
USAGE = "unit_env.py [--defaults|--forced]: the names a unit test never inherits, or the NAME=value lines it gets unless set"


def unit_env(environ: Mapping[str, str]) -> dict[str, str]:
    env = {k: v for k, v in environ.items() if k not in CLEARED}
    for name, value in DEFAULTS:
        if not env.get(name):
            env[name] = value
    env.update(FORCED)
    return env


def main(argv: list[str]) -> int:
    if argv == ["--defaults"]:
        print("\n".join(f"{name}={value}" for name, value in DEFAULTS))
        return 0
    if argv == ["--forced"]:
        print("\n".join(f"{name}={value}" for name, value in FORCED))
        return 0
    if argv:
        print(USAGE, file=sys.stderr)
        return 2
    print("\n".join(CLEARED))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
