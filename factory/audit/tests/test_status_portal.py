"""The status portal (ADR-040 amendment of 2026-11-30): the event log (factory/agent/events.py), the work data (factory/status/work.py) and the
cards data (factory/status/build.py). Every event goes to a temporary folder; nothing reads GitHub or a host."""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import unittest.mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status", "factory/agent")
import build  # noqa: E402
import history  # noqa: E402
import layout  # noqa: E402
import events  # noqa: E402
import work  # noqa: E402

TZ = timezone(timedelta(hours=-5))


def at(hhmm: str, day: str = "2026-11-30") -> str:
    return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=TZ).isoformat()


def new_york(test: unittest.TestCase) -> None:
    """Run `test` on New York's clock: ETAs are read on the host's local clock, and CI runs in UTC."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()

    def back() -> None:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()

    test.addCleanup(back)


class EventsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_append_writes_one_line_per_event_in_the_days_file(self):
        when = datetime(2026, 11, 30, 12, 0, tzinfo=TZ)
        events.append("note", "eta moved", at=when, folder=self.dir, lane="SP-4", eta="14:00", blocker="")
        events.append("merge", "merged abc", at=when + timedelta(minutes=1), folder=self.dir, pr=7, commit="abc")
        lines = (self.dir / "2026-11-30.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), 2)
        first = json.loads(lines[0])
        self.assertEqual(
            first,
            {"at": "2026-11-30T12:00:00-05:00", "kind": "note", "text": "eta moved", "lane": "SP-4", "eta": "14:00"},
        )

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            events.append("gossip", "x", folder=self.dir)

    def test_read_skips_older_days_and_bad_lines(self):
        (self.dir / "2026-11-28.jsonl").write_text('{"at": "a", "kind": "note"}\n')
        (self.dir / "2026-11-30.jsonl").write_text('{"at": "b", "kind": "note"}\nnot json\n[1]\n{"kind": "note"}\n')
        self.assertEqual([e["at"] for e in events.read(date(2026, 11, 29), self.dir)], ["b"])

    def test_cli_keeps_text_as_text_and_pr_and_exit_as_numbers(self):
        env = {**os.environ, "HART_EVENTS_DIR": str(self.dir)}
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "factory/agent/events.py"),
                "note",
                "eta moved",
                "pr=12",
                "exit=0",
                "commit=1234567",
                "lane=7",
                "eta=1430",
                "branch=12e4567",
            ],
            check=True,
            env=env,
        )
        ev = json.loads(next(self.dir.glob("*.jsonl")).read_text())
        self.assertEqual(
            (ev["pr"], ev["exit"], ev["commit"], ev["lane"], ev["eta"], ev["branch"]),
            (12, 0, "1234567", "7", "1430", "12e4567"),
        )

    def test_a_pr_or_exit_that_is_no_integer_is_refused_and_nothing_written(self):
        for bad in ({"pr": '7"><img src=x onerror=alert(1)>'}, {"exit": "0x"}, {"pr": True}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                events.append("merge", "x", folder=self.dir, **bad)
        env = {**os.environ, "HART_EVENTS_DIR": str(self.dir)}
        for field in ("pr=7 onclick=1", "exit=", "pr=1.5"):
            with self.subTest(field=field):
                cli = subprocess.run(
                    [sys.executable, str(ROOT / "factory/agent/events.py"), "note", "x", field],
                    capture_output=True,
                    text=True,
                    env=env,
                )
                self.assertEqual(cli.returncode, 2)
                self.assertIn("must be an integer", cli.stderr)
        self.assertEqual(list(self.dir.iterdir()), [])


class WorktreeEventTest(unittest.TestCase):
    def test_make_wt_names_the_branch_project_and_lane(self):
        import worktrees

        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.dict(os.environ, {"HART_EVENTS_DIR": d}):
            worktrees.record_new("sp-4", "agent/claude/sp-4", "status-portal", "SP-4")
            worktrees.record_new("misc", "agent/claude/misc", "", "")
            got = [json.loads(line) for f in Path(d).glob("*.jsonl") for line in f.read_text().splitlines()]
        self.assertEqual(
            [(e["kind"], e["branch"], e.get("project"), e.get("lane")) for e in got],
            [("worktree", "agent/claude/sp-4", "status-portal", "SP-4"), ("worktree", "agent/claude/misc", None, None)],
        )


PAGE = "# Status portal (2026-11-30)\n\nStatus: active\nClaimed: agent/claude/sp-4, .claude/worktrees/sp-4, since 2026-11-30 12:00\nLead: hart-ed, since 2026-11-30 12:00\n"


OLD_CODE_PATHS = ("factory/status", "factory/agent")  # why: build.py's CODE_PATHS before tools/ops and hartlib joined


def copy_tracked(paths, dest: Path) -> None:
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *paths], capture_output=True, check=True)
    for rel in filter(None, listed.stdout.decode().split("\0")):
        if (ROOT / rel).is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, dest / rel)


def pr(number, branch, state, merged=None):
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": branch,
        "createdAt": "2026-11-30T17:00:00Z",
        "mergedAt": merged,
        "closedAt": merged,
        "url": f"https://example.invalid/{number}",
        "isDraft": False,
    }


class WorkTest(unittest.TestCase):
    def test_wiki_status_reads_title_status_and_coordinator(self):
        self.assertEqual(
            work.wiki_status(PAGE), ("Status portal (2026-11-30)", "running", "hart-ed, since 2026-11-30 12:00")
        )
        self.assertEqual(work.wiki_status("# X\n\nStatus: done (2026-11-29)\n")[1], "done")
        lead = "# X\n\nStatus: active\nLead: hart-61, since 2026-12-11 00:19\n"
        self.assertEqual(work.wiki_status(lead)[2], "hart-61, since 2026-12-11 00:19", "the Lead form reads too")

    def test_a_coordinator_event_older_than_the_window_still_names_the_coordinator(self):
        old = {"at": "2026-12-01T09:00:00+00:00", "kind": "coordinator", "project": "status-portal", "name": "hart-a7"}
        (p,) = work.build_projects([], [], {"status-portal": PAGE}, coordinators=[old])
        self.assertTrue(p.coordinator.startswith("hart-a7, since "), p.coordinator)

    def test_a_branch_named_by_make_wt_carries_its_prs_into_the_lane(self):
        evs = [
            {
                "at": at("12:00"),
                "kind": "worktree",
                "branch": "agent/claude/sp-4",
                "topic": "sp-4",
                "project": "status-portal",
                "lane": "SP-4",
            },
            {"at": at("12:30"), "kind": "merge", "text": "merged abc", "pr": 41, "commit": "abc"},
        ]
        prs = [pr(41, "agent/claude/sp-4", "MERGED", "2026-11-30T17:30:00Z"), pr(42, "agent/claude/other", "OPEN")]
        p, loose = work.build_projects(evs, prs, {"status-portal": PAGE})
        self.assertEqual((loose.wave, [ln.prs for ln in loose.lanes]), ("unowned", [[42]]))  # why: no Lane line
        self.assertEqual(
            (p.title, p.status, p.coordinator),
            ("Status portal (2026-11-30)", "running", "hart-ed, since 2026-11-30 12:00"),
        )
        self.assertEqual(p.claims, ["agent/claude/sp-4, .claude/worktrees/sp-4, since 2026-11-30 12:00"])
        (lane,) = p.lanes
        self.assertEqual((lane.id, lane.status, lane.prs, lane.branch), ("SP-4", "merged", [41], "agent/claude/sp-4"))
        self.assertEqual(
            [e["kind"] for e in p.timeline], ["worktree", "merge"]
        )  # the merge found its project through its PR

    def test_an_open_pr_is_review_and_a_blocker_note_wins(self):
        evs = [
            {"at": at("12:00"), "kind": "worktree", "branch": "b1", "topic": "t", "project": "p", "lane": "L1"},
            {"at": at("12:00"), "kind": "worktree", "branch": "b2", "topic": "u", "project": "p", "lane": "L2"},
            {
                "at": at("12:10"),
                "kind": "note",
                "text": "waits",
                "project": "p",
                "lane": "L2",
                "blocker": "waits on owner",
            },
        ]
        (p,) = work.build_projects(evs, [pr(1, "b1", "OPEN"), pr(2, "b2", "OPEN")], {})
        self.assertEqual({ln.id: ln.status for ln in p.lanes}, {"L1": "review", "L2": "blocked"})
        self.assertEqual(p.lanes[1].blocker, "waits on owner")

    def test_any_open_pr_keeps_the_lane_in_review(self):
        evs = [{"at": at("12:00"), "kind": "worktree", "branch": "b", "topic": "t", "project": "p", "lane": "L"}]
        prs = [pr(38, "b", "OPEN"), pr(40, "b", "MERGED", "2026-11-30T17:30:00Z")]
        (p,) = work.build_projects(evs, prs, {})
        self.assertEqual((p.lanes[0].status, p.lanes[0].prs), ("review", [38, 40]))

    def test_samples_are_kept_by_time_across_offsets(self):
        now = datetime(2026, 11, 30, 13, 0, tzinfo=TZ)
        evs = [
            {"at": "2026-11-30T17:30:00+00:00", "kind": "sample", "mac_load1": 1.0, "mac_cpus": 8},  # 12:30 here
            {"at": "2026-11-29T13:30:00-04:00", "kind": "sample", "mac_load1": 1.0, "mac_cpus": 8},
        ]  # 12:30 here yesterday: out, though its text sorts after the cutoff
        self.assertEqual(len(work.build(work.Logs(evs, [], {}, []), now)["samples"]), 1)

    def test_make_wt_with_project_and_no_lane_is_project_work_on_the_timeline_not_a_lane(self):
        evs = [
            {"at": at("12:00"), "kind": "worktree", "branch": "agent/claude/fix", "topic": "fix", "project": "p"},
            {"at": at("12:10"), "kind": "note", "project": "p", "text": "Owner: ruling"},
            {"at": at("12:30"), "kind": "merge", "text": "merged abc", "pr": 9, "commit": "abc"},
        ]
        (p,) = work.build_projects(evs, [pr(9, "agent/claude/fix", "MERGED", "2026-11-30T17:30:00Z")], {})
        self.assertEqual(p.lanes, [])  # why: U-L13 item 3, a project event is never a lane row
        self.assertEqual([e["kind"] for e in p.timeline], ["worktree", "note", "merge"])

    def test_a_lane_that_moves_on_drops_its_blocker(self):
        evs = [
            {"at": at("12:00"), "kind": "lane", "project": "p", "lane": "L", "status": "running", "text": "go"},
            {
                "at": at("12:10"),
                "kind": "note",
                "project": "p",
                "lane": "L",
                "blocker": "waits on owner",
                "text": "wait",
            },
            {"at": at("12:20"), "kind": "lane", "project": "p", "lane": "L", "status": "done", "text": "done"},
        ]
        (p,) = work.build_projects(evs, [], {})
        self.assertEqual((p.lanes[0].status, p.lanes[0].blocker), ("done", ""))

    def test_an_eta_past_midnight_is_the_next_day_and_bad_etas_are_no_time(self):
        new_york(self)
        self.assertEqual(work.eta_at("00:15", at("22:44")), at("00:15", "2026-12-01"))
        self.assertEqual(work.eta_at("1430", at("12:00")), at("14:30"))
        self.assertEqual(work.eta_at("11:30", at("12:00")), at("11:30"))  # a little late is still today
        self.assertEqual((work.eta_at("soon", at("12:00")), work.eta_at("25:00", at("12:00"))), ("", ""))
        evs = [{"at": at("22:44"), "kind": "note", "project": "p", "lane": "L", "eta": "00:15", "text": "eta"}]
        (p,) = work.build_projects(evs, [], {})
        self.assertEqual((p.lanes[0].eta, p.lanes[0].eta_at), ("00:15", at("00:15", "2026-12-01")))

    def test_an_eta_can_name_a_weekday_or_a_date_for_runs_past_a_day(self):
        new_york(self)
        # 2026-11-30 is a Monday
        self.assertEqual(work.eta_at("Thu 14:00", at("12:00")), at("14:00", "2026-12-03"))
        self.assertEqual(work.eta_at("mon 09:00", at("12:00")), at("09:00", "2026-12-07"))  # this Monday's has passed
        self.assertEqual(work.eta_at("MONDAY 11:30", at("12:00")), at("11:30"))
        self.assertEqual(work.eta_at("2026-12-05 08:15", at("12:00")), at("08:15", "2026-12-05"))
        self.assertEqual(work.eta_at("2026-12-05T0815", at("12:00")), at("08:15", "2026-12-05"))
        for bad in ("Xyz 14:00", "Satellite 10:00", "Thursdayish 14:00", "2026-13-05 08:15"):
            self.assertEqual(work.eta_at(bad, at("12:00")), "", bad)
        # across the spring change (2027-03-14): the ETA keeps its wall-clock time, in the new offset
        self.assertEqual(work.eta_at("2027-03-16 14:00", "2027-03-11T12:00:00-05:00"), "2027-03-16T14:00:00-04:00")
        self.assertEqual(work.eta_at("Tue 14:00", "2027-03-11T12:00:00-05:00"), "2027-03-16T14:00:00-04:00")

    def test_an_eta_up_to_an_hour_before_the_note_stays_on_its_day_across_midnight_and_a_week(self):
        new_york(self)
        self.assertEqual(work.eta_at("23:50", at("00:05", "2026-12-01")), at("23:50"))  # 15 min late
        self.assertEqual(
            work.eta_at("23:00", at("00:05", "2026-12-01")), at("23:00", "2026-12-01")
        )  # over an hour: tonight
        # 2026-11-30 is a Monday, 2026-12-02 a Wednesday
        self.assertEqual(work.eta_at("Tue 23:50", at("00:05", "2026-12-02")), at("23:50", "2026-12-01"))
        self.assertEqual(work.eta_at("Tue 22:00", at("00:05", "2026-12-02")), at("22:00", "2026-12-08"))
        self.assertEqual(work.eta_at("Mon 11:30", at("12:00")), at("11:30"))
        self.assertEqual(work.eta_at("Mon 10:30", at("12:00")), at("10:30", "2026-12-07"))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_page_reads_etas_both_ways_as_work_py_does(self):
        new_york(self)
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        cases = [
            ("23:50", at("00:05", "2026-12-01")),
            ("23:00", at("00:05", "2026-12-01")),
            ("00:15", at("22:44")),
            ("Tue 23:50", at("00:05", "2026-12-02")),
            ("Tue 22:00", at("00:05", "2026-12-02")),
            ("Mon 10:30", at("12:00")),
            ("thursday 14:00", at("12:00")),
        ]
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";console.log(JSON.stringify({json.dumps(cases)}.map(([e,f])=>window.Work.etaAt(e,Date.parse(f)))))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        want = [datetime.fromisoformat(work.eta_at(e, f)).timestamp() * 1000 for e, f in cases]
        self.assertEqual(got, want)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_portal_bar_links_the_current_section_to_its_page(self):
        js = (ROOT / "factory/status/site/shared/portal.js").read_text()
        script = (
            "global.window={};global.document={currentScript:{src:'https://h.invalid/status/shared/portal.js'}};"
            + js
            + ";const el={};window.Portal.bar(el,'work');console.log(JSON.stringify(el.innerHTML))"
        )
        html = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertIn('<a href="https://h.invalid/status/work/" aria-current="page">Projects</a>', html)
        self.assertIn('<a href="https://h.invalid/status/">Home</a>', html)
        self.assertNotIn('href="#"', html)
        self.assertIn('"/oauth2/sign_out?rd=%2Fstatus%2F" class="out">Sign out', html)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_pr_link_renders_only_a_positive_integer_and_escapes(self):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        esc = (ROOT / "factory/status/site/shared/portal.js").read_text().split("const esc = ", 1)[1].split(";\n", 1)[0]
        script = (
            f"global.window={{}};global.Portal={{esc:{esc},short:String,hm:String,ms:Date.parse,when:String,"
            "REPO:'https://h.invalid/o/r\"x',out:()=>''};"
            + js
            + ";console.log(JSON.stringify([7,'12','7\"><img src=x onerror=alert(1)>',0,-3,'1.5',null].map(window.Work.prLink)))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(
            got[:2],
            [
                '<a href="https://h.invalid/o/r&quot;x/pull/7">#7</a>',
                '<a href="https://h.invalid/o/r&quot;x/pull/12">#12</a>',
            ],
        )
        self.assertEqual(got[2:], ["", "", "", "", ""])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_page_places_an_eta_from_the_note_that_gave_it_when_the_data_has_no_eta_at(self):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        p = {
            "status": "running",
            "timeline": [
                {"at": at("00:31"), "kind": "worktree"},
                {"at": at("22:44"), "kind": "note", "lane": "L", "eta": "00:15"},
            ],
            "lanes": [{"id": "L", "status": "running", "eta": "00:15", "updated": at("22:50"), "prs": []}],
        }
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";const p={json.dumps(p)},svg=window.Work.chronology(p,Date.parse('{at('23:55')}'));"
            "console.log(JSON.stringify({svg,thu:new Date(window.Work.etaAt('thursday 14:00',Date.parse('2026-11-30T12:00:00-05:00'))).toISOString(),"
            "bad:window.Work.etaAt('Satellite 10:00',0)}))"
        )
        got = json.loads(
            subprocess.run(
                ["node", "-e", script],
                capture_output=True,
                text=True,
                check=True,
                env={**os.environ, "TZ": "America/New_York"},
            ).stdout
        )
        self.assertIn("ETA 00:15", got["svg"])
        self.assertIn(">2026-12-01<", got["svg"])  # the axis runs past midnight to the ETA
        self.assertNotIn("Chronology from 00:", got["svg"])  # not back at the run's first morning
        self.assertEqual(
            (got["thu"], got["bad"]), ("2026-12-03T19:00:00.000Z", None)
        )  # the page reads weekdays as work.py does

    def test_the_extracted_code_paths_hold_everything_the_build_imports(self):
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d).resolve()
            copy_tracked(build.CODE_PATHS, copy)
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"HART_REPO": str(ROOT)}
            done = subprocess.run(
                [sys.executable, str(copy / "factory/status/build.py"), "--help"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=copy,
                env=env,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            probe = (
                f"import sys; sys.path.insert(0, {str(copy / 'factory/status')!r}); import layout, work, lanes; "
                "print(lanes.__file__); print(lanes.orient_pages.__file__); print(lanes.events.__file__)"
            )
            done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60, env=env)
            want = ("factory/agent/lanes.py", "factory/repo/orient_pages.py", "factory/agent/events.py")
            self.assertEqual(done.stdout.split(), [str(copy / f) for f in want], done.stderr)

    def test_a_tree_extracted_without_hartlib_stops_work_with_the_reason(self):
        # why: work.py takes its root from hartlib; build.complete() extracts a tree again when hartlib is missing
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d).resolve()
            copy_tracked(OLD_CODE_PATHS, copy)
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"HART_REPO": str(ROOT)}
            probe = f"import sys; sys.path.insert(0, {str(copy / 'factory/status')!r}); import work"
            done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(done.returncode, 1, done.stderr)
            self.assertIn(f"no tools/hartlib/src above {copy / 'factory/status/work.py'}", done.stderr)

    def test_a_code_copy_takes_its_folders_from_the_copy_and_hartlib_from_hart_repo(self):
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d).resolve()
            copy_tracked(build.CODE_PATHS, copy)
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"HART_REPO": str(ROOT)}
            probe = (
                f"import sys; sys.path.insert(0, {str(copy / 'factory/status')!r}); import build, hartlib.root; "
                "print(build.CODE, build.work.CODE, build.REPO, hartlib.root.REPO_ROOT, build.git_cmd.__file__)"
            )
            done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(done.returncode, 0, done.stderr)
            want = [str(copy), str(copy), str(ROOT), str(ROOT), str(copy / "factory/agent/git_cmd.py")]
            self.assertEqual(done.stdout.split(), want)

    def test_a_cached_tree_missing_a_code_path_is_extracted_again(self):
        tar = io.BytesIO()
        with tarfile.open(fileobj=tar, mode="w") as tf:
            for rel in build.CODE_PATHS:
                tf.addfile(tarfile.TarInfo(f"{rel}/marker"), io.BytesIO(b""))
        fake_git = lambda *args, binary=False: {"rev-parse": "abc123\n", "archive": tar.getvalue()}[args[0]]
        with (
            tempfile.TemporaryDirectory() as d,
            unittest.mock.patch.object(build, "CODE_CACHE", Path(d)),
            unittest.mock.patch.object(build, "git", side_effect=fake_git) as git,
        ):
            stale = Path(d) / "abc123"
            for rel in OLD_CODE_PATHS:
                (stale / rel).mkdir(parents=True)
            self.assertEqual(build.main_code(), stale / "factory" / "status" / "build.py")
            self.assertTrue(build.complete(stale))
            build.main_code()
            self.assertEqual([c.args[0] for c in git.call_args_list].count("archive"), 1)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["abc123"])

    def test_the_build_runs_origin_mains_code_and_falls_back_to_its_own(self):
        tar = io.BytesIO()
        with tarfile.open(fileobj=tar, mode="w") as tf:
            body = b"# origin/main's build.py\n"
            info = tarfile.TarInfo("factory/status/build.py")
            info.size = len(body)
            tf.addfile(info, io.BytesIO(body))
        fake_git = lambda *args, binary=False: {"rev-parse": "abc123\n", "archive": tar.getvalue()}[args[0]]
        with (
            tempfile.TemporaryDirectory() as d,
            unittest.mock.patch.object(build, "CODE_CACHE", Path(d)),
            unittest.mock.patch.object(build, "fetch_if_due"),
            unittest.mock.patch.object(build, "git", side_effect=fake_git),
            unittest.mock.patch.object(
                build.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as rerun,
            unittest.mock.patch.object(build, "build", return_value=[]) as local,
        ):
            self.assertEqual(build.main([str(Path(d) / "out")]), 0)
            cmd = rerun.call_args.args[0]
            self.assertEqual(cmd[1], str(Path(d) / "abc123" / "factory" / "status" / "build.py"))
            self.assertEqual(cmd[-1], "--this-code")
            self.assertEqual(rerun.call_args.kwargs["env"]["HART_REPO"], str(build.REPO))
            self.assertEqual(Path(cmd[1]).read_bytes(), body)  # origin/main's copy, extracted
            local.assert_not_called()
            rerun.return_value = subprocess.CompletedProcess([], 1)
            build.main([str(Path(d) / "out")])
            self.assertEqual(
                local.call_args.args[2], False
            )  # main's code failed: this checkout's builds, without a second sample

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_timeline_cuts_idle_hours_out_of_its_axis(self):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + ";const h=3600e3,{X,segs,breaks}=window.Work.axis([0,0.5*h,6*h,6.5*h,30*h],28,972);"
            "console.log(JSON.stringify({n:segs.length,b:breaks.length,x:[0,0.5*h,6*h,6.5*h,30*h].map(t=>Math.round(X(t)))}))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((got["n"], got["b"]), (3, 2))  # three runs, the 5.5 h and 23.5 h gaps cut
        xs = got["x"]
        self.assertEqual(xs, sorted(xs))
        self.assertGreater(xs[1] - xs[0], 150)  # half an hour keeps real width on a 30-hour project

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_many_breaks_shrink_to_fit_and_name_the_real_gap(self):
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + ";const h=3600e3,ts=[...Array(40).keys()].map(i=>i*3*h).concat([0.1*h]).sort((a,b)=>a-b),"
            "{X,breaks,k}=window.Work.axis(ts,28,972),{breaks:b2}=window.Work.axis([10*h,(10+100/60)*h],28,972);"
            "console.log(JSON.stringify({k,x:ts.map(X),gap:(b2[0].b-b2[0].a)/60e3}))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertGreater(got["k"], 0)  # 40 runs still fit the 944 px axis
        self.assertEqual(got["x"], sorted(got["x"]))
        self.assertTrue(min(got["x"]) >= 28 and max(got["x"]) <= 972)
        self.assertAlmostEqual(got["gap"], 100)  # the break names the gap between the dots, not the padding

    def test_project_events_set_status_only_without_a_wiki_status(self):
        evs = [
            {"at": at("11:59"), "kind": "project", "project": "p", "status": "running", "text": "start"},
            {"at": at("13:00"), "kind": "project", "project": "p", "status": "done", "text": "end"},
        ]
        (p,) = work.build_projects(evs, [], {})
        self.assertEqual((p.status, p.ended), ("done", at("13:00")))
        (q,) = work.build_projects(evs, [], {"p": PAGE})
        self.assertEqual(q.status, "running")  # the page says active; the page wins

    def test_a_project_whose_page_moved_to_the_archive_is_done(self):
        evs = [{"at": at("11:59"), "kind": "project", "project": "p", "status": "running", "text": "start"}]
        archived = {"p": "# Mast sheets\n\nStatus: active\n"}
        (p,) = work.build_projects(evs, [], {}, archived)
        self.assertEqual(
            (p.title, p.status, p.page, p.ended), ("Mast sheets", "done", "archive/history/wiki/projects/p.md", "")
        )
        (q,) = work.build_projects(evs, [], {"p": PAGE}, archived)
        self.assertEqual((q.status, q.page), ("running", "wiki/projects/p.md"), "a page in wiki/projects/ wins")
        (r,) = work.build_projects(evs, [], {}, {"other": "# Other\n"})
        self.assertEqual((r.title, r.status), ("p", "running"), "with neither page the events decide")

    def test_wiki_pages_reads_the_named_folder_and_is_empty_when_git_fails(self):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            out = "archive/history/wiki/projects/p.md\n" if cmd[3] == "ls-tree" else "# P\n"
            return subprocess.CompletedProcess(cmd, 0, stdout=out)

        self.assertEqual(work.wiki_pages(run, work.ARCHIVED), {"p": "# P\n"})
        self.assertEqual(calls[0][-1], "archive/history/wiki/projects/")
        self.assertEqual(calls[1][-1], "origin/main:archive/history/wiki/projects/p.md")
        calls.clear()
        self.assertEqual(work.wiki_pages(run, work.ARCHIVED, only={"q"}), {})
        self.assertEqual(len(calls), 1, "only the named slugs are read: one ls-tree, no git show")

        def fails(cmd, **kw):
            raise subprocess.CalledProcessError(128, cmd, stderr="fatal: not a valid object name origin/main")

        self.assertEqual(work.wiki_pages(fails, work.ARCHIVED), {})

        def hangs(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 20)

        self.assertEqual(work.wiki_pages(hangs, work.ARCHIVED), {})

    def test_active_pages_show_without_events_and_unowned_events_stay_global(self):
        evs = [{"at": at("12:00"), "kind": "deploy", "host": "pi", "exit": 0, "text": "layout deploy"}]
        projects = work.build_projects(evs, [], {"a": PAGE, "b": "# B\n\nStatus: done\n"})
        self.assertEqual([(p.id, p.timeline) for p in projects], [("a", [])])

    def test_build_summarises_prs_deploys_and_samples(self):
        now = datetime(2026, 11, 30, 13, 0, tzinfo=TZ)
        evs = [
            {"at": at("12:00"), "kind": "deploy", "host": "pi+win", "exit": 0, "text": "layout"},
            {"at": at("12:05"), "kind": "deploy", "host": "website", "exit": 1, "text": "site"},
            {"at": at("12:59"), "kind": "sample", "mac_load1": 2.0, "mac_cpus": 8},
            {"at": at("10:00", "2026-11-29"), "kind": "sample", "mac_load1": 1.0, "mac_cpus": 8},
            {"at": at("12:30"), "kind": "ready", "exit": 0, "branch": "agent/claude/x"},
        ]
        prs = [
            pr(5, "x", "OPEN"),
            pr(6, "y", "MERGED", "2026-11-30T17:10:00Z"),
            pr(7, "z", "MERGED", "2026-11-01T17:10:00Z"),
        ]
        d = work.build(work.Logs(evs, prs, {}, []), now)
        self.assertEqual(d["schema"], work.SCHEMA)
        self.assertTrue(d["github"])
        self.assertEqual([p["number"] for p in d["open_prs"]], [5])
        self.assertEqual([m["number"] for m in d["merged"]], [6])  # #7 is older than the page's 14 days
        self.assertEqual(d["merged_today"], 1)
        self.assertEqual(
            (d["last_deploy"]["pi"]["exit"], d["last_deploy"]["win"]["exit"], d["last_deploy"]["website"]["exit"]),
            (0, 0, 1),
        )
        self.assertEqual(len(d["samples"]), 1)
        self.assertEqual([e["kind"] for e in d["events"]], ["deploy", "deploy"])  # samples and make ready runs stay out

    def test_github_not_read_is_said(self):
        self.assertFalse(work.build(work.Logs([], None, {}, []), datetime(2026, 11, 30, tzinfo=TZ))["github"])

    def test_hook_blocks_newest_first_since_a_time(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "blocks.jsonl"
            f.write_text(
                '{"at": "2026-11-29T10:00:00-05:00", "hook": "h", "rule": "old"}\nbad\n'
                '{"at": "2026-11-30T10:00:00-05:00", "hook": "h", "rule": "a"}\n'
                '{"at": "2026-11-30T11:00:00-05:00", "hook": "h", "rule": "b"}\n'
            )
            got = work.hook_blocks(f, since=datetime(2026, 11, 30, tzinfo=TZ))
        self.assertEqual([b["rule"] for b in got], ["b", "a"])


class MainCiTest(unittest.TestCase):
    def test_last_run_median_time_and_commits_today(self):
        runs = [
            {
                "conclusion": None,
                "status": "in_progress",
                "createdAt": "2026-11-30T19:20:00Z",
                "updatedAt": "2026-11-30T19:21:00Z",
                "headSha": "a" * 40,
                "url": "u1",
            },
            {
                "conclusion": "success",
                "status": "completed",
                "createdAt": "2026-11-30T19:00:00Z",
                "updatedAt": "2026-11-30T19:04:00Z",
                "headSha": "b" * 40,
                "url": "u2",
            },
            {
                "conclusion": "failure",
                "status": "completed",
                "createdAt": "2026-11-30T18:00:00Z",
                "updatedAt": "2026-11-30T18:10:00Z",
                "headSha": "c" * 40,
                "url": "u3",
            },
        ]

        def run(cmd, **kw):
            out = json.dumps(runs) if cmd[0] == "gh" else "12\n"
            return subprocess.CompletedProcess(cmd, 0, out, "")

        got = work.main_ci(run, datetime(2026, 11, 30, 15, 0, tzinfo=TZ))
        assert got is not None
        self.assertEqual(
            (got["status"], got["conclusion"], got["sha"], got["median_min"], got["commits_today"]),
            ("in_progress", None, "a" * 12, 10.0, 12),
        )

    def test_github_down_is_none(self):
        def run(cmd, **kw):
            raise subprocess.CalledProcessError(1, cmd)

        self.assertIsNone(work.main_ci(run))


class ProjectSamplesTest(unittest.TestCase):
    def test_samples_cover_the_projects_span_and_are_thinned(self):
        p = work.Project(
            "p",
            "P",
            "done",
            "wiki/projects/p.md",
            timeline=[{"at": at("12:00"), "kind": "note"}, {"at": at("13:00"), "kind": "note"}],
            ended=at("13:00"),
        )
        samples = [
            {"at": at(f"{11 + i // 60:02d}:{i % 60:02d}"), "kind": "sample"} for i in range(180)
        ]  # 11:00 to 13:59
        with unittest.mock.patch.object(work, "SAMPLES_SHOWN", 20):
            got = work.project_samples(p, samples, datetime(2026, 11, 30, 14, 0, tzinfo=TZ))
        self.assertLessEqual(len(got), 20)
        self.assertTrue(all(at("12:00") <= s["at"] <= at("13:00") for s in got))


class HistoryTest(unittest.TestCase):
    def test_a_saved_dashboard_becomes_a_project_and_times_past_midnight_move_to_the_next_day(self):
        with tempfile.TemporaryDirectory() as d:
            store = Path(d) / "w9"
            for sub, name, doc in (
                (
                    "lanes",
                    "w9-L1",
                    {
                        "lane": "Fix",
                        "status": "merged",
                        "stage": "merged #12",
                        "pr": 12,
                        "updated": "00:30",
                        "order": 1,
                    },
                ),
                ("events", "e1", {"at": "23:10", "text": "Merged #12 (fix): abc"}),
                ("events", "e2", {"at": "00:20", "text": "Site deployed 00:20"}),
                ("samples", "s1", {"at": "23:30", "mac_load1": 2.0, "mac_cpus": 8, "sessions": 1, "subagents": 2}),
            ):
                (store / sub).mkdir(parents=True, exist_ok=True)
                (store / sub / f"{name}.json").write_text(json.dumps(doc))
            scores = {
                "dashboards": [
                    {
                        "id": "w9",
                        "title": "Wave 9",
                        "start": "2026-11-27T22:00",
                        "store": "data/w9",
                        "link": "https://example.invalid/a",
                    },
                    {"id": "jfn", "title": "Build", "kind": "build", "start": "2026-11-02T13:50"},
                ]
            }
            (p,) = history.build(scores, Path(d))["projects"]
        self.assertEqual((p["id"], p["status"], p["copied"]), ("w9", "done", True))
        self.assertEqual([e["kind"] for e in p["timeline"]], ["merge", "deploy"])
        self.assertEqual(p["timeline"][0]["pr"], 12)
        self.assertTrue(p["timeline"][1]["at"].startswith("2026-11-28T00:20"))
        self.assertEqual((p["lanes"][0]["name"], p["lanes"][0]["prs"]), ("Fix", [12]))
        self.assertTrue(p["ended"].startswith("2026-11-28T00:30"))
        self.assertEqual(len(p["samples"]), 1)


class LayoutTest(unittest.TestCase):
    def test_the_two_lamps_are_found_in_the_panel_lamp_list(self):
        self.assertEqual(set(layout.sensor_names()), {"lcos"})

    def test_states_map_to_on_off_unknown_and_jmri_down_is_unknown(self):
        answers = {"M2S1567": 4, "IS:TRACK_POWER": 2}  # a second sensor checks the colon is kept in the URL
        urls = []

        def fetch(url):
            urls.append(url)
            return {"data": {"state": answers[url.rsplit("/", 1)[1]]}}

        names = {"lcos": "M2S1567", "power": "IS:TRACK_POWER"}
        self.assertEqual(layout.lamps("pi.invalid", names, fetch), {"lcos": "off", "power": "on"})
        self.assertTrue(urls[1].endswith("/json/sensor/IS:TRACK_POWER"))

        def down(url):
            raise OSError("no route")

        self.assertEqual(layout.lamps("pi.invalid", names, down), {"lcos": "unknown", "power": "unknown"})
        self.assertEqual(layout.lamps(None, names, fetch), {"lcos": "unknown"})

    def test_one_ssh_call_reads_bridge_broker_and_the_cs_ping(self):
        out = "bridge=active\nbroker=active\nlistening=2\nping=tok up 02.01.57.00.00.01 3\n"
        self.assertEqual(layout.parse(out, "tok"), {"bridge": "on", "mqtt": "on", "cs": "on"})
        out = "bridge=failed\nbroker=active\nlistening=0\nping=tok down 1\n"
        self.assertEqual(layout.parse(out, "tok"), {"bridge": "off", "mqtt": "off", "cs": "off"})
        out = "bridge=active\nbroker=inactive\nlistening=0\nping=busy\n"
        self.assertEqual(layout.parse(out, "tok"), {"bridge": "on", "mqtt": "off", "cs": "unknown"})
        # another command's answer in the shared channel is never taken for the ping
        self.assertEqual(layout.parse("ping=other up 02.01.57.00.00.01 3\n", "tok")["cs"], "unknown")

    def test_ssh_failure_is_unknown_and_the_script_carries_the_token(self):
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw.get("input", "")))
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            return subprocess.CompletedProcess(cmd, 255, "", "no route")

        self.assertEqual(
            layout.pi_checks(run, token="tok123"), {"bridge": "unknown", "mqtt": "unknown", "cs": "unknown"}
        )
        sent = calls[1][1]
        self.assertIn('TOKEN = "tok123"', sent)
        self.assertIn("systemctl is-active lcos-bridge", sent)

    def test_the_pi_pings_only_when_the_cached_answer_is_older_than_ten_minutes(self):
        sent = []

        def run(cmd, **kw):
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            sent.append(kw["input"])
            return subprocess.CompletedProcess(
                cmd, 0, "bridge=active\nbroker=active\nlistening=1\nnow=5000\ncache=up 4800\n", ""
            )

        self.assertEqual(layout.pi_checks(run, token="tok1")["cs"], "on")
        self.assertIn("-lt 600 ]; then exit 0", sent[0])
        self.assertLess(sent[0].index("-lt 600 ]; then exit 0"), sent[0].index("jmri_cmd.py.tmp"))
        self.assertEqual(layout.MAX_AGE, 1200)

    def test_a_stale_or_missing_cached_answer_is_unknown(self):
        out = "bridge=active\nbroker=active\nlistening=1\nnow=%s\ncache=%s\n"
        self.assertEqual(layout.parse(out % (9000, "up 4000"), "tok")["cs"], "unknown")
        self.assertEqual(layout.parse(out % (9000, ""), "tok")["cs"], "unknown")
        self.assertEqual(layout.parse(out % (4100, "down 4000"), "tok")["cs"], "off")

    def test_lights_come_in_the_owners_order(self):
        def run(cmd, **kw):
            out = (
                "pi@x\n"
                if cmd[0] == "bash"
                else "bridge=active\nbroker=active\nlistening=1\nping=%s down 1\n"
                % kw["input"].split('TOKEN = "')[1].split('"')[0]
            )
            return subprocess.CompletedProcess(cmd, 0, out, "")

        got = layout.build({"hosts": {"pi": "pi.invalid"}}, "t", fetch=lambda u: {"data": {"state": 4}}, run=run)
        self.assertEqual(list(got["lamps"].items()), [("mqtt", "on"), ("bridge", "on"), ("lcos", "off"), ("cs", "off")])


class PagesTest(unittest.TestCase):
    """The page source is public: it names no house network, ISP or LAN address (those come with the data)."""

    def test_no_private_network_details_in_the_page_source(self):
        site = ROOT / "factory" / "status"
        text = "\n".join(
            p.read_text(encoding="utf-8")
            for p in site.rglob("*")
            if p.suffix in (".html", ".js", ".css", ".json", ".py")
        )
        for word in ("Easte", "Fios", "Verizon", "10.0.0.", "192.168."):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
