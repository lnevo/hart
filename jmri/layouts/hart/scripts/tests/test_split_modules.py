"""The modules split out of analyze.py; docs/jmri/speedmatching/README.md"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts", "jmri/layouts/hart/scripts/speedmatch")
import analyze  # noqa: E402
import analyze_log  # noqa: E402
import analyze_report  # noqa: E402

ANALYZE_LOG = ("CFG_KEYS", "STATES", "_LogParser", "check_names", "parse_pass_log")
ANALYZE_REPORT = (
    "EVENT_FIELDS",
    "PROFILE_FIELDS",
    "Comparison",
    "Drift",
    "Key",
    "compare",
    "first_by_step",
    "fmt",
    "latest_runs",
    "pairings",
    "step_label",
    "top_drift",
    "write_events",
    "write_outputs",
)


class StillImportable(unittest.TestCase):
    def assert_same(self, script, module, names) -> None:
        for name in names:
            with self.subTest(name=name):
                self.assertIs(getattr(script, name), getattr(module, name))

    def test_analyze_names(self) -> None:
        self.assert_same(analyze, analyze_log, ANALYZE_LOG)
        self.assert_same(analyze, analyze_report, ANALYZE_REPORT)


class AnalyzeParts(unittest.TestCase):
    def test_a_pass_log_reads_from_analyze_log(self) -> None:
        lines = [
            "1.000 RUN loco=CSX 2121 direction=forward",
            "1.500 PATH BS A,BS B",
            "2.000 PASS step=24 from=BS A to=BS B",
            "3.000 SENS BS A ACTIVE",
            "4.000 SENS BS B ACTIVE",
            "5.000 PASSDONE reason=passed",
        ]
        (one,) = analyze_log.parse_pass_log(lines, "p.log")
        self.assertEqual((one["step"], one["path"], one["reason"]), (24, ["BS A", "BS B"], "passed"))
        self.assertEqual([e.sensor for e in one["events"]], ["BS A", "BS B"])

    def test_fmt_and_step_label(self) -> None:
        self.assertEqual((analyze_report.fmt(None), analyze_report.fmt(1.26)), ("", 1.3))
        row = {"step": 96, "occurrence": 2}
        self.assertEqual(analyze_report.step_label(row), "96#2")  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
