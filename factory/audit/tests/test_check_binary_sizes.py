from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import check_binary_sizes as CBS  # noqa: E402

MB = CBS.MB
ALLOW = """limit_mb = 1

[[allow]]
path = "www/photos/"
max_mb = 3
why = "site photos"
"""


class ScratchRepo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        env = {k: v for k, v in os.environ.items() if k != "CHECK_BASE"}
        for patch in (mock.patch.object(CBS, "ROOT", self.root), mock.patch.dict(os.environ, env, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        allow = self.root / CBS.ALLOW_FILE
        allow.parent.mkdir(parents=True)
        allow.write_text(ALLOW)
        self.git("add", CBS.ALLOW_FILE)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def put(self, rel: str, size: int, data: bytes = b"\0", track: bool = True) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((data * (size // len(data) + 1))[:size])
        if track:
            self.git("add", rel)

    def base(self) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        os.environ["CHECK_BASE"] = self.git("rev-parse", "HEAD")

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = CBS.main(list(argv))
        return rc, out.getvalue(), err.getvalue()


class NewFiles(ScratchRepo):
    def test_a_new_image_over_the_limit_fails_and_says_where_it_goes(self) -> None:
        self.base()
        self.put("docs/big.png", 2 * MB, b"x")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1, out)
        self.assertIn("docs/big.png: binary, new, 2.0 MB, over the limit of 1 MB", out)
        self.assertIn("private/", out)
        self.assertIn(CBS.ALLOW_FILE, out)

    def test_a_new_file_with_a_nul_and_no_known_suffix_fails(self) -> None:
        self.base()
        self.put("data/blob", 2 * MB)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1, out)
        self.assertIn("data/blob", out)

    def test_a_large_text_file_passes(self) -> None:
        self.base()
        self.put("jmri/tables.xml", 2 * MB, b"<a/>\n")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0, out)

    def test_a_suffix_is_matched_without_case(self) -> None:
        self.base()
        self.put("docs/scan.PDF", 2 * MB, b"x")
        self.assertEqual(self.run_main()[0], 1)

    def test_a_new_binary_within_the_limit_passes(self) -> None:
        self.base()
        self.put("docs/small.png", MB)
        self.assertEqual(self.run_main()[0], 0)

    def test_an_untracked_binary_fails_before_it_is_staged(self) -> None:
        self.base()
        self.put("docs/big.zip", 2 * MB, track=False)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1, out)
        self.assertIn("docs/big.zip", out)

    def test_an_ignored_binary_is_not_checked(self) -> None:
        (self.root / ".gitignore").write_text("private/\n")
        self.git("add", ".gitignore")
        self.base()
        self.put("private/big.zip", 2 * MB, track=False)
        self.assertEqual(self.run_main()[0], 0)

    def test_an_allowed_folder_takes_files_up_to_its_cap(self) -> None:
        self.base()
        self.put("www/photos/a/ok.jpg", 2 * MB)
        self.assertEqual(self.run_main()[0], 0)
        self.put("www/photos/a/too-big.jpg", 4 * MB)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1, out)
        self.assertIn("www/photos/a/too-big.jpg: binary, new, 4.0 MB, over its folder's cap of 3 MB", out)
        self.assertNotIn("ok.jpg", out)


class ExistingFiles(ScratchRepo):
    def test_a_file_in_the_base_at_its_size_passes(self) -> None:
        self.put("docs/old.pdf", 2 * MB)
        self.base()
        self.assertEqual(self.run_main()[0], 0)
        self.put("docs/old.pdf", 2 * MB, b"\1")
        self.assertEqual(self.run_main()[0], 0)

    def test_a_large_binary_may_shrink_but_not_grow(self) -> None:
        self.put("docs/old.pdf", 2 * MB)
        self.base()
        self.put("docs/old.pdf", 3 * MB // 2)
        self.assertEqual(self.run_main()[0], 0)
        self.put("docs/old.pdf", 3 * MB)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1, out)
        self.assertIn("docs/old.pdf: binary, grew from 2.0 MB to 3.0 MB", out)

    def test_a_small_binary_grown_past_the_limit_fails(self) -> None:
        self.put("docs/img.png", MB // 2)
        self.base()
        self.put("docs/img.png", 2 * MB)
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1, out)
        self.assertIn("grew from 0.5 MB to 2.0 MB", out)

    def test_a_moved_binary_is_measured_against_its_source(self) -> None:
        self.put("docs/old.pdf", 2 * MB)
        self.base()
        (self.root / "archive").mkdir()
        self.git("mv", "docs/old.pdf", "archive/old.pdf")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 0, out)

    def test_all_checks_every_file_as_if_new(self) -> None:
        self.put("docs/old.pdf", 2 * MB)
        self.put("www/photos/p.jpg", 2 * MB)
        self.base()
        self.assertEqual(self.run_main()[0], 0)
        rc, out, _ = self.run_main("--all")
        self.assertEqual(rc, 1, out)
        self.assertIn("docs/old.pdf: binary, new, 2.0 MB", out)
        self.assertNotIn("p.jpg", out)


class Policy(ScratchRepo):
    def test_the_longest_allowed_folder_sets_the_cap(self) -> None:
        policy = CBS.Policy(MB, (CBS.Allow("www/", 2 * MB), CBS.Allow("www/video/", 5 * MB)))
        self.assertEqual(policy.cap("www/video/a.mp4"), 5 * MB)
        self.assertEqual(policy.cap("www/a.png"), 2 * MB)
        self.assertEqual(policy.cap("wwwx/a.png"), MB)

    def test_an_allow_path_must_be_a_folder_with_a_why(self) -> None:
        allow = self.root / CBS.ALLOW_FILE
        for bad in ('path = "www/photos"\nmax_mb = 2\nwhy = "w"', 'path = "www/photos/"\nmax_mb = 2'):
            allow.write_text(f"limit_mb = 1\n[[allow]]\n{bad}\n")
            self.base()
            rc, _, err = self.run_main()
            self.assertEqual(rc, 2, err)
            self.assertIn(CBS.ALLOW_FILE, err)

    def test_no_base_commit_exits_2(self) -> None:
        self.put("docs/a.png", 10)
        self.git("commit", "-q", "-m", "c")
        rc, _, err = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("CHECK_BASE", err)


class RealRepo(unittest.TestCase):
    def test_the_allow_list_covers_every_large_binary_in_the_tree(self) -> None:
        left, _ = CBS.run(ROOT, everything=True)
        self.assertEqual(left, [], "a folder in factory/audit/binary_allow.toml no longer covers these")

    def test_every_allowed_folder_exists(self) -> None:
        for allow in CBS.load_policy(ROOT).allows:
            self.assertTrue((ROOT / allow.path).is_dir(), allow.path)


if __name__ == "__main__":
    unittest.main()
