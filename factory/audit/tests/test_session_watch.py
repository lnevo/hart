from __future__ import annotations

import json
import os
import plistlib
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import clear_session  # noqa: E402
import session_inbox as inbox  # noqa: E402
import session_watch as sw  # noqa: E402

NOW = datetime.fromisoformat("2026-12-18T10:00:00-05:00")
SID = "aaaaaaaa-1111-2222-3333-444444444444"
PID = os.getpid()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "hart"
        self.reg = Path(tmp.name) / "sessions"
        self.pages = Path(tmp.name) / "repo"
        self.base.mkdir()

    def statusline(self, sid: str, pct: int, at: datetime = NOW) -> None:
        write(self.base / "statusline" / f"{sid}.json", json.dumps({"*": {"pct": pct, "at": at.isoformat()}}))

    def register(self, sid: str, name: str, pid: int = PID) -> None:
        write(self.reg / f"{pid}.json", json.dumps({"pid": pid, "sessionId": sid, "name": name}))

    def events(self, *rows: str) -> None:
        write(self.base / "session-events.log", "\n".join(rows) + "\n")

    def sessions(self) -> list[sw.Session]:
        with mock.patch.dict(os.environ, {"HART_SESSION_EVENTS": str(self.base / "session-events.log")}):
            return sw.live_sessions(self.base, NOW, self.pages, self.reg)

    def ctx(self, **kw: Any) -> sw.Ctx:
        c = sw.Ctx(self.base, NOW, root=self.pages, sessions=self.sessions())
        for k, v in kw.items():
            setattr(c, k, v)
        return c


class Sessions(Fixture):
    def test_name_and_desk_role_come_from_registry_and_desk_state(self) -> None:
        self.statusline(SID, 55)
        self.register(SID, "hart-3e")
        write(
            self.base / "desk-state.md",
            "# Desk state. Holder: Dispatcher (hart-3e, Sonnet). Superintendent: hart-93 (Opus).",
        )
        (s,) = self.sessions()
        self.assertEqual((s.name, s.role, s.pct, s.key), ("hart-3e", "desk", 55, "desk"))

    def test_four_roles_map_from_todays_names(self) -> None:
        write(
            self.base / "desk-state.md", "# Desk state. Holder: Dispatcher (hart-3e, Sonnet). Superintendent: hart-93."
        )
        for name, role, key in (
            ("Superintendent", "superintendent", "superintendent"),
            ("Dispatcher", "desk", "desk"),
            ("HQ lead", "lead", "hq-lead"),
            ("Landing lead", "lead", "landing-lead"),
            ("hart-93", "superintendent", "superintendent"),
            ("lees-mac-mini-4", "other", "lees-mac-mini-4"),
        ):
            with self.subTest(name=name):
                self.statusline(SID, 55)
                self.register(SID, name)
                (s,) = self.sessions()
                self.assertEqual((s.role, s.key), (role, key))

    def test_holder_named_without_hart_id(self) -> None:
        write(self.base / "desk-state.md", "# Desk state. Holder: Front Desk (Sonnet, 22:47). Superintendent: Boss.")
        self.assertEqual(sw.desk_holders(self.base), {"front-desk": "desk", "boss": "superintendent"})

    def test_session_named_hq_lead_at_55_delivers(self) -> None:
        self.statusline(SID, 55)
        self.register(SID, "HQ lead")
        c = self.ctx()
        log = sw.deliver(sw.context_checks(c), c, False)
        self.assertTrue(log)
        self.assertTrue(inbox.unread("hq-lead", self.base))
        self.assertTrue(inbox.unread("desk", self.base))

    def test_lead_role_from_project_page(self) -> None:
        self.statusline(SID, 10)
        self.register(SID, "hart-5e")
        write(self.pages / "wiki/projects/x.md", "Status: active\nLead: hart-5e, since 12-17\n")
        (s,) = self.sessions()
        self.assertEqual((s.role, s.key), ("lead", "hart-5e"))

    def test_ended_session_is_skipped(self) -> None:
        self.statusline(SID, 70)
        self.register(SID, "hart-5e")
        self.events(f"{NOW.isoformat()}\taaaaaaaa\thart-5e\tnew", f"{NOW.isoformat()}\taaaaaaaa\t-\tended\tother\t-")
        self.assertEqual(self.sessions(), [])

    def test_stale_statusline_and_dead_pid_are_skipped(self) -> None:
        self.statusline(SID, 70, NOW - timedelta(hours=2))
        self.register(SID, "hart-5e")
        self.assertEqual(self.sessions(), [])
        self.statusline(SID, 70)
        self.register(SID, "hart-5e", pid=2**22 + 12345)
        (self.reg / f"{PID}.json").unlink()
        self.assertEqual(self.sessions(), [])

    def test_name_falls_back_to_events_log(self) -> None:
        self.statusline(SID, 70)
        self.events(f"{NOW.isoformat()}\taaaaaaaa\thart-7a\tnew")
        (s,) = self.sessions()
        self.assertEqual(s.name, "hart-7a")


class ContextAlerts(Fixture):
    def test_below_fifty_nothing(self) -> None:
        self.statusline(SID, 49)
        self.register(SID, "hart-5e")
        self.assertEqual(sw.context_checks(self.ctx()), [])

    def test_fifty_alerts_session_and_cover_then_throttles_in_band(self) -> None:
        self.statusline(SID, 52)
        self.register(SID, "hart-5e")
        write(self.pages / "wiki/projects/x.md", "Status: active\nLead: hart-5e, since 12-17\n")
        c = self.ctx()
        first = sw.context_checks(c)
        self.assertEqual([a.to for a in first], ["hart-5e", "desk"])
        self.assertIn("Name your hand-off point", first[0].text)
        self.assertIn("make clear-self", first[0].text)
        self.assertIn("make clear-self", first[1].text)
        self.assertEqual(sw.context_checks(c), [])

    def test_ladder_numbers_are_the_skill_ladder(self) -> None:
        self.assertEqual((sw.BAND_FROM, sw.FIRM_FROM), (50, 70))

    def test_seventy_is_firmer_and_new_band_alerts_again(self) -> None:
        self.statusline(SID, 62)
        self.register(SID, "hart-5e")
        c = self.ctx()
        (a, *_) = sw.context_checks(c)
        self.assertIn("Name your hand-off point", a.text)
        self.statusline(SID, 71)
        c.sessions = self.sessions()
        (a, *_) = sw.context_checks(c)
        self.assertIn("Launch nothing new and hand off now", a.text)
        self.assertIn("make clear-self HANDOVER=<file> TASKS=closed", a.text)
        self.assertNotIn("clear-ready", a.text)

    def test_drop_below_band_resets_throttle(self) -> None:
        self.statusline(SID, 52)
        self.register(SID, "hart-5e")
        c = self.ctx()
        sw.context_checks(c)
        self.statusline(SID, 5)
        c.sessions = self.sessions()
        sw.context_checks(c)
        self.statusline(SID, 52)
        c.sessions = self.sessions()
        self.assertTrue(sw.context_checks(c))

    def test_desk_session_is_covered_by_superintendent(self) -> None:
        self.statusline(SID, 55)
        self.register(SID, "hart-3e")
        write(self.base / "desk-state.md", "Holder: Dispatcher (hart-3e, Sonnet).")
        self.assertEqual([a.to for a in sw.context_checks(self.ctx())], ["desk", "superintendent"])


class Housekeeping(Fixture):
    def ledger(self, *rows: str) -> None:
        write(
            self.base / "api-jobs/ledger.tsv", "id\tagent\tstatus\tcost_usd\tturns\tseconds\n" + "\n".join(rows) + "\n"
        )

    def test_week_starts_thursday_1900_eastern(self) -> None:
        start = sw.week_start(datetime.fromisoformat("2026-12-18T10:00:00-05:00"))
        self.assertEqual(start.isoformat(), "2026-12-17T19:00:00-05:00")
        before = sw.week_start(datetime.fromisoformat("2026-12-17T18:59:00-05:00"))
        self.assertEqual(before.isoformat(), "2026-12-10T19:00:00-05:00")
        self.assertEqual(sw.week_start(datetime.fromisoformat("2026-12-17T19:00:00-05:00")).day, 17)

    def test_budget_alerts_highest_crossed_once_to_superintendent(self) -> None:
        self.ledger("20261218-060000-a\tx\tsuccess\t160.0\t1\t1")
        c = self.ctx()
        (a,) = sw.budget_checks(c)
        self.assertEqual(a.to, "superintendent")
        self.assertIn("75%", a.text)
        self.assertEqual(sw.budget_checks(c), [])

    def test_budget_ignores_spend_before_the_week(self) -> None:
        self.ledger("20261217-120000-a\tx\tsuccess\t199.0\t1\t1")
        self.assertEqual(sw.budget_checks(self.ctx()), [])

    def test_jobs_first_run_seeds_then_alerts_on_new_finished_and_capped(self) -> None:
        self.ledger("20261214-000000-a\tx\tsuccess\t0.5\t1\t1")
        c = self.ctx()
        self.assertEqual(sw.job_checks(c), [])
        self.ledger(
            "20261214-000000-a\tx\tsuccess\t0.5\t1\t1",
            "20261218-090000-b\tauditor\terror_max_budget_usd\t2.0\t9\t9",
        )
        (a,) = sw.job_checks(c)
        self.assertEqual(a.to, "desk")
        self.assertIn("hit its cap", a.text)
        self.assertEqual(sw.job_checks(c), [])

    def test_desk_state_stale_only_with_live_leads(self) -> None:
        f = self.base / "desk-state.md"
        write(f, "x")
        old = (NOW - timedelta(minutes=90)).timestamp()
        os.utime(f, (old, old))
        self.statusline(SID, 10)
        self.register(SID, "hart-5e")
        write(self.pages / "wiki/projects/x.md", "Status: active\nLead: hart-5e, since 12-17\n")
        (a,) = sw.desk_checks(self.ctx())
        self.assertEqual(a.to, "desk")
        self.assertEqual(sw.desk_checks(self.ctx(sessions=[])), [])

    def test_pr_red_and_merged_go_to_desk(self) -> None:
        red = {
            "number": 5,
            "headRefName": "agent/x",
            "statusCheckRollup": [{"conclusion": "FAILURE", "status": "COMPLETED"}],
            "updatedAt": NOW.isoformat(),
        }
        c = self.ctx(gh=lambda: [red], view=lambda n: "MERGED")
        c.state["open_prs"] = [5, 6]
        alerts = sw.pr_checks(c)
        self.assertEqual({a.key for a in alerts if a.to == "desk"}, {"pr-red:5", "pr-merged:6"})

    def test_run_once_one_failing_check_does_not_stop_others(self) -> None:
        def boom(ctx: sw.Ctx) -> list[sw.Alert]:
            raise RuntimeError("x")

        ok = lambda ctx: [sw.Alert("k", "desk", "hello")]  # noqa: E731  # why: one-line stub
        with mock.patch.object(sw, "CHECKS", [boom, ok]), mock.patch("sys.stderr"):
            out = sw.run_once(self.ctx())
        self.assertEqual(out, ["desk: hello"])
        self.assertEqual(inbox.unread("desk", self.base), ["[session-watch 10:00] hello"])


class Delivery(Fixture):
    def test_same_alert_key_is_sent_once(self) -> None:
        c = self.ctx()
        a = [sw.Alert("k", "desk", "hi")]
        sw.deliver(a, c, False)
        sw.deliver(a, c, False)
        self.assertEqual(len(inbox.lines_of("desk", self.base)), 1)

    def test_type_fallback_skips_a_role_with_a_waiter_and_types_otherwise(self) -> None:
        self.statusline(SID, 10)
        self.register(SID, "hart-3e")
        write(self.base / "desk-state.md", "Holder: Dispatcher (hart-3e, x).")
        c = self.ctx()
        w = clear_session.World()
        calls: list[str] = []

        def fake_iterm(tty: str, act: str, w: object, words: str = "") -> str:
            calls.append(act)
            return "❯ "

        with (
            mock.patch.object(clear_session, "tty_of", return_value="/dev/ttys001"),
            mock.patch.object(clear_session, "iterm", side_effect=fake_iterm),
            mock.patch.object(clear_session, "screen_input_empty", return_value=True),
        ):
            write(inbox.waiter_path("desk", self.base), str(PID))
            sw.deliver([sw.Alert("a", "desk", "x")], c, True, w)
            self.assertEqual(calls, [])
            inbox.waiter_path("desk", self.base).unlink()
            log = sw.deliver([sw.Alert("b", "desk", "y")], c, True, w)
        self.assertEqual(calls, ["type"])
        self.assertEqual(len(log), 1)

    def test_type_fallback_respects_nonempty_input(self) -> None:
        self.statusline(SID, 10)
        self.register(SID, "hart-3e")
        write(self.base / "desk-state.md", "Holder: Dispatcher (hart-3e, x).")
        c = self.ctx()
        with (
            mock.patch.object(clear_session, "tty_of", return_value="/dev/ttys001"),
            mock.patch.object(clear_session, "iterm", return_value="❯ half typed"),
            mock.patch.object(clear_session, "styled_screen", return_value=None),  # why: never read a real tab
        ):
            log = sw.deliver([sw.Alert("b", "desk", "y")], c, True, clear_session.World())
        self.assertIn("input line not empty", log[-1])

    def test_only_a_fresh_unused_marker_counts_as_clearing_itself(self) -> None:
        env = {"HART_CLEAR_DIR": str(self.base / "clear")}
        w = clear_session.World(env=env, now=lambda: NOW)
        path = clear_session.marker_path(PID, env)
        for age, extra, clearing in (
            (timedelta(minutes=3), {}, True),
            (clear_session.READY_TTL + timedelta(minutes=1), {}, False),  # why: dry run, clear-ready, dead waiter
            (timedelta(minutes=3), {"why": "clear-self gave up: x"}, False),
            (timedelta(minutes=3), {"used": "x"}, False),
        ):
            with self.subTest(age=age, extra=extra):
                write(path, json.dumps({"pid": PID, "at": (NOW - age).isoformat(), "tasks": "closed", **extra}))
                self.assertEqual(sw.clearing_itself(PID, w), clearing)


class Usage(Fixture):
    def test_record_and_summary(self) -> None:
        self.statusline(SID, 62)
        self.register(SID, "hart-5e")
        write(self.base / "api-jobs/ledger.tsv", "h\n20261218-090000-b\tx\tsuccess\t2.5\t1\t1\n")
        c = self.ctx()
        line = sw.record_usage(c, plan=False)
        self.assertEqual(line["sessions"], [{"name": "hart-5e", "role": "other", "pct": 62}])
        self.assertEqual(line["week"]["jobs"], 1)
        self.statusline(SID, 8)
        sw.record_usage(self.ctx(), plan=False)
        text = "\n".join(sw.usage_summary(self.base, date(2026, 12, 18)))
        self.assertIn("other: peak context 62%, hand-offs 1", text)
        self.assertIn("API 2026-12-18: $2.50", text)
        self.assertEqual(sw.usage_summary(self.base / "none", None), ["no usage recorded"])


class Plist(unittest.TestCase):
    def test_plist_runs_make_session_watch_every_three_minutes(self) -> None:
        data = plistlib.loads(sw.plist(Path("/repo"), "/usr/bin", Path("/home/u/.cache/hart")))
        self.assertEqual(data["ProgramArguments"], ["/usr/bin/make", "-C", "/repo", "session-watch"])
        self.assertEqual(data["StartInterval"], 180)


class Inbox(Fixture):
    def test_append_unread_take_marks_read(self) -> None:
        inbox.append("desk", "one", self.base)
        inbox.append("desk", "two\nlines", self.base)
        self.assertEqual(inbox.unread("desk", self.base), ["one", "two lines"])
        self.assertEqual(inbox.take("desk", self.base), ["one", "two lines"])
        self.assertEqual(inbox.unread("desk", self.base), [])
        inbox.append("desk", "three", self.base)
        self.assertEqual(inbox.take("desk", self.base), ["three"])

    def test_wait_returns_when_a_line_arrives_and_clears_pid_file(self) -> None:
        def arrive(_: float) -> None:
            inbox.append("desk", "news", self.base)

        self.assertEqual(inbox.wait("desk", self.base, sleep=arrive, polls=3), ["news"])
        self.assertFalse(inbox.waiter_path("desk", self.base).exists())

    def test_wait_gives_up_after_polls_and_waiting_tracks_pid(self) -> None:
        self.assertEqual(inbox.wait("desk", self.base, sleep=lambda _: None, polls=2), [])
        write(inbox.waiter_path("desk", self.base), str(PID))
        self.assertTrue(inbox.waiting("desk", self.base))
        self.assertFalse(inbox.waiting("desk", self.base, alive=lambda p: False))

    def test_odd_names_become_safe_keys_and_never_raise(self) -> None:
        self.assertEqual(inbox.slug("HQ lead"), "hq-lead")
        self.assertEqual(inbox.slug("../x"), "x")
        self.assertEqual(inbox.slug("***"), "unnamed")
        inbox.append("HQ lead", "yes", self.base)
        self.assertEqual(inbox.unread("hq-lead", self.base), ["yes"])
        self.assertEqual(inbox.waiter_path("HQ lead", self.base).name, "hq-lead.waiting")


if __name__ == "__main__":
    unittest.main()
