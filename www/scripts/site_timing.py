"""Per-part timings of the site build, for the step-timings log: archive/history/wiki/projects/timings.md, lane T4a.

One row per part of prepare_site.py (runner `site-check`, step the part's name), written through
factory/pipeline/timing_rows.py. A row made under make ready carries `run=<id>` in its detail (timing_rows.marks), so
the feed can hang the parts under that run; `build-total` is the whole prepare_site.py run and the parts are its children; check_portal_build.py adds
`check-total` and its own parts (`check-*`). No parent field exists in the log, so the tie is the shared `run=` word
and the runner name `site-check`.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

RUNNER = "site-check"
MIN_SECONDS = (
    1.0  # why: a part under this is noise in the log, unless the caller names it always (the four the order named)
)


def _writer():
    # why: a timing is a record, never a reason the build fails; no log writer (a copy of www/ alone) means no rows
    found = next(
        (
            p / "factory/pipeline/timing_rows.py"
            for p in Path(__file__).resolve().parents
            if (p / "factory/pipeline/timing_rows.py").is_file()
        ),
        None,
    )
    if found is None:
        return None
    if str(found.parent) not in sys.path:
        sys.path.append(str(found.parent))
    try:
        import timing_rows
    except Exception:  # noqa: BLE001  # why: a failing import must never break the site build
        return None
    return timing_rows


class Part:
    """What `part` yields: a stage that stops the build by returning, not raising, marks itself failed here."""

    failed = False

    def ok(self, passed: bool) -> bool:
        """Mark the part failed when `passed` is false; return `passed`."""
        self.failed = self.failed or not passed
        return passed

    def status(self, code: int) -> int:
        """Mark the part failed when the exit code is not 0; return the code."""
        self.failed = self.failed or code != 0
        return code


@contextmanager
def part(name: str, always: bool = False) -> Iterator[Part]:
    """Time the block; write its row when it took MIN_SECONDS or more, or `always`. A raise or `failed` marks it failed."""
    began = time.monotonic()
    state = Part()
    result = "ok"
    try:
        yield state
    except BaseException:
        state.failed = True
        raise
    finally:
        result = "failed" if state.failed else "ok"
        seconds = time.monotonic() - began
        if always or seconds >= MIN_SECONDS or result == "failed":
            if (writer := _writer()) is not None:
                writer.record(RUNNER, name, seconds, result)
