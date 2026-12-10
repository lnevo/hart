from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("check_action_pins", ROOT / "factory/audit/check_action_pins.py")
assert spec is not None and spec.loader is not None
PINS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PINS)

SHA = "11d5960a326750d5838078e36cf38b85af677262"


class UnpinnedTest(unittest.TestCase):
    def test_tag_branch_and_short_sha_fail(self) -> None:
        text = (
            "steps:\n"
            "  - uses: actions/checkout@v4\n"
            "    with: {}\n"
            "  - name: cache\n"
            "    uses: 'actions/cache/restore@main'\n"
            f"  - uses: actions/setup-python@{SHA[:7]}\n"
            "  - uses: docker://alpine:3\n"
        )
        self.assertEqual(
            PINS.unpinned(text),
            [
                (2, "actions/checkout@v4"),
                (5, "actions/cache/restore@main"),
                (6, f"actions/setup-python@{SHA[:7]}"),
                (7, "docker://alpine:3"),
            ],
        )

    def test_sha_and_local_pass(self) -> None:
        text = (
            f"  - uses: actions/checkout@{SHA} # v4\n"
            f'    uses: "actions/cache/restore@{SHA}"\n'
            "  - uses: ./.github/actions/setup\n"
            "  # uses: actions/checkout@v4 in a comment\n"
        )
        self.assertEqual(PINS.unpinned(text), [])

    def test_upper_case_sha_fails(self) -> None:
        self.assertEqual(len(PINS.unpinned(f"- uses: a/b@{SHA.upper()}\n")), 1)


class MainTest(unittest.TestCase):
    def run_main(self, body: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
            (repo / ".github/workflows").mkdir(parents=True)
            (repo / ".github/workflows/ci.yml").write_text(body, encoding="utf-8")
            (repo / ".github/workflows/untracked.yml").write_text("- uses: a/b@v1\n", encoding="utf-8")
            subprocess.run(["git", "-C", tmp, "add", ".github/workflows/ci.yml"], check=True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = PINS.main(repo)
            return code, out.getvalue()

    def test_fail_names_file_line_and_fix(self) -> None:
        code, out = self.run_main("jobs:\n  - uses: actions/checkout@v4\n")
        self.assertEqual(code, 1)
        self.assertIn(".github/workflows/ci.yml:2: uses: actions/checkout@v4", out)
        self.assertIn("gh api repos/<owner>/<repo>/git/ref/tags/<tag>", out)
        self.assertNotIn("untracked.yml", out)

    def test_pinned_passes(self) -> None:
        code, out = self.run_main(f"  - uses: actions/checkout@{SHA} # v4\n")
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
