import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import build  # noqa: E402


class CardsTest(unittest.TestCase):
    def test_cards_carry_one_copy_of_the_grade_cutoffs(self):
        got = build.cards(
            json.dumps({"categories": [{"id": "code", "scale": 10, "scores": []}]}), "2026-11-30T12:00:00-05:00"
        )
        self.assertEqual(got["grades"]["letters"][0], "A+")
        self.assertEqual(set(got["grades"]["cutoffs"]), {"4", "10"})
        self.assertEqual(got["built"], "2026-11-30T12:00:00-05:00")
        self.assertEqual(got["counts"], [])

    def test_the_headline_is_the_recorded_score(self):
        scores = json.dumps(
            {"categories": [{"id": "ax", "scale": 10, "scores": [{"date": "2026-12-11", "value": 9.645}]}]}
        )
        got = build.cards(scores, "2026-12-12T08:00:00-05:00")
        self.assertEqual(
            got["categories"][0]["current"],
            {"value": 9.645, "date": "2026-12-11", "measured": False, "line": "", "mark": "old"},
        )
        self.assertIsNone(got["daily"])


class GitAdapterTest(unittest.TestCase):
    def test_an_exit_is_a_called_process_error_in_repo(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            build.git("rev-parse", "--verify", "--quiet", "refs/hart/no-such-ref")
        self.assertEqual(caught.exception.cmd[:3], ["git", "-C", str(build.REPO)])

    def test_a_hang_or_missing_git_raises_its_cause(self) -> None:
        for err in (subprocess.TimeoutExpired("git", 60), FileNotFoundError("git")):
            with mock.patch.object(build.git_cmd.subprocess, "run", side_effect=err):
                with self.assertRaises(type(err)) as caught:
                    build.git("status")
            self.assertIs(caught.exception, err)


if __name__ == "__main__":
    unittest.main()
