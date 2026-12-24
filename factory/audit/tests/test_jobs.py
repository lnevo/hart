"""The job list, factory/jobs.py (wiki/pipelines/factory-status.md)."""

from __future__ import annotations

import os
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
sys.path.insert(0, str(ROOT / "factory"))
import jobs  # noqa: E402


class JobListTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.file = Path(self.dir.name) / "jobs.tsv"
        self.env = {**os.environ, "HART_JOBS_FILE": str(self.file)}

    def tearDown(self) -> None:
        self.dir.cleanup()

    def run_jobs(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "factory/jobs.py"), *args], env=self.env, capture_output=True, text=True
        )

    def test_add_then_change_then_list(self) -> None:
        self.assertEqual(self.run_jobs("add", "Job list", "--dept", "Engineering").stdout.strip(), "J-1")
        self.assertEqual(self.run_jobs("add", "Second").stdout.strip(), "J-2")
        self.assertEqual(self.run_jobs("set", "J-1", "--state", "review", "--pr", "7").returncode, 0)
        self.run_jobs("set", "J-2", "--state", "done")
        bad = self.run_jobs("set", "J-1", "--state", "late")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("queued, building, review", bad.stderr)
        out = self.run_jobs("list").stdout
        self.assertIn("Engineering", out)
        self.assertIn("(PR 7)", out)
        self.assertIn("1 in progress, 1 done or dropped", out)
        self.assertEqual(len(self.file.read_text().splitlines()), 2)

    def test_two_writers_lose_no_row(self) -> None:
        procs = [
            subprocess.Popen(
                [sys.executable, str(ROOT / "factory/jobs.py"), "add", f"job {n}"],
                env=self.env,
                stdout=subprocess.DEVNULL,
            )
            for n in range(12)
        ]
        for proc in procs:
            proc.wait()
        ids = sorted(int(r["id"][2:]) for r in jobs.read_rows(self.file))
        self.assertEqual(ids, list(range(1, 13)))

    def test_department_from_paths(self) -> None:
        cases = {
            ("factory/jobs.py", "Makefile", "wiki/home.md"): "Engineering",
            ("www/index.html", "www/admin/a.js"): "Public Relations",
            ("jmri/build/schematic/x.py", "cats/data/a.csv"): "Drafting",
            ("docs/jmri/MAST_NAMES.md", "wiki/a.md"): "Signal & Communications",
            ("wiki/a.md", "factory/status/b.py"): "Secretary's Office",
            ("www/history/index.html",): "Corporate History",
            ("docs/hosts/pi.md", "docs/hosts/tests.md"): "Secretary's Office",
            ("jmri/layouts/hart/data/sts_jmri_ops_settings.json",): "Traffic",
            ("docs/jmri/masters.toml",): "Signal & Communications",
            ("docs/ops/Neville_Island_Yardmaster_Sequence.docx",): "Traffic",
            ("docs/report-cards/drops.csv",): "Secretary's Office",
            ("docs/hosts/tests.md",): "Secretary's Office",
            ("README.txt",): "",
        }
        for paths, want in cases.items():
            self.assertEqual(jobs.department_of(list(paths)), want, paths)


if __name__ == "__main__":
    unittest.main()
