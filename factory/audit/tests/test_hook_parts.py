from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")
import subagent_git  # noqa: E402
import subagent_interp  # noqa: E402


class GhApiParts(unittest.TestCase):
    def test_the_endpoint_and_each_field_spelling(self) -> None:
        args = ["repos/o/r/pulls", "-f", "a=1", "--raw-field=b=2", "-Fc=3", "--field", "d=4"]
        self.assertEqual(
            subagent_git.gh_api_parts(args),
            ("repos/o/r/pulls", [("-f", "a=1"), ("--raw-field", "b=2"), ("-F", "c=3"), ("--field", "d=4")]),
        )

    def test_a_method_input_or_short_cluster_that_sends_gives_none(self) -> None:
        for args in (["-X", "POST", "x"], ["--method=POST", "x"], ["--input=f", "x"], ["-iX", "x"], ["-if", "x"]):
            with self.subTest(args=args):
                self.assertIsNone(subagent_git.gh_api_parts(args))

    def test_a_value_option_skips_its_value_and_the_first_plain_word_is_the_endpoint(self) -> None:
        self.assertEqual(subagent_git.gh_api_parts(["--jq", ".x", "user", "more"]), ("user", []))
        self.assertEqual(subagent_git.gh_api_parts(["-", "user"]), ("user", []))


class ScriptIndex(unittest.TestCase):
    def test_the_script_word_comes_after_options_and_their_values(self) -> None:
        self.assertEqual(1, subagent_interp.script_index("python3", ["-u", "x.py"]))
        self.assertEqual(2, subagent_interp.script_index("python3.11", ["-W", "ignore", "x.py"]))
        self.assertEqual(1, subagent_interp.script_index("bash", ["-x", "t.sh"]))

    def test_inline_code_gives_minus_one(self) -> None:
        self.assertEqual(-1, subagent_interp.script_index("python3", ["-c", "print(1)"]))


if __name__ == "__main__":
    unittest.main()
