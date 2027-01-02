#!/usr/bin/env hart-python
"""Admin pages read build times from the feed: wiki/projects/gm-pages.md, lane L5."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ADMIN = hartlib.root.REPO_ROOT / "www" / "admin"
PAGES = (
    "../astro/src/pages/admin/index.astro",
    "hq/board.js",
    "hq/wire-data.js",
    "hq/office-cards.js",
    "hq/build-times-card.js",
    "hq/board-rows.js",
    "hq/readings.js",
    "../astro/src/pages/admin/eng/index.astro",
    "eng/run-defs.js",
    "eng/state.js",
    "eng/answers.js",
    "eng/periods.js",
    "eng/trace.js",
    "eng/stage-tasks.js",
    "eng/details.js",
    "eng/timeline.js",
    "eng/compare.js",
    "eng/start.js",
    "../astro/src/pages/admin/ops/index.astro",
    "ops/calendar.js",
    "ops/replies.js",
    "ops/invite-form.js",
    "ops/refresh.js",
    "../astro/src/pages/admin/super/index.astro",
    "super/projects.js",
    "super/summary.js",
    "super/office.js",
    "super/lanes-table.js",
    "super/report-cards.js",
    "../astro/src/pages/admin/rules/index.astro",
    "rules/data.js",
    "rules/tree.js",
    "rules/state.js",
    "rules/notes.js",
    "rules/directory.js",
    "rules/reading.js",
    "rules/desk.js",
    "rules/outbox.js",
    "rules/events.js",
    "../astro/src/pages/admin/signals/index.astro",
    "signals/clock.js",
    "signals/tabs.js",
    "signals/map.js",
    "signals/channels.js",
    "signals/sample-figures.js",
    "signals/feed-figures.js",
    "signals/feed-alerts.js",
    "signals/feed-latency.js",
    "signals/node-info.js",
    "signals/mesh-tab.js",
    "signals/feed-map.js",
    "signals/feed-reports.js",
    "signals/refresh.js",
    "../astro/src/pages/admin/system-map.astro",
)
# why: a number with a time unit, or a build-row array with a bare number, on a line that talks about a build or check
LITERAL = re.compile(r"(?<![\w.$-])\d+(?:\.\d+)?\s?(?:s|sec|min|minutes|seconds)\b(?!-)", re.I)
BUILD_ROW = re.compile(r"\[\s*\"build-[a-z]+\"\s*,[^\]]*\d")
TOPIC = re.compile(
    r"make (?:ready|panels|static)|golden|unit suite|local checks|pr checks|\bci\b|wall.?clock|build time|\bsuite\b",
    re.I,
)


def problems(name: str, text: str) -> list[str]:
    found = []
    lines = text.splitlines()
    for n, line in enumerate(lines, 1):
        near = " ".join(lines[max(0, n - 3) : n + 2])  # why: a label and its figure often sit on adjacent lines (dt/dd)
        if BUILD_ROW.search(line) or (LITERAL.search(line) and TOPIC.search(near)):
            found.append(f"{name}:{n}: hard-coded build time: {line.strip()[:100]}")
    return found


def scan(root: Path = ADMIN) -> list[str]:
    return [p for page in PAGES for p in problems(page, (root / page).read_text(encoding="utf-8"))]


def main() -> int:
    found = scan()
    for line in found:
        print(line)
    if found:
        print("Read the figure from the build-times feed (www/admin/build-times.js), or say 'not recorded'.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
