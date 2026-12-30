from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

root.use("factory/audit/tests")
from stand_in import stand_in  # noqa: E402

WIN_RUN = root.REPO_ROOT / "tools/hosts/win_run.sh"
G = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]


def block_of(text: str, marker: str) -> str:
    return text.split(f"# --- {marker}", 1)[1].split(f"# --- end {marker}", 1)[0].split("\n", 1)[1]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *G, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


class WinRunBundle(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        origin, self.mac, self.box = self.tmp / "origin.git", self.tmp / "mac", self.tmp / "box"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        if not shutil.which("flock"):
            stand_in(self.bin / "flock", '#!/bin/sh\nshift\nexec "$@"\n')
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(origin), str(self.mac)], check=True, capture_output=True)
        (self.mac / "a.txt").write_text("one\n")
        git(self.mac, "add", "a.txt")
        git(self.mac, "commit", "-q", "-m", "c1")
        git(self.mac, "push", "-q", "origin", "HEAD:main")
        subprocess.run(["git", "clone", "-q", str(origin), str(self.box)], check=True)
        git(self.mac, "checkout", "-q", "-b", "agent/x")
        (self.mac / "a.txt").write_text("two\n")
        git(self.mac, "commit", "-q", "-am", "local only")
        self.sha = git(self.mac, "rev-parse", "HEAD")
        self.fn = self.tmp / "bundle_fn.sh"
        self.fn.write_text(f'set -euo pipefail\n{block_of(WIN_RUN.read_text(), "bundle")}\nbundle_fetch "$@"\n')
        (self.tmp / "wt").mkdir()

    def lines(self, ref: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(self.fn), str(self.mac), ref, self.sha],
            capture_output=True,
            text=True,
            timeout=60,
            env=dict(os.environ, **env),
        )

    def test_a_bundle_over_the_size_cap_exits_3_so_the_job_runs_on_the_mac(self) -> None:
        made = self.lines("agent/x", WIN_RUN_BUNDLE_MAX="10")
        self.assertEqual(3, made.returncode)
        self.assertIn("over WIN_RUN_BUNDLE_MAX (10)", made.stderr)
        self.assertEqual("", made.stdout)

    def test_a_run_stopped_after_the_bundle_is_written_removes_it(self) -> None:
        made = self.lines("agent/x")
        cut = made.stdout.split("HART_BUNDLE_END\n")
        stopped = cut[0] + "HART_BUNDLE_END\nexit 9\n"
        done = self.run_on_box(stopped)
        self.assertEqual(9, done.returncode, done.stderr)
        self.assertEqual([], list((self.tmp / "wt").iterdir()))

    def run_on_box(self, lines: str) -> subprocess.CompletedProcess:
        script = self.tmp / "box.sh"
        script.write_text(f'set -euo pipefail\nmain="{self.box}" wt="{self.tmp}/wt/run1"\n{lines}\n')
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}")
        return subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60, env=env)

    def has_commit(self) -> bool:
        done = subprocess.run(["git", "-C", str(self.box), "cat-file", "-t", self.sha], capture_output=True, text=True)
        return done.stdout.strip() == "commit"

    def test_an_unpushed_branch_commit_reaches_the_box_and_its_bundle_file_goes(self) -> None:
        made = self.lines("agent/x")
        self.assertEqual(0, made.returncode, made.stderr)
        self.assertFalse(self.has_commit())
        done = self.run_on_box(made.stdout)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertTrue(self.has_commit())
        self.assertEqual("two", git(self.box, "show", f"{self.sha}:a.txt"))
        self.assertEqual([], list((self.tmp / "wt").iterdir()))

    def test_a_detached_head_named_by_its_sha_is_bundled_as_head(self) -> None:
        git(self.mac, "checkout", "-q", "--detach")
        made = self.lines(self.sha)
        self.assertEqual(0, made.returncode, made.stderr)
        self.assertEqual(0, self.run_on_box(made.stdout).returncode)
        self.assertTrue(self.has_commit())

    def test_a_bare_sha_that_is_not_head_is_refused_with_exit_2(self) -> None:
        git(self.mac, "checkout", "-q", "main")
        made = self.lines(self.sha)
        self.assertEqual(2, made.returncode)
        self.assertIn("not a local branch or HEAD", made.stderr)
        self.assertEqual("", made.stdout)

    def test_a_box_that_lacks_the_prerequisites_fails_and_removes_the_bundle(self) -> None:
        made = self.lines("agent/x")
        shutil.rmtree(self.box)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.box)], check=True)
        git(self.box, "remote", "add", "origin", str(self.tmp / "empty.git"))
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.tmp / "empty.git")], check=True)
        lines = made.stdout.replace('fetch -q origin "+refs/heads/main:refs/remotes/origin/main"', "fetch -q origin")
        done = self.run_on_box(lines)
        self.assertNotEqual(0, done.returncode)
        self.assertFalse(self.has_commit())
        self.assertEqual([], list((self.tmp / "wt").iterdir()))


if __name__ == "__main__":
    unittest.main()
