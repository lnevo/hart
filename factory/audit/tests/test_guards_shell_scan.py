# why: shell_scan.py is the scanner shell_parse.py splits lines with; command text is data here, never run
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import guards_case  # noqa: E402, F401  # why: it points the block log at a temporary file before a hook module loads

hartlib.root.use(".claude/hooks")
import shell_parse  # noqa: E402
import shell_scan  # noqa: E402


def scan(text: str) -> tuple[list[list[str]], list[str]]:
    parts, subs = shell_scan._Scanner(text).scan()
    return [p.words for p in parts], [s for _p, s in subs]


class Scanner(unittest.TestCase):
    def test_parts_split_at_separators_and_keep_redirects(self) -> None:
        words, subs = scan("a 1; b && c | d 2>&1")
        self.assertEqual(words, [["a", "1"], ["b"], ["c"], ["d", "2>&1"]])
        self.assertEqual(subs, [])

    def test_substitutions_nested_and_backticks(self) -> None:
        words, subs = scan('echo "$(git log $(cat f))" `date`')
        self.assertEqual(subs, ["git log $(cat f)", "date"])
        self.assertEqual(words[0][1], shell_scan.QUOTED_DOLLAR + "(git log $(cat f))")

    def test_quotes_mark_a_literal_dollar(self) -> None:
        words, _subs = scan("echo '$HOME' \\$x $'a'")
        self.assertEqual(
            words,
            [["echo", shell_scan.LITERAL_DOLLAR + "HOME", shell_scan.LITERAL_DOLLAR + "x", shell_scan.ANSI_C + "a"]],
        )

    def test_heredoc_body_is_stdin_and_expands_unless_quoted(self) -> None:
        parts, subs = shell_scan._Scanner("cat <<EOF\nx $(id)\nEOF\ncat <<'Q'\n$(no)\nQ\n").scan()
        self.assertEqual([p.stdin for p in parts], [["x $(id)"], ["$(no)"]])
        self.assertEqual([s for _p, s in subs], ["id"])

    def test_heredoc_with_no_closing_line_runs_to_the_end(self) -> None:
        self.assertEqual(shell_scan._heredoc_body("a\nb", 0, "EOF", False), ("a\nb", 3))

    def test_match_paren_skips_quotes_and_heredocs(self) -> None:
        text = "$(echo ')' \"(\" <<E\n)\nE\n)"
        self.assertEqual(shell_scan._match_paren(text, 1), len(text) - 1)

    def test_unbalanced_text_raises_the_error_shell_parse_names(self) -> None:
        self.assertIs(shell_parse.ParseError, shell_scan.ParseError)
        for text in ("echo 'a", 'echo "a', "echo `a", "echo $(a", "cat <<"):
            with self.subTest(text=text), self.assertRaises(shell_parse.ParseError):
                shell_scan._Scanner(text).scan()


if __name__ == "__main__":
    unittest.main()
