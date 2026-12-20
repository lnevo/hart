import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import history  # noqa: E402
import layout  # noqa: E402
import work  # noqa: E402
from test_status_portal import ROOT, TZ, at  # noqa: E402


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

    def test_one_ssh_call_reads_bridge_broker_and_the_cs_cache(self):
        out = "bridge=active\nbroker=active\nlistening=2\nnow=5000\ncache=up 4900\n"
        self.assertEqual(layout.parse(out), {"bridge": "on", "mqtt": "on", "cs": "on"})
        out = "bridge=failed\nbroker=active\nlistening=0\nnow=5000\ncache=down 4900\n"
        self.assertEqual(layout.parse(out), {"bridge": "off", "mqtt": "off", "cs": "off"})
        out = "bridge=active\nbroker=inactive\nlistening=0\nnow=5000\ncache=no-lcc 4900\n"
        self.assertEqual(layout.parse(out), {"bridge": "on", "mqtt": "off", "cs": "unknown"})

    def test_ssh_failure_is_unknown_and_the_script_only_reads(self):
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw.get("input", "")))
            if cmd[0] == "bash":
                return subprocess.CompletedProcess(cmd, 0, "pi@pi.invalid\n", "")
            return subprocess.CompletedProcess(cmd, 255, "", "no route")

        self.assertEqual(layout.pi_checks(run), {"bridge": "unknown", "mqtt": "unknown", "cs": "unknown"})
        sent = calls[1][1]
        self.assertIn("systemctl is-active lcos-bridge", sent)
        self.assertIn("cat /tmp/hart_cs_status", sent)
        for word in ("jmri_cmd", ">", "mv ", "rm ", "mosquitto_pub"):
            self.assertNotIn(word, sent.replace("2>/dev/null", ""))

    def test_lights_come_in_the_owners_order(self):
        def run(cmd, **kw):
            out = "pi@x\n" if cmd[0] == "bash" else "bridge=active\nbroker=active\nlistening=1\nnow=10\ncache=down 9\n"
            return subprocess.CompletedProcess(cmd, 0, out, "")

        got = layout.build({"hosts": {"pi": "pi.invalid"}}, "t", fetch=lambda u: {"data": {"state": 4}}, run=run)
        self.assertEqual(list(got["lamps"].items()), [("mqtt", "on"), ("bridge", "on"), ("lcos", "off"), ("cs", "off")])


class PagesTest(unittest.TestCase):
    # why: The page source is public: it names no house network, ISP or LAN address (those come with the data).

    def test_no_private_network_details_in_the_page_source(self):
        site = ROOT / "factory" / "status"
        text = "\n".join(
            p.read_text(encoding="utf-8")
            for p in site.rglob("*")
            if p.suffix in (".html", ".js", ".css", ".json", ".py")
        )
        for word in ("Easte", "Fios", "Verizon", "10.0.0.", "192.168."):
            self.assertNotIn(word, text)
