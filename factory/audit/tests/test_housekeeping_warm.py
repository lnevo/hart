"""housekeeping.warm_golden: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import test_housekeeping as T  # noqa: E402

HK = T.HK
git = T.git


class WarmGolden(unittest.TestCase):
    base: Path
    repo: Path
    tree: Path

    def setUp(self) -> None:
        T.FastForward.setUp(cast(Any, self))
        self.calls: list[list[str]] = []

    def run_fake(self, code: int = 0, out: str = "") -> Any:
        def run(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            if args[0] == "git":
                return HK.run_cmd(args, cwd, timeout)
            self.calls.append(list(args))
            return subprocess.CompletedProcess(args, code, out, "")

        return run

    def script(self) -> Path:
        path = self.repo / HK.WARM
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        return path

    def test_after_the_fast_forward_it_starts_the_warm_build_in_the_main_checkout(self) -> None:
        script = self.script()
        lines = HK.warm_golden(self.tree, self.run_fake(out="golden warm: started for origin/main\n"))
        self.assertEqual(["golden warm: started for origin/main"], lines)
        self.assertEqual([[sys.executable, str(script), "start"]], self.calls)

    def test_the_land_job_starts_it_at_the_merge_after_the_fast_forward(self) -> None:
        self.script()
        lines = HK.at_merge(self.tree, self.run_fake(out="golden warm: started"))
        self.assertIn("golden warm: started", lines)
        self.assertLess(
            lines.index("main checkout: fast-forwarded 2 commit(s) to origin/main"), lines.index("golden warm: started")
        )

    def test_after_main_s_run_the_land_job_does_not_warm_again(self) -> None:
        script = self.script()
        HK.after_land(self.tree, self.run_fake(), lock=self.base / "lock")
        self.assertNotIn([sys.executable, str(script), "start"], self.calls)

    def test_a_checkout_without_the_script_starts_nothing_and_says_nothing(self) -> None:
        self.assertEqual([], HK.warm_golden(self.tree, self.run_fake()))
        self.assertEqual([], self.calls)

    def test_no_main_checkout_adds_no_line_to_the_fast_forward_s(self) -> None:
        self.assertEqual([], HK.warm_golden(self.base / "not-a-repo", self.run_fake()))

    def test_a_main_checkout_off_main_starts_nothing_and_never_raises(self) -> None:
        self.script()

        def raises(args: list[str], cwd: object, timeout: float) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(args, timeout)

        self.assertTrue(HK.warm_golden(self.tree, raises)[0].startswith("golden warm: not started (TimeoutExpired"))
        git("checkout", "-q", "-b", "side", cwd=self.repo)
        self.assertEqual(["golden warm: not started: on side, not main"], HK.warm_golden(self.tree, self.run_fake()))
        self.assertEqual([], self.calls)


if __name__ == "__main__":
    unittest.main()
