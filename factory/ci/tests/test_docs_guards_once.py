"""CI's docs path runs each guard once per tree: JOB 57 on #2780, lane L19 of wiki/projects/ci-trim.md."""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT
WORKFLOW = ROOT / ".github/workflows/check.yml"


def job(name: str) -> str:
    found = re.search(rf"\n  {re.escape(name)}:\n(.*?)\n  [\w-]+:\n", WORKFLOW.read_text(encoding="utf-8"), re.S)
    assert found is not None, f"check.yml has no {name} job"
    return found.group(1)


def docs_step() -> str:
    (step,) = re.findall(r"      - name: Quick docs checks\n(?:(?!\n      - ).)*", job("docs-light"), re.S)
    return step


def lines(*args: str, env: dict[str, str] | None = None) -> list[str]:
    done = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env=env, check=True)
    return [line.split(" ", 1)[0] for line in done.stdout.splitlines() if line.strip()]


class DocsGuardsOnce(unittest.TestCase):
    def test_the_guards_job_runs_on_the_docs_path(self) -> None:
        self.assertIn("    if: needs.plan.outputs.kind != 'passed'\n", job("guards"))
        self.assertIn("    if: env.KIND == 'docs'\n".replace("    ", "        ", 1), docs_step())

    def test_the_docs_step_skips_exactly_the_guards(self) -> None:
        step = docs_step()
        run = step.split("        run: ", 1)[1].split("\n", 1)[0].strip()
        self.assertEqual(
            run,
            "DOCS_SKIP=\"$(bash factory/ci/guards.sh --names elsewhere | paste -sd' ' -)\" bash factory/ci/docs_checks.sh",
        )
        skip = subprocess.run(
            ["bash", "-c", run.split("DOCS_SKIP=", 1)[1].split(" bash factory/ci/docs_checks.sh")[0].strip('"')[2:-1]],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        guards = lines("bash", "factory/ci/guards.sh", "--names")
        self.assertEqual(sorted(skip), sorted(guards))
        docs = lines(sys.executable, "factory/pipeline/manifest.py", "jobs", "check", "--docs-only")
        repeated = sorted(set(docs) & set(guards))
        self.assertTrue(repeated, "no guard is in the docs list: the skip has nothing to do")
        self.assertTrue(set(docs) - set(guards), "the docs path would run no manifest check")


if __name__ == "__main__":
    unittest.main()
