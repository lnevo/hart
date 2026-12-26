from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import codex_review  # noqa: E402
import launch_log  # noqa: E402
from repo_template import cloned_repo, git, shared  # noqa: E402

# why: stands in for Codex; FAKE_CODEX is what it does after it notes its arguments and folder
FAKE = '#!/bin/bash\npwd -P > cwd.txt\nprintf "%s\\n" "$@" > args.txt\ncat > stdin.txt\neval "$FAKE_CODEX"\n'
GOOD = "echo thinking; echo 'one finding' > findings.md"


def save(repo: Path, message: str, **files: str) -> str:
    for name, text in files.items():
        path = repo / "factory" / f"{name}.txt"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git("add", ".", cwd=repo)
    git("commit", "-q", "-m", message, cwd=repo)
    return git("rev-parse", "HEAD", cwd=repo)


def pr_repo(base: Path) -> None:
    # why: PR 7 is two commits beside a copy of work that landed on main as another commit; PR 8 conflicts with main
    cloned_repo(base)
    repo = base / "repo"
    save(repo, "start", kept="kept\n")
    git("push", "-q", "origin", "main", cwd=repo)
    git("checkout", "-q", "-b", "pr", cwd=repo)
    landed = save(repo, "landed", landed="landed\n")
    git("tag", "old", save(repo, "first", mine="one\n"), cwd=repo)
    git("tag", "new", save(repo, "second", mine="two\n"), cwd=repo)
    git("checkout", "-q", "-b", "clash", "main", cwd=repo)
    git("tag", "clash-tip", save(repo, "clash", kept="theirs\n"), cwd=repo)
    git("push", "-q", "origin", "pr:refs/pull/7/head", "clash:refs/pull/8/head", cwd=repo)
    git("checkout", "-q", "main", cwd=repo)
    git("cherry-pick", landed, cwd=repo)
    save(repo, "main moves", kept="ours\n")
    git("push", "-q", "origin", "main", cwd=repo)


class CodexReview(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = shared(pr_repo).work / "repo"
        self.old, self.new = (git("rev-parse", tag, cwd=self.repo) for tag in ("old", "new"))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.jobs = self.home / ".cache/hart/codex-jobs"
        self.brief, self.last = self.home / "b.txt", self.home / "l.md"
        self.brief.write_text("check it\n", encoding="utf-8")
        self.last.write_text("last time\n", encoding="utf-8")
        fake = self.home / "bin/codex"
        fake.parent.mkdir()
        fake.write_text(FAKE, encoding="utf-8")
        fake.chmod(0o755)
        path = f"{fake.parent}{os.pathsep}{os.environ['PATH']}"
        kept = {k: v for k, v in os.environ.items() if not k.startswith(("HART_", "GIT_"))}
        env = {**kept, "HOME": str(self.home), "PATH": path, "FAKE_CODEX": GOOD}
        for patch in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(codex_review, "ROOT", self.repo)):
            patch.start()
            self.addCleanup(patch.stop)
        for sig in (signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))

    def review(self, *more: str, name: str = "job", pr: str = "7", head: str = "") -> tuple[int, list[str]]:
        out = io.StringIO()
        args = [f"--name={name}", f"--pr={pr}", f"--head={head or self.new}", f"--brief={self.brief}", *more]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = codex_review.main(args)
        return code, out.getvalue().splitlines()

    def refused(self, why: str, *more: str, **named: str) -> None:
        code, lines = self.review(*more, **named)
        self.assertEqual(code, 2, lines)
        self.assertIn(why, lines[-1])
        self.assertFalse(self.jobs.exists() and any(p.name != "taken" for p in self.jobs.iterdir()))
        self.assertFalse(launch_log.log_path().exists())

    def week(self, percent: float, slot: str = "primary") -> None:
        limits: dict[str, object] = {"primary": None, "secondary": None}
        limits[slot] = {"used_percent": percent, "window_minutes": 10080, "resets_at": int(time.time()) + 86400}
        log = self.home / ".codex/sessions/a.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        row = {"timestamp": datetime.now().astimezone().isoformat(), "rate_limits": limits}
        log.write_text(json.dumps(row) + "\n", encoding="utf-8")

    def test_a_first_review_with_no_reading(self) -> None:
        code, lines = self.review(head=self.new[:9])
        self.assertEqual(code, 0, lines)
        folder = self.jobs / "job"
        self.assertIn("no reading", lines[0])
        self.assertIn("unverified", lines[-2])
        self.assertTrue(lines[-1].startswith(f"done job: {folder / 'findings.md'}, 0 minutes, week"), lines[-1])
        self.assertEqual((folder / "cwd.txt").read_text().strip(), str(folder))
        self.assertEqual((folder / "args.txt").read_text().splitlines(), codex_review.CODEX[4:])
        self.assertEqual((folder / "stdin.txt").read_text(), "")
        self.assertEqual((folder / "run.log").read_text(), "thinking\n")
        self.assertEqual((folder / "brief.txt").read_text(), "check it\n")
        self.assertFalse((folder / "round.patch").exists() or (folder / "last-review.md").exists())
        (row,), _ = launch_log.read(launch_log.log_path())
        self.assertEqual((row.pool, row.name, row.brief), ("codex", "job", "PR 7"))

    def test_the_change_is_what_would_merge_into_main_now(self) -> None:
        self.assertEqual(self.review()[0], 0)
        folder = self.jobs / "job"
        patch = (folder / "change.patch").read_text()
        self.assertIn("+two", patch)
        self.assertNotIn("landed", patch)
        self.assertNotIn("kept", patch)
        for side in ("base", "head"):
            self.assertEqual((folder / side / "factory/kept.txt").read_text(), "ours\n")
            self.assertEqual((folder / side / "factory/mine.txt").exists(), side == "head")
            self.assertEqual("factory/mine.txt" in (folder / f"files-{side}.txt").read_text(), side == "head")

    def test_a_second_round_holds_the_round_and_the_extra_files(self) -> None:
        more = (f"--old={self.old}", f"--last={self.last}", f"--lane={self.brief}", f"--checked={self.last}")
        self.assertEqual(self.review(*more)[0], 0)
        folder = self.jobs / "job"
        self.assertIn("-one\n+two\n", (folder / "round.patch").read_text())
        self.assertIn("--- /dev/null", (folder / "change.patch").read_text())
        for name, text in {"last-review.md": "last", "lane-brief.md": "check", "checked.md": "last"}.items():
            self.assertIn(text, (folder / name).read_text())

    def test_bad_arguments_are_refused(self) -> None:
        for name in ("", ".hidden", "-x", "a/b", "a b", "a\n"):
            self.refused("NAME is", name=name)
        self.refused("both OLD and LAST", f"--old={self.old}")
        self.refused("both OLD and LAST", f"--last={self.last}")
        self.refused("no such file", "--lane=/absent/lane.md")

    def test_a_head_that_is_no_commit_of_the_pr_or_does_not_merge_is_refused(self) -> None:
        self.refused("not a commit sha", head="new")
        self.refused("is not a commit of PR #8", pr="8")
        self.refused("refs/pull/9/head", pr="9")
        self.refused("does not merge into main", pr="8", head=git("rev-parse", "clash-tip", cwd=self.repo))
        self.refused("changes nothing", head=git("rev-parse", "old~2", cwd=self.repo))

    def test_a_folder_that_exists_is_left_alone(self) -> None:
        (self.jobs / "taken").mkdir(parents=True)
        self.refused("exists", name="taken")
        self.assertEqual(list((self.jobs / "taken").iterdir()), [])

    def test_the_week_warns_from_25_and_refuses_from_70(self) -> None:
        self.week(70)
        self.refused("week 70% (resets")
        self.week(70, "secondary")
        self.refused("week 70% (resets")
        self.week(24)
        self.assertNotIn("warning", " ".join(self.review(name="a")[1]))
        self.week(69)
        code, lines = self.review(name="b")
        self.assertEqual(code, 0, lines)
        self.assertIn("may be used", lines[1])
        self.assertIn("week 69%", lines[-1])

    def test_codex_that_fails_or_writes_no_findings_is_a_failure(self) -> None:
        for name, does, why in (
            ("a", f"{GOOD}; exit 3", "codex exit 3"),
            ("b", "true", "no findings.md"),
            ("c", "echo > findings.md", "no findings.md"),
        ):
            with mock.patch.dict(os.environ, {"FAKE_CODEX": does}):
                code, lines = self.review(name=name)
            self.assertEqual(code, 1, lines)
            self.assertIn(f"failed {name}: {why}", lines[-1])
            self.assertIn(str(self.jobs / name / "run.log"), lines[-1])

    def test_the_last_message_is_the_findings_when_codex_wrote_none(self) -> None:
        said = "echo 'the report' > \"$(grep -x -A1 -e --output-last-message args.txt | tail -1)\""
        for name, does, code, text, end in (
            ("a", said, 0, "the report\n", "findings.md (from Codex's last message), 0 minutes"),
            ("b", f"echo > findings.md; {said}", 0, "the report\n", "(from Codex's last message)"),
            ("c", f"{GOOD}; {said}", 0, "one finding\n", "findings.md, 0 minutes"),
            ("d", said.replace("the report", ""), 1, None, "failed d: no findings.md"),
            ("e", f"{said}; exit 3", 1, None, "failed e: codex exit 3"),
        ):
            with self.subTest(name), mock.patch.dict(os.environ, {"FAKE_CODEX": does}):
                got, lines = self.review(name=name)
                self.assertEqual(got, code, lines)
                self.assertIn(end, lines[-1])
                findings = self.jobs / name / "findings.md"
                self.assertEqual(findings.read_text() if findings.exists() else None, text)

    def test_the_time_limit_stops_codex_and_its_children(self) -> None:
        does = f"{GOOD}; sleep 60 & echo $! > child.txt; wait"
        with mock.patch.dict(os.environ, {"FAKE_CODEX": does}), mock.patch.object(codex_review, "LIMIT_S", 0.5):
            code, lines = self.review()
        self.assertEqual(code, 1, lines)
        self.assertIn("minute limit", lines[-1])
        self.child_is_gone()

    def test_a_stopped_command_stops_codex(self) -> None:
        does = "sleep 60 & echo $! > child.txt; kill -TERM $PPID; wait"
        with mock.patch.dict(os.environ, {"FAKE_CODEX": does}), self.assertRaises(SystemExit) as stop:
            self.review()
        self.assertEqual(stop.exception.code, 128 + signal.SIGTERM)
        self.child_is_gone()

    def child_is_gone(self) -> None:
        child = int((self.jobs / "job/child.txt").read_text())
        deadline = time.monotonic() + 5
        with self.assertRaises(ProcessLookupError):
            while time.monotonic() < deadline:
                os.kill(child, 0)
                time.sleep(0.02)


if __name__ == "__main__":
    unittest.main()
