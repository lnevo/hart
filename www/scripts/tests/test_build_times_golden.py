"""The golden gate's per-step series of the build-times feed: lane T6a of wiki/projects/timings.md."""

import sys
import tomllib
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import build_times_golden as golden  # noqa: E402

GOLDEN_TOML = hartlib.root.REPO_ROOT / "factory/pipeline/golden.toml"


class GoldenSteps(unittest.TestCase):
    def test_the_steps_are_golden_toml_s_builds_in_order(self) -> None:
        # why: [inputs] names the built-in steps (publications, site data), [[step]] the builds golden.toml adds; the
        # why: package step runs only in snapshot_outputs.py snapshot --package, never in the gate
        data = tomllib.loads(GOLDEN_TOML.read_text(encoding="utf-8"))
        named = [*(k for k in data["inputs"] if k != "package"), *(s["name"] for s in data["step"])]
        self.assertEqual(named, [step for step, _words in golden.GOLDEN_STEPS])


if __name__ == "__main__":
    unittest.main()
