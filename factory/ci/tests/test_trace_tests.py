"""factory/ci/trace_tests.py and trace_misses.py: docs/pipeline-map/checks-and-remote.md."""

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
import hartlib.root

hartlib.root.use("factory/ci", "factory/audit")
import changed_tests
import path_gate
import trace_misses as TM
import trace_tests as TT

FILES = ("run.sh", "step.sh", "data.csv", "lib/mod.py", "tests/test_a.py")


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


class TempRepo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        self.root = Path(os.path.realpath(tmp)) / "repo"
        self.logs = Path(tmp) / "logs"
        self.logs.mkdir()
        for rel in FILES:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("x\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},ext/sub")
        self.repo = TT.Repo.at(self.root)

    def log(self, pid: int, *lines: str) -> None:
        with (self.logs / f"{pid}.log").open("a") as f:
            f.write("".join(line + "\n" for line in lines))


class Paths(TempRepo):
    def test_a_cached_pyc_counts_as_its_source_and_a_submodule_file_as_the_submodule(self) -> None:
        r = str(self.root)
        self.assertEqual(self.repo.rel(f"{r}/lib/__pycache__/mod.cpython-315.pyc"), "lib/mod.py")
        self.assertEqual(self.repo.rel(f"{r}/ext/sub/a/b.py"), "ext/sub")
        self.assertEqual(self.repo.rel(f"{r}/lib/../data.csv"), "data.csv")
        self.assertIsNone(self.repo.rel(f"{r}/untracked.txt"))
        self.assertIsNone(self.repo.rel("/etc/hosts"))
        self.assertEqual(self.repo.rel(f"{r}/lib", "D"), "lib")


class Chains(TempRepo):
    def test_each_read_keeps_the_scripts_between_the_test_and_its_reader(self) -> None:
        r = str(self.root)
        self.log(10, "P\t1", f"E\t{r}\tpython\t-m\tunittest", f"O\t{r}/lib/mod.py", f"D\t{r}/lib")
        self.log(11, "P\t10", f"E\t{r}\tbash\x1frun.sh", f"O\t{r}/run.sh")
        self.log(12, "P\t11", f"E\t{r}/lib\tbash\x1f../step.sh", f"O\t{r}/step.sh", f"O\t{r}/data.csv")
        self.log(13, "P\t12", f"E\t{r}\tcat\x1fdata.csv", f"O\t{r}/data.csv")
        reads, listed = TT.reads_of(TT.parse_logs(self.logs), 10, self.repo)
        self.assertEqual(
            reads, {"data.csv": ["run.sh", "step.sh"], "lib/mod.py": [], "run.sh": [], "step.sh": ["run.sh"]}
        )
        self.assertEqual(listed, ["lib"])

    def test_a_new_image_in_the_same_process_extends_its_chain(self) -> None:
        r = str(self.root)
        self.log(20, "P\t1", f"E\t{r}\tpython")
        self.log(21, "P\t20", f"E\t{r}\tbash\x1frun.sh", "P\t20", f"E\t{r}\tbash\x1fstep.sh", f"O\t{r}/data.csv")
        reads, _ = TT.reads_of(TT.parse_logs(self.logs), 20, self.repo)
        self.assertEqual(reads["data.csv"], ["run.sh", "step.sh"])


@unittest.skipUnless(
    os.environ.get("HART_TRACE_SHIM") == "1" and sys.platform == "linux" and shutil.which("gcc"),
    "opt-in: HART_TRACE_SHIM=1 on Linux with gcc (make remote CMD='HART_TRACE_SHIM=1 python3 -m unittest"
    " discover -s factory/ci/tests -p test_trace_tests.py')",
)
class Shim(TempRepo):
    def test_a_script_run_by_a_script_with_a_cleared_environment_is_still_traced(self) -> None:
        (self.root / "run.sh").write_text("env -i bash step.sh\n")
        (self.root / "step.sh").write_text("cat data.csv > /dev/null\n")
        shim = TT.compile_shim(self.logs.parent)
        env = {**os.environ, "LD_PRELOAD": str(shim), "HART_TRACE_DIR": str(self.logs)}
        proc = subprocess.Popen(["bash", "run.sh"], cwd=self.root, env=env)
        self.assertEqual(proc.wait(), 0)
        reads, _ = TT.reads_of(TT.parse_logs(self.logs), proc.pid, self.repo)
        self.assertEqual(reads["data.csv"], ["step.sh"])
        self.assertEqual((reads["run.sh"], reads["step.sh"]), ([], []))


class Misses(unittest.TestCase):
    TRACES = TM.Traces(
        "c" * 40,
        {
            "tools/hosts/tests/test_a.py": {"tools/hosts/x.sh": ["tools/hosts/a.sh", "tools/hosts/b.sh"]},
            "factory/audit/tests/test_b.py": {"tools/hosts/x.sh": []},
            "factory/audit/tests/test_gone.py": {"tools/hosts/x.sh": []},
        },
    )
    HERE = frozenset({"tools/hosts/tests/test_a.py", "factory/audit/tests/test_b.py"})

    def test_a_test_that_read_a_changed_file_is_a_miss_when_left_out_or_its_job_skipped(self) -> None:
        got = changed_tests.Needs(["tools/hosts/x.sh"], ["tools/hosts/tests/test_a.py"])
        gate = path_gate.Gate(skip={"unit-hosts": "no pattern"})
        found, covered = TM.misses_of("#1", got, self.HERE, gate, self.TRACES)
        self.assertEqual(
            sorted((m.kind, m.test, len(m.via)) for m in found),
            [(TM.GATE, "tools/hosts/tests/test_a.py", 2), (TM.SELECTOR, "factory/audit/tests/test_b.py", 0)],
        )
        self.assertEqual(covered, 1)

    def test_run_everything_and_a_kept_enforcer_miss_nothing(self) -> None:
        got = changed_tests.Needs(["tools/hosts/x.sh"], everything="check.yml")
        gate = path_gate.Gate(skip={"unit-hosts": "no pattern"}, keep=["tools/hosts/tests/test_a.py"])
        self.assertEqual(TM.misses_of("#1", got, self.HERE, gate, self.TRACES), ([], 1))

    def test_the_table_counts_each_kind_and_names_each_chain(self) -> None:
        miss = TM.Miss(TM.GATE, "#7", "f.sh", "t/tests/test_a.py", ["a.sh", "b.sh"])
        rows = [
            {"label": "#7", "covered_two_step": 0, "misses": [vars(miss)]},
            {"label": "#8", "skipped": "merge-tree: conflict"},
        ]
        text = TM.table(rows, self.TRACES)
        self.assertIn("| path_gate | 1 | 1 |", text)
        self.assertIn("1 replayed, 1 skipped (#8)", text)
        self.assertIn("`t/tests/test_a.py` -> `a.sh` -> `b.sh` -> `f.sh`", text)
        self.assertIn("missed: 1.", text)


if __name__ == "__main__":
    unittest.main()
