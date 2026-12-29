from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/api-jobs")
import crew_job  # noqa: E402

hartlib.root.use("factory/agent")
import launch_log  # noqa: E402

RECORD = '#!/bin/sh\npwd -P > "$SEEN/cwd"\nprintf "%s\\n" "$@" > "$SEEN/args"\n'
FAKE_CODEX = RECORD + 'cat > "$SEEN/stdin"\necho working\necho ready > result.md\n'
FAKE_GROK = RECORD + "echo working >&2\necho ready\n"


class CrewJob(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.log = self.tmp / "launch-log.tsv"
        self.brief = self.tmp / "b.txt"
        self.brief.write_text("- Reply with the word ready\n")
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HART_LAUNCH_LOG": str(self.log), "SEEN": str(self.tmp)}
        self.enterContext(mock.patch.dict(os.environ, env))
        self.enterContext(mock.patch.object(crew_job, "JOBS", self.tmp / "jobs"))
        self.job = self.tmp / "jobs/x"

    def cli(self, name: str, text: str) -> None:
        (self.bin / name).write_text(text)
        (self.bin / name).chmod(0o755)

    def go(self, crew: str, *extra: str, brief: Path | None = None) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = crew_job.main(["--name", "x", "--crew", crew, "--brief", str(brief or self.brief), *extra])
        return code, out.getvalue()

    def assert_done(self, code: int, out: str) -> None:
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines(), [f"result: {self.job / 'result.md'}", "crew-job x: done", "exit status: 0"])
        self.assertEqual((self.job / "result.md").read_text(), "ready\n")
        self.assertEqual((self.job / "run.log").read_text(), "working\n")
        self.assertEqual((self.job / "brief.txt").read_text(), self.brief.read_text())
        self.assertEqual((self.tmp / "cwd").read_text().strip(), str(self.job))

    def test_codex_runs_read_only_in_the_job_folder(self) -> None:
        self.cli("codex", FAKE_CODEX)
        self.assert_done(*self.go("codex"))
        self.assertEqual((self.tmp / "stdin").read_text(), self.brief.read_text())
        args = (self.tmp / "args").read_text().split()
        self.assertEqual(args, "exec -m gpt-6.3-astra -s read-only --skip-git-repo-check -o result.md -".split())
        self.assertEqual([(e.pool, e.name) for e in launch_log.read(self.log)[0]], [("codex", "x")])

    def test_grok_runs_in_ask_mode_in_the_job_folder(self) -> None:
        self.cli("cursor-agent", FAKE_GROK)
        self.assert_done(*self.go("grok", "--model", "m"))
        args = (self.tmp / "args").read_text()
        self.assertEqual(args, "-p\n--mode\nask\n--trust\n--model\nm\n--\n" + self.brief.read_text() + "\n")

    def test_a_missing_cli_is_a_failure_and_leaves_no_folder(self) -> None:
        code, out = self.go("codex")
        self.assertEqual(code, 2)
        self.assertIn("FAILED, codex is not installed", out)
        self.assertFalse(self.job.exists())

    def test_a_non_zero_exit_or_an_empty_result_is_a_failure(self) -> None:
        for text, reason in (("echo part; exit 3", "exited 3"), ("echo", "empty result")):
            with self.subTest(reason=reason), mock.patch.object(crew_job, "JOBS", self.tmp / reason):
                self.cli("cursor-agent", f"#!/bin/sh\n{text}\n")
                code, out = self.go("grok")
                self.assertEqual(code, 1)
                self.assertIn(f"FAILED, cursor-agent {reason}" if "exited" in reason else f"FAILED, {reason}", out)
                self.assertEqual(out.splitlines()[-1], "exit status: 1")

    def test_a_job_that_ran_is_not_overwritten(self) -> None:
        self.cli("codex", FAKE_CODEX)
        self.go("codex")
        (self.job / "result.md").write_text("kept")
        code, out = self.go("codex")
        self.assertEqual(code, 2)
        self.assertIn("already ran or is running", out)
        self.assertEqual((self.job / "result.md").read_text(), "kept")

    def test_a_brief_already_in_the_folder_is_used_but_never_replaced(self) -> None:
        self.cli("codex", FAKE_CODEX)
        self.job.mkdir(parents=True)
        prepared = self.job / "brief.txt"
        prepared.write_text("prepared")
        self.assertEqual(self.go("codex")[0], 2)
        self.assertEqual(prepared.read_text(), "prepared")
        self.assertEqual(self.go("codex", brief=prepared)[0], 0)
        self.assertEqual((self.tmp / "stdin").read_text(), "prepared")


if __name__ == "__main__":
    unittest.main()
