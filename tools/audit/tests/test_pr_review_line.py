"""make reviewed PR=N TEXT=..., lane P-L37 of wiki/projects/process-reset.md; GitHub is a fake gh."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("tools/agent")
import land  # noqa: E402
import pr_review_line  # noqa: E402

LINE = (
    "Reviewed: high review in the lane workflow, 2 finding(s), 1 fixed after finding-verifier, "
    "1 dropped by finding-verifier (wrong or a nit)"
)


class FakeGh:
    def __init__(self, body: str, *, keep: bool = True) -> None:
        self.body, self.keep = body, keep
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args[:2] == ["pr", "edit"]:
            new = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
            self.body = new if self.keep else self.body
            return ""
        return json.dumps({"body": self.body})

    def edits(self) -> int:
        return sum(c[:2] == ["pr", "edit"] for c in self.calls)


def run(gh: FakeGh, *argv: str) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        code = pr_review_line.main(list(argv), gh)
    return code, err.getvalue()


class ReviewedLine(unittest.TestCase):
    def test_adds_the_line_at_the_end(self) -> None:
        gh = FakeGh("Lane P-L99 of x\n\nWhat changed.\n")
        self.assertEqual((0, ""), run(gh, "12", LINE))
        self.assertEqual(f"Lane P-L99 of x\n\nWhat changed.\n\n{LINE}\n", gh.body)
        self.assertIn(["pr", "edit", "12", "--body-file"], [c[:4] for c in gh.calls])
        self.assertTrue(land.REVIEWED.search(gh.body))

    def test_replaces_the_last_line_in_place_and_keeps_the_rest(self) -> None:
        old = "Lane x\nReviewed: low review, 0 finding(s)\nmiddle\n  reviewed: again, 3 findings\nend\n"
        gh = FakeGh(old)
        self.assertEqual(0, run(gh, "12", LINE)[0])
        self.assertEqual(f"Lane x\nReviewed: low review, 0 finding(s)\nmiddle\n  {LINE}\nend\n", gh.body)

    def test_a_note_with_no_count_is_kept_and_the_review_line_replaced(self) -> None:
        note = "Reviewed: by the owner on the bench, see notes"
        self.assertEqual(f"a\n{note}\n\n{LINE}\n", pr_review_line.with_line(f"a\n{note}\n", LINE))
        old = f"a\nReviewed: low review, 0 finding(s)\n{note}\n"
        self.assertEqual(f"a\n{LINE}\n{note}\n", pr_review_line.with_line(old, LINE))

    def test_a_fenced_line_is_left_alone_and_line_endings_stay(self) -> None:
        old = "a\r\n```\r\nReviewed: example, 3 findings\r\n```\r\nReviewed: real, 1 findings\r\n"
        new = "a\r\n```\r\nReviewed: example, 3 findings\r\n```\r\n" + LINE + "\r\n"
        self.assertEqual(new, pr_review_line.with_line(old, LINE))
        only_fenced = "a\r\n~~~~\r\nReviewed: example, 3 findings\r\n```\r\n~~~~\r\nend"
        self.assertEqual(f"{only_fenced}\r\n\r\n{LINE}\r\n", pr_review_line.with_line(only_fenced, LINE))
        self.assertEqual(f"tail\n\n{LINE}\n", pr_review_line.with_line("tail", LINE))

    def test_prepends_the_prefix(self) -> None:
        gh = FakeGh("")
        self.assertEqual(0, run(gh, "12", "/code-review high, 0 findings")[0])
        self.assertEqual("Reviewed: /code-review high, 0 findings\n", gh.body)

    def test_the_same_line_twice_edits_once(self) -> None:
        gh = FakeGh(f"Lane x\n\n{LINE}\n")
        self.assertEqual(0, run(gh, "12", LINE)[0])
        self.assertEqual(0, gh.edits())

    def test_refuses_empty_multiline_countless_and_the_example(self) -> None:
        for text, why in (
            ("", "empty"),
            ("Reviewed:   ", "empty"),
            (f"{LINE}\nReviewed: x, 0 findings", "one line"),
            ("Reviewed: yes", "no count"),
            (land.REVIEWED_EXAMPLE, "example line"),
        ):
            gh = FakeGh("Lane x\n")
            code, err = run(gh, "12", text)
            self.assertEqual(1, code, text)
            self.assertIn(why, err)
            self.assertEqual([], gh.calls, "refused before any gh call")

    def test_an_edit_that_did_not_take_fails(self) -> None:
        gh = FakeGh("Lane x\n", keep=False)
        code, err = run(gh, "12", LINE)
        self.assertEqual(1, code)
        self.assertIn("does not hold the line", err)

    def test_a_failed_gh_call_fails(self) -> None:
        def gh(args: list[str]) -> str:
            raise land.LandError("gh pr view failed (exit 1): no such PR")

        code, err = run(gh, "12", LINE)  # type: ignore[arg-type]
        self.assertEqual(1, code)
        self.assertIn("no such PR", err)

    def test_make_passes_the_text_verbatim_and_refuses_no_pr(self) -> None:
        done = subprocess.run(
            ["make", "-n", "-s", "reviewed", "PR=12", "TEXT=Reviewed: it's 0 finding(s) \\ ok"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        argv = [a for a in done.stdout.splitlines() if "pr_review_line.py" in a][0]
        out = subprocess.run(
            ["sh", "-c", argv.replace("python3 tools/agent/pr_review_line.py", "printf '%s\\n'")],
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.splitlines()
        self.assertEqual(["--escaped", "--", "12", "Reviewed: it's 0 finding(s) \\\\ ok"], out)
        self.assertEqual("Reviewed: it's 0 finding(s) \\ ok", pr_review_line.unescape(out[-1]))
        done = subprocess.run(["make", "-s", "reviewed"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(2, done.returncode)
        self.assertIn("set PR=N", done.stderr)


if __name__ == "__main__":
    unittest.main()
