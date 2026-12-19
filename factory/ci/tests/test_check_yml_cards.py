from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github/workflows/check.yml").is_file())
WORKFLOW = ROOT / ".github/workflows/check.yml"


def cards_block() -> str:
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = lines.index("        id: cards")
    at = next(i for i in range(start, len(lines)) if lines[i] == "        run: |")
    body = []
    for line in lines[at + 1 :]:
        if not line.startswith("          "):
            break
        body.append(line[10:])
    return "\n".join(body) + "\n"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True
    )


class CardsStep(unittest.TestCase):
    def run_step(self, kind: str, paths: list[str], bot: str = "false") -> tuple[int, str, str]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name) / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        (repo / "base.txt").write_text("base", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "base")
        for rel in paths:
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text("x", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "change")
        out = Path(tmp.name) / "out"
        env = {"PATH": os.environ["PATH"], "KIND": kind, "BOT": bot, "GITHUB_OUTPUT": str(out)}
        done = subprocess.run(
            ["bash", "-e", "-c", cards_block()], cwd=repo, env=env, capture_output=True, text=True, check=False
        )
        return done.returncode, out.read_text(encoding="utf-8").strip() if out.exists() else "", done.stdout

    def test_a_docs_only_change_skips_the_gate(self) -> None:
        rc, out, _ = self.run_step("docs", ["wiki/projects/x.md"])
        self.assertEqual((0, "run=false"), (rc, out))

    def test_a_dependabot_change_skips_the_gate_whatever_it_touches(self) -> None:
        rc, out, _ = self.run_step("full", ["requirements.txt"], bot="true")
        self.assertEqual((0, "run=false"), (rc, out))

    def test_docs_that_touch_the_cards_run_the_gate(self) -> None:
        for path in ("docs/report-cards/rubrics/a.md", "wiki/report-cards.md"):
            with self.subTest(path=path):
                rc, out, _ = self.run_step("docs", [path])
                self.assertEqual((0, "run=true"), (rc, out))

    def test_light_and_full_changes_run_the_gate(self) -> None:
        for kind in ("light", "full"):
            with self.subTest(kind=kind):
                rc, out, _ = self.run_step(kind, ["factory/x.py"])
                self.assertEqual((0, "run=true"), (rc, out))

    def test_check_accepts_a_skipped_job_only_when_plan_said_false(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("pull_request:skipped:false", text)
        self.assertNotIn("pull_request:skipped:*", text)
        self.assertIn("needs.plan.outputs.cards != 'false'", text)

    def test_bot_keys_on_the_pr_author_not_the_branch_name(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("github.event.pull_request.user.login == 'dependabot[bot]'", text)
        self.assertNotIn("startsWith(github.head_ref, 'dependabot/')", text)

    def test_nightly_weights_job_survives_a_failed_log_fetch(self) -> None:
        text = (ROOT / ".github/workflows/nightly.yml").read_text(encoding="utf-8")
        self.assertIn('--log > "$RUNNER_TEMP/logs/$id.log" || {', text)
        self.assertIn("no main run logs available", text)


if __name__ == "__main__":
    unittest.main()
