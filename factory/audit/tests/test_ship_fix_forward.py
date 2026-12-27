# why: one PR per red run of main in factory/ship_merge.py (make land): the use, the lock and the arming, with gh faked

from __future__ import annotations

import concurrent.futures
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

from repo_template import load_module

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SHIP = load_module("hart_ship_fix_forward_under_test", hartlib.root.REPO_ROOT / "factory/ship.py")
MERGE = SHIP.ship_merge
SHA = "a" * 40
UNARMED = {"state": "OPEN", "autoMergeRequest": None}
RED = [{"databaseId": 9, "status": "completed", "conclusion": "failure", "url": "u", "headSha": SHA}]


class FixForwardCase(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name) / "land"
        self.uses, self.lock = self.dir / "fix_forward.json", self.dir / "fix_forward.lock"
        self.merges: list[tuple[str, float | None]] = []
        self.arming, self.after, self.main = (0, ""), json.dumps(UNARMED), RED
        env = {"HART_LAND_LOGS": str(self.dir), "HART_LAND_COMMIT": SHA}
        for patch in (
            unittest.mock.patch.dict(os.environ, env),
            unittest.mock.patch.multiple(MERGE, gh=self.gh, mixed=lambda *_: [], refuse_unreviewed=lambda *_: None),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)

    def gh(self, _: Path, *args: str, check: bool = True, timeout: float | None = None) -> subprocess.CompletedProcess:
        code, said = 0, json.dumps(self.main)
        if args[:2] == ("pr", "merge"):
            self.merges.append((args[2], timeout))
            code, said = self.arming
        elif args[:2] == ("pr", "view"):
            fix = {"title": "Fixes main red: x", "body": "Fixes main red: 9"} if self.main else {"title": "t"}
            pr = {"number": int(args[2]), "baseRefName": "main", "headRefOid": SHA, **UNARMED, **fix}
            said = self.after if self.merges and timeout else json.dumps(pr)
        if check and code:
            raise SHIP.ShipError(said)
        return subprocess.CompletedProcess(args, code, said, said)

    def land(self, number: int) -> str:
        try:
            return "armed" if MERGE.land(Path(), number) == 0 else "not armed"
        except SHIP.ShipError as exc:
            return str(exc)

    def used(self) -> dict:
        return json.loads(self.uses.read_text())

    def test_of_two_landings_at_once_one_arms_and_the_other_is_refused(self) -> None:
        both, slow, put = threading.Barrier(2), threading.Barrier(2), MERGE.put

        def together(*_: object) -> list[str]:
            both.wait(10)
            return []

        def late(path: Path, text: str) -> None:
            if path == self.uses:
                with contextlib.suppress(threading.BrokenBarrierError):
                    slow.wait(0.5)
            put(path, text)

        meet = unittest.mock.patch.multiple(MERGE, mixed=together, put=late)
        with meet, concurrent.futures.ThreadPoolExecutor(2) as pool:
            said = dict(zip((5, 6), pool.map(self.land, (5, 6)), strict=True))
        won = next(n for n, text in said.items() if text == "armed")
        self.assertIn(f"already used by #{won}", said[11 - won])
        self.assertEqual((self.used(), self.merges), ({"9": won}, [(str(won), MERGE.FIX_WAIT)]))

    def test_a_pr_left_open_and_unarmed_frees_the_run(self) -> None:
        self.arming = (1, "no")
        self.assertIn("gh pr merge failed:\nno", self.land(5))
        self.assertEqual(self.used(), {})
        self.arming = (0, "")
        self.assertEqual((self.land(6), self.used()), ("armed", {"9": 6}))

    def test_a_head_that_cannot_be_written_down_frees_the_run(self) -> None:
        (self.dir / "5.armed").mkdir(parents=True)
        self.assertIn("its head could not be written down", self.land(5))
        self.assertEqual((self.used(), self.merges), ({}, []))

    def test_an_arming_that_may_have_worked_keeps_the_run_for_that_pr(self) -> None:
        armed, merged = {**UNARMED, "autoMergeRequest": {}}, {**UNARMED, "state": "MERGED"}
        for name, code, after in (
            ("timed out", 124, json.dumps(UNARMED)), ("unreadable", 1, "not json"), ("a list", 1, "[]"),
            ("no arming field", 1, '{"state": "OPEN"}'), ("armed", 1, json.dumps(armed)),
            ("merged", 1, json.dumps(merged)),
        ):  # fmt: skip
            with self.subTest(name=name):
                self.uses.unlink(missing_ok=True)
                self.arming, self.after = (code, "no"), after
                self.assertIn("gh pr merge failed", self.land(5))
                self.assertEqual(self.used(), {"9": 5})
                self.arming = (0, "")
                self.assertIn("already used by #5", self.land(6))
                self.assertEqual(self.land(5), "armed")

    def test_a_use_that_cannot_be_written_down_arms_nothing(self) -> None:
        put = MERGE.put

        def full(path: Path, text: str) -> None:
            if path == self.uses:
                raise OSError("full")
            put(path, text)

        with unittest.mock.patch.object(MERGE, "put", full):
            self.assertIn(f"{self.uses} cannot be written (full)", self.land(5))
        self.assertEqual(self.merges, [])

    def test_a_lock_that_cannot_be_opened_stops_only_a_fix_forward(self) -> None:
        self.lock.mkdir(parents=True)
        self.assertIn(f"{self.lock} cannot be locked", self.land(5))
        self.assertEqual((self.merges, self.uses.exists()), ([], False))
        self.main = []
        self.assertEqual((self.land(5), self.merges), ("armed", [("5", None)]))

    def test_an_ordinary_landing_takes_no_lock_and_records_no_use(self) -> None:
        self.main = []
        self.assertEqual(self.land(5), "armed")
        self.assertEqual((self.lock.exists(), self.uses.exists()), (False, False))


if __name__ == "__main__":
    unittest.main()
