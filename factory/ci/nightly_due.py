#!/usr/bin/env hart-python
"""Whether nightly.yml's run is due: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

# why: under the 24 hours of a day, so a run that started late still leaves the next day's run due
WINDOW = timedelta(hours=20)
# why: nightly.yml cancels the runs this script turns away; they must not hold off the next one
NO_VERDICT = frozenset({"cancelled", "skipped", "neutral", "stale"})


class Verdict(NamedTuple):
    due: bool
    reason: str


def created(run: dict) -> datetime:
    at = datetime.fromisoformat(str(run["createdAt"]).replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise ValueError(f"createdAt without a zone: {run['createdAt']}")
    return at


def counts(run: dict) -> bool:
    if run.get("status") != "completed":
        return True
    return run.get("conclusion") not in NO_VERDICT


def decide(runs: Sequence[dict], run_id: int, event: str, now: datetime) -> Verdict:
    if event != "schedule":
        return Verdict(True, f"a {event} run is always due")
    for run in runs:
        if int(run["databaseId"]) == run_id or not counts(run):
            continue
        at = created(run)
        if now - at < WINDOW:
            state = run.get("conclusion") or run.get("status")
            return Verdict(False, f"run {run['databaseId']} ({state}) was created at {at:%Y-%m-%d %H:%M} UTC")
    return Verdict(True, f"no run of the last {WINDOW.total_seconds() / 3600:g} hours")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-id", type=int, required=True, help="this run's id (github.run_id), left out of the count")
    ap.add_argument("--event", required=True, help="github.event_name")
    args = ap.parse_args(argv)
    try:
        runs = json.load(sys.stdin)
        if not isinstance(runs, list) or not all(isinstance(r, dict) for r in runs):
            raise ValueError("not a list of runs")
        verdict = decide(runs, args.run_id, args.event, datetime.now(UTC))
    except (ValueError, KeyError, TypeError) as exc:
        # why: a red due job counts as a verdict and holds off every slot for WINDOW; an extra run costs less
        print(f"nightly_due: cannot read the run list ({exc}); the run goes on", file=sys.stderr)
        verdict = Verdict(True, "the run list could not be read")
    print(f"due={'true' if verdict.due else 'false'}")
    print(f"{'due' if verdict.due else 'not due'}: {verdict.reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
