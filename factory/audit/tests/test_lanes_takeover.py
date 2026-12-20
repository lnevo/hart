from __future__ import annotations


import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import lanes  # noqa: E402
from test_lanes import NOW, PAGE, Repo, pr  # noqa: E402


class Takeover(Repo):
    def git_worktree(self) -> None:
        git = ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        tree = self.root / "wt"
        subprocess.run([*git, "worktree", "add", "-q", "-b", "agent/claude/x", str(tree)], check=True)
        (tree / "wiki/projects").mkdir(parents=True)
        (tree / "wiki/projects/process-reset.md").write_text(PAGE, encoding="utf-8")
        self.tree = tree

    def test_in_a_worktree_the_line_moves_the_event_is_logged_and_next_and_open_prs_print(self) -> None:
        self.git_worktree()
        prs = [pr(7, "Lane P-L7 of process-reset", draft=True), pr(8, "Lane P-L8 of slim-down")]
        out = lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW), self.tree, prs)
        text = (self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8")
        self.assertIn("Status: active\nLead: hart-a7, since 2026-12-05 20:00\n\nGoal", text)
        self.assertEqual(out[0], "process-reset: lead hart-a7 since 2026-12-05 20:00 (was hart-43)")
        self.assertIn("## Next (hand-off, 2026-12-05 18:00)", out)
        self.assertIn("1. Land P-L16.", out)
        self.assertIn(
            "  no session id logged: orient finds the lead by the name hart-a7 only, so a /rename reads as gone", out
        )
        self.assertNotIn("- not this one", out)
        self.assertEqual(out[-2:], ["Open lane PRs (1):", "  P-L7 open #7"])
        logged = self.logged()
        self.assertEqual(
            [(e["kind"], e["project"], e["name"], e["previous"]) for e in logged],
            [("coordinator", "process-reset", "hart-a7", "hart-43")],
        )
        self.assertNotIn("session", logged[0])

    def test_a_takeover_logs_the_session_id_and_the_lead_line_stays_plain(self) -> None:
        self.git_worktree()
        out = lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW, "sid-a7"), self.tree, [])
        self.assertFalse([line for line in out if "no session id" in line])
        self.assertEqual(self.logged()[0]["session"], "sid-a7")
        text = (self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8")
        self.assertIn("\nLead: hart-a7, since 2026-12-05 20:00\n", text)
        found = lanes.coordinator("process-reset", text, lanes.coordinator_events())
        self.assertEqual((found.name, found.source, found.session), ("hart-a7", "event", "sid-a7"))

    def test_the_main_checkout_keeps_its_page_logs_the_event_and_starts_the_job_that_ships_the_line(self) -> None:
        self.git_worktree()
        shipped: list[tuple[str, str, datetime]] = []

        def ship(slug: str, name: str, when: datetime) -> str:
            self.assertEqual(len(self.logged()), 1)
            shipped.append((slug, name, when))
            return "  page line: log /x.log"

        out = lanes.takeover(
            lanes.Takeover("process-reset", "hart-a7", NOW), self.root, "gh pr list failed: offline", ship
        )
        self.assertEqual((self.root / "wiki/projects/process-reset.md").read_text(encoding="utf-8"), PAGE)
        self.assertEqual(shipped, [("process-reset", "hart-a7", NOW)])
        self.assertEqual(out[1], "  page line: log /x.log")
        self.assertEqual(out[-1], "Open lane PRs: not read (gh pr list failed: offline)")

    def test_in_a_worktree_no_job_starts(self) -> None:
        self.git_worktree()
        lanes.takeover(
            lanes.Takeover("process-reset", "hart-a7", NOW), self.tree, [], ship=mock.Mock(side_effect=AssertionError)
        )

    def test_a_job_that_cannot_start_is_an_error_after_the_event(self) -> None:
        self.git_worktree()
        with self.assertRaisesRegex(lanes.LaneError, "did not start"):
            lanes.takeover(
                lanes.Takeover("process-reset", "hart-a7", NOW), self.root, [], ship=mock.Mock(side_effect=OSError("x"))
            )
        self.assertEqual(len(self.logged()), 1)

    def test_a_takeover_from_the_main_checkout_holds_past_two_weeks(self) -> None:
        self.git_worktree()
        lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW), self.root, [], ship=lambda *_: "")
        later = NOW + timedelta(days=20)
        self.assertEqual(lanes.coordinator("process-reset", PAGE, lanes.coordinator_events()).name, "hart-a7")
        out = lanes.takeover(lanes.Takeover("process-reset", "hart-b2", later), self.tree, [])
        self.assertTrue(out[0].endswith("(was hart-a7)"), out[0])

    def test_a_page_that_is_not_active_is_refused_and_nothing_changes(self) -> None:
        self.git_worktree()
        (self.tree / "wiki/projects/slim-down.md").write_text("# Slim\n\nStatus: done\n", encoding="utf-8")
        with self.assertRaises(lanes.LaneError):
            lanes.takeover(lanes.Takeover("slim-down", "hart-a7", NOW), self.tree, [])
        self.assertEqual(
            (self.tree / "wiki/projects/slim-down.md").read_text(encoding="utf-8"), "# Slim\n\nStatus: done\n"
        )
        self.assertFalse(self.events.exists())

    def test_an_event_that_cannot_be_logged_leaves_the_page(self) -> None:
        self.git_worktree()
        with mock.patch.object(lanes.events, "append", side_effect=OSError("disk full")):
            with self.assertRaises(lanes.LaneError):
                lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW), self.tree, [])
        self.assertEqual((self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8"), PAGE)

    def test_a_name_with_a_comma_or_a_newline_is_refused(self) -> None:
        self.git_worktree()
        for name in ("a, b", "hart-1\nStatus: done", " "):
            with self.assertRaises(lanes.LaneError):
                lanes.takeover(lanes.Takeover("process-reset", name, NOW), self.tree, [])
        self.assertEqual((self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8"), PAGE)
        self.assertFalse(self.events.exists())

    def test_the_line_is_added_under_status_or_replaces_a_malformed_one(self) -> None:
        when = NOW
        self.assertEqual(
            lanes.set_coordinator_line("# P\n\nStatus: active\n\nText\n", "hart-1", when),
            "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n\nText\n",
        )
        self.assertEqual(
            lanes.set_coordinator_line("# P\n\nStatus: active\nLead: hart-0\n", "hart-1", when),
            "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n",
        )
        for old in (
            "Lead: hart-0, since 2026-12-01 10:00",
            "Lead: hart-0, since 2026-12-01 10:00\nLead: hart-2, since 2026-12-02 10:00",
            "Lead: hart-2\nLead: hart-0, since 2026-12-01 10:00\nClaimed: b, /x, since 2026-12-01 10:00",
        ):
            if "Claimed" in old:
                want = "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n"
                want += "Claimed: b, /x, since 2026-12-01 10:00\n\nText\n"
                self.assertEqual(
                    lanes.set_coordinator_line(f"# P\n\nStatus: active\n{old}\n\nText\n", "hart-1", when), want
                )
                continue
            self.assertEqual(
                lanes.set_coordinator_line(f"# P\n\nStatus: active\n{old}\n\nText\n", "hart-1", when),
                "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n\nText\n",
                "a takeover writes its Lead line in place of the old one",
            )
        with self.assertRaises(lanes.LaneError):
            lanes.set_coordinator_line("# P\n", "hart-1", when)


class Etas(Repo):
    def test_one_note_per_lane(self) -> None:
        self.assertEqual(
            lanes.post_etas("process-reset", ["P-L1", "P-L2"], "23:30"),
            ["process-reset P-L1: ETA 23:30", "process-reset P-L2: ETA 23:30"],
        )
        self.assertEqual(
            [(e["kind"], e["lane"], e["eta"]) for e in self.logged()],
            [("note", "P-L1", "23:30"), ("note", "P-L2", "23:30")],
        )

    def test_a_note_with_several_lanes_posts_one_eta_each(self) -> None:
        got = lanes.post_note(lanes.Note("", "process-reset", "P-L1 P-L2", "23:30"))
        self.assertEqual(got, ["process-reset P-L1: ETA 23:30", "process-reset P-L2: ETA 23:30"])
        for note in (("", "process-reset", "P-L1 P-L2"), ("words", "process-reset", "P-L1 P-L2", "23:30")):
            self.assertRaises(lanes.LaneError, lanes.post_note, lanes.Note(*note))
        self.assertEqual(len(self.logged()), 2)

    def test_a_bad_eta_or_lane_writes_nothing(self) -> None:
        bad = ("soon", "25:99", "2360", "Foo 14:00", "2026-02-30 08:00", "2026-12-06 24:00")
        for lanes_given, eta in [([], "23:30"), (["P L1;x"], "23:30"), *((["P-L1"], b) for b in bad)]:
            with self.assertRaises(lanes.LaneError):
                lanes.post_etas("process-reset", lanes_given, eta)
        self.assertFalse(self.events.exists())
        for eta in ("2330", "Thu 14:00", "thursday 9:05", "2026-12-06 08:15"):
            lanes.post_etas("process-reset", ["P-L1"], eta)
