"""tools/ci/nightly_due.py: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402


hartlib.root.use("tools/ci")
import nightly_due  # noqa: E402

NOW = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
SELF = 900


def run(run_id: int, at: str, status: str = "completed", conclusion: str = "success") -> dict:
    return {"databaseId": run_id, "createdAt": at, "status": status, "conclusion": conclusion}


class Decide(unittest.TestCase):
    def test_first_run_is_due(self) -> None:
        self.assertTrue(
            nightly_due.decide([run(SELF, "2026-12-07T17:59:00Z", "in_progress", "")], SELF, "schedule", NOW).due
        )

    def test_a_run_of_today_holds_off_the_slot(self) -> None:
        runs = [run(SELF, "2026-12-07T17:59:00Z", "in_progress", ""), run(800, "2026-12-07T03:00:00Z")]
        verdict = nightly_due.decide(runs, SELF, "schedule", NOW)
        self.assertFalse(verdict.due)
        self.assertIn("800", verdict.reason)

    def test_a_failed_run_counts(self) -> None:
        self.assertFalse(
            nightly_due.decide([run(800, "2026-12-07T03:00:00Z", conclusion="failure")], SELF, "schedule", NOW).due
        )

    def test_a_run_still_going_counts(self) -> None:
        self.assertFalse(
            nightly_due.decide([run(800, "2026-12-07T17:00:00Z", "in_progress", "")], SELF, "schedule", NOW).due
        )

    def test_cancelled_and_skipped_runs_do_not_count(self) -> None:
        runs = [
            run(801, "2026-12-07T15:00:00Z", conclusion="cancelled"),
            run(802, "2026-12-07T12:00:00Z", conclusion="skipped"),
        ]
        self.assertTrue(nightly_due.decide(runs, SELF, "schedule", NOW).due)

    def test_yesterdays_run_leaves_today_due(self) -> None:
        self.assertTrue(nightly_due.decide([run(700, "2026-12-06T21:59:00Z")], SELF, "schedule", NOW).due)

    def test_a_run_by_hand_is_always_due(self) -> None:
        self.assertTrue(nightly_due.decide([run(800, "2026-12-07T17:00:00Z")], SELF, "workflow_dispatch", NOW).due)


class Main(unittest.TestCase):
    def call(self, stdin: str, event: str = "schedule") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin)), redirect_stdout(out), redirect_stderr(err):
            code = nightly_due.main(["--run-id", str(SELF), "--event", event])
        return code, out.getvalue(), err.getvalue()

    def test_prints_the_output_line(self) -> None:
        code, out, err = self.call(json.dumps([run(800, datetime.now(UTC).isoformat())]))
        self.assertEqual((code, out), (0, "due=false\n"))
        self.assertIn("not due", err)

    def test_empty_list_is_due(self) -> None:
        self.assertEqual(self.call("[]")[:2], (0, "due=true\n"))

    def test_unreadable_input_is_due(self) -> None:
        for bad in (
            "",
            "not json",
            '{"runs": []}',
            '[{"databaseId": 1}]',
            '[{"databaseId": 1, "createdAt": "2026-12-07T01:00:00"}]',
        ):
            with self.subTest(bad=bad):
                code, out, err = self.call(bad)
                self.assertEqual((code, out), (0, "due=true\n"))
                self.assertIn("cannot read the run list", err)


def due_step() -> str:
    lines = (hartlib.root.REPO_ROOT / ".github/workflows/nightly.yml").read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "id: due")
    head = next(i for i in range(start, len(lines)) if lines[i].strip() == "run: |")
    indent = len(lines[head]) - len(lines[head].lstrip())
    body = []
    for line in lines[head + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    text = textwrap.dedent("\n".join(body))
    return text.replace("${{ github.run_id }}", str(SELF)).replace("${{ github.event_name }}", "schedule")


class DueStep(unittest.TestCase):
    def step(self, gh_body: str) -> tuple[subprocess.CompletedProcess, str, int]:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp, "bin")
            bin_dir.mkdir()
            calls = Path(tmp, "calls")
            calls.touch()
            for name, body in (("gh", f'echo x >> "{calls}"\n{gh_body}'), ("sleep", "exit 0")):
                exe = bin_dir / name
                exe.write_text(f"#!/bin/sh\n{body}\n")
                exe.chmod(0o755)
            output = Path(tmp, "output")
            env = {
                **os.environ,
                "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                "GITHUB_OUTPUT": str(output),
                "GITHUB_REPOSITORY": "o/r",
            }
            done = subprocess.run(
                ["bash", "-c", due_step()],
                cwd=hartlib.root.REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return done, output.read_text() if output.exists() else "", len(calls.read_text().splitlines())

    def test_gh_down_fails_open(self) -> None:
        done, output, tries = self.step("exit 1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((output, tries), ("due=true\n", 3))

    def test_gh_answer_decides(self) -> None:
        recent = json.dumps([run(800, datetime.now(UTC).isoformat())])
        done, output, tries = self.step(f"echo '{recent}'")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((output, tries), ("due=false\n", 1))


if __name__ == "__main__":
    unittest.main()
