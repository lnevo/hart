"""The layout deploy's step-timings rows, stand-in hosts, a log in the test folder (archive/history/wiki/projects/timings.md, T4b)."""

from __future__ import annotations

import unittest

from deploy_gates_harness import PI, GateHarness

GATES = [
    "gate-g0-main",
    "gate-g1-ssh",
    "gate-g2-unpulled",
    "gate-g3-g4-tables",
    "gate-g5-g6-checks",
    "gate-g7-build",
    "gate-g8-win",
]
LAYOUT = "deploy-layout"


class DeployTimingRows(GateHarness):
    small = True

    def setUp(self) -> None:
        super().setUp()
        self.hosts_ok()
        self.log = self.tmp / "timings.tsv"
        # why: the rows are off while events are off (a unit run); a folder of the test's own turns both on
        self.env.update(
            HART_EVENTS_DIR=str(self.tmp / "events"), HART_STEP_TIMINGS_LOG=str(self.log), HART_TIMINGS_HOST=""
        )

    def rows(self) -> list[tuple[str, str, str]]:
        # why: (runner, step, result) of each row in the order written; each row also has its seconds and worktree
        if not self.log.exists():
            return []
        out = []
        for line in self.log.read_text(encoding="utf-8").splitlines():
            cols = line.split("\t")
            self.assertEqual(7, len(cols), line)
            self.assertTrue(cols[3].isdigit(), line)
            self.assertEqual(self.tree.name, cols[6], line)
            out.append((cols[1], cols[2], cols[4]))
        return out

    def phases(self) -> list[tuple[str, str]]:
        return [(step, result) for runner, step, result in self.rows() if runner == LAYOUT]

    def event(self) -> list[str]:
        (line,) = (self.tmp / "deploy_row.log").read_text(encoding="utf-8").splitlines()
        return line.split("|")[1:4]

    def test_a_failed_pi_step_names_no_windows_deploy(self) -> None:
        (self.tmp / "pi_ok").unlink()
        done = self.deploy("--all")
        self.assertNotEqual(0, done.returncode)
        self.assertEqual(["host=pi", f"exit={done.returncode}", "done="], self.event())

    def test_a_pi_and_windows_deploy_writes_each_phase_ok(self) -> None:
        done = self.deploy("--all")
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        pi = ["pi-rsync", "pi-recheck", "pi-apply", "pi-restart", "pi"]
        win = ["win-copy", "win-apply", "win"]
        self.assertEqual([(step, "ok") for step in [*GATES, "gate", "pi-quit", "mac", *pi, *win]], self.phases())
        # why: once the copy started, events.py writes the whole deploy's row (factory/agent/flow_rows.py)
        self.assertEqual([], [r for r in self.rows() if r[0] == "deploy"])

    def test_a_gate_failure_writes_the_failed_phase_and_the_whole_deploy(self) -> None:
        self.down(PI)
        done = self.deploy("--pi")
        self.assertNotEqual(0, done.returncode)
        self.assertEqual(
            [
                ("deploy-layout", "gate-g0-main", "ok"),
                ("deploy-layout", "gate-g1-ssh", "failed"),
                ("deploy-layout", "gate", "failed"),
                ("deploy", "pi", "failed"),
            ],
            self.rows(),
        )

    def test_a_failed_windows_apply_is_the_failed_row(self) -> None:
        (self.tmp / "win_apply_rc").write_text("3\n", encoding="utf-8")
        done = self.deploy("--all")
        self.assertEqual(3, done.returncode, done.stderr[-2000:])
        phases = self.phases()
        self.assertEqual([("win-apply", "failed"), ("win", "failed")], phases[-2:])
        self.assertIn(("pi", "ok"), phases)
        self.assertEqual([], [r for r in self.rows() if r[0] == "deploy"])
        self.assertEqual(["host=pi+win", "exit=3", "done=pi"], self.event())

    def test_the_mac_alone_writes_its_phase_and_the_whole_deploy(self) -> None:
        done = self.deploy()
        self.assertEqual(0, done.returncode, done.stderr[-2000:])
        rows = self.rows()
        self.assertEqual(("deploy-layout", "mac", "ok"), rows[-2])
        self.assertEqual(("deploy", "mac", "ok"), rows[-1])

    def test_a_run_that_deploys_nothing_writes_nothing(self) -> None:
        for flags in (("--check-only", "--pi"), ("--pi", "--dry-run")):
            with self.subTest(flags):
                done = self.deploy(*flags)
                self.assertEqual(0, done.returncode, done.stderr[-2000:])
                self.assertFalse(self.log.exists())

    def test_nothing_is_written_while_events_are_off(self) -> None:
        self.env["HART_EVENTS_DIR"] = "off"
        self.assertEqual(0, self.deploy().returncode)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
