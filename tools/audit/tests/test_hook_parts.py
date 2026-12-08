from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(".claude/hooks")
import cd_places  # noqa: E402
import subagent_git  # noqa: E402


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


class CdPlaces(unittest.TestCase):
    def test_redirections_and_a_trailing_comment_are_not_words(self) -> None:
        self.assertEqual(cd_places.without_redirects(["git", "log", "2>&1", ">", "out", "-1"]), ["git", "log", "-1"])
        self.assertEqual(cd_places.uncommented(["checkout", "main", "#", "note"]), ["checkout", "main"])

    def test_cd_dest_is_none_where_the_text_does_not_show_the_folder(self) -> None:
        self.assertEqual(cd_places.cd_dest(["cd", "-P", "--", "/w/a"]), "/w/a")
        self.assertEqual(cd_places.cd_dest(["cd"]), os.path.expanduser("~"))
        for words in (["cd", "-"], ["cd", "$D"], ["popd"], ["pushd"], ["pushd", "+1"], ["cd", "a", "b"]):
            with self.subTest(words=words):
                self.assertIsNone(cd_places.cd_dest(words))

    def test_a_cd_in_an_ended_subshell_does_not_move_later_commands(self) -> None:
        self.assertEqual(cd_places.places("/w", [(("(1",), "a")], ()), {"/w"})
        self.assertEqual(cd_places.places("/w", [((), "a")], ()), {"/w/a"})
        self.assertEqual(cd_places.places("/w", [(("-1",), "a")], ()), {"/w", "/w/a"})
        self.assertEqual(cd_places.places("/w", [((), None)], ()), {None})


if __name__ == "__main__":
    unittest.main()
