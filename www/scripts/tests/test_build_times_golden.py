"""The golden gate's per-step series of the build-times feed: lane T6a of wiki/projects/timings.md."""

import json
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_feed as feed  # noqa: E402
import build_times_golden as golden  # noqa: E402

GOLDEN_TOML = hartlib.root.REPO_ROOT / "factory/pipeline/golden.toml"
WWW = hartlib.root.REPO_ROOT / "www"


def golden_row(stamp: str, step: str, secs: int, result: str = "ok") -> list[str]:
    return [stamp, "golden", step, str(secs), result, "built", "hart", "", "", "", "commit=abc host=mac"]


class GoldenSteps(unittest.TestCase):
    def test_the_steps_are_golden_toml_s_builds_in_order(self) -> None:
        # why: [inputs] names the built-in steps (publications, site data), [[step]] the builds golden.toml adds; the
        # why: package step runs only in snapshot_outputs.py snapshot --package, never in the gate
        data = tomllib.loads(GOLDEN_TOML.read_text(encoding="utf-8"))
        named = [*(k for k in data["inputs"] if k != "package"), *(s["name"] for s in data["step"])]
        self.assertEqual(named, [step for step, _words in golden.GOLDEN_STEPS])

    def test_an_ok_row_is_a_point_of_its_step_s_series_and_a_failed_one_is_not(self) -> None:
        rows = [
            golden_row("2026-12-22T10:00:00Z", "site", 160),
            golden_row("2026-12-22T10:01:00Z", "wiring-deck", 12, "failed"),
            golden_row("2026-12-22T10:02:00Z", "site-data", 41),
        ]
        got = feed.flow_series(rows)
        self.assertEqual(got["golden-step-site"], [["2026-12-22T10:00:00Z", 160]])
        self.assertEqual(got["golden-step-site-data"], [["2026-12-22T10:02:00Z", 41]])
        self.assertEqual(got["golden-step-wiring-deck"], [])

    def test_each_series_has_a_plain_label_from_the_local_log(self) -> None:
        self.assertEqual(
            feed.describe("golden-step-site"),
            ("Golden gate build, the full site step (each build of a base or head)", "local log"),
        )
        for step, _words in golden.GOLDEN_STEPS:
            label, source = feed.describe(golden.series_id(step))
            self.assertTrue(label.startswith("Golden gate build, "), label)
            self.assertEqual(source, "local log")

    def test_the_feed_holds_a_series_only_for_steps_with_a_row_and_gives_it_the_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log, out = Path(tmp) / "log.tsv", Path(tmp) / "feed.json"
            log.write_text("\t".join(golden_row("2026-12-22T10:00:00Z", "site", 160)) + "\n", encoding="utf-8")
            got = {s["id"]: s for s in feed.build(out, 30, False, log)["series"]}
        self.assertEqual(got["golden-step-site"]["points"], [["2026-12-22T10:00:00Z", 160, "mac"]])
        self.assertEqual(got["golden-step-site"]["source"], "local log")
        self.assertNotIn("golden-step-publications", got)

    def test_the_admin_page_lists_the_same_steps_and_shows_them_under_the_tests_step(self) -> None:
        js = (WWW / "admin/build-times.js").read_text(encoding="utf-8")
        listed = re.search(r"const GOLDEN_STEPS = (\[.*?\]\]);", js, re.S)
        self.assertIsNotNone(listed)
        self.assertEqual(json.loads(listed.group(1)), [list(s) for s in golden.GOLDEN_STEPS])
        page = (WWW / "admin/eng/index.html").read_text(encoding="utf-8")
        self.assertIn("const GOLDEN = BT.GOLDEN_STEPS.map(", page)
        self.assertIn('concat(id === "unit" ? GOLDEN : [])', page)


if __name__ == "__main__":
    unittest.main()
