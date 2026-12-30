import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import summary  # noqa: E402
import work_model  # noqa: E402


def line(*states):
    lanes = [{"id": f"P-L{i}", "status": s, "prs": []} for i, s in enumerate(states)]
    return summary.project_line({"id": "p", "title": "P", "page": "p", "lanes": lanes}, {}, "2026-12-12")


class ProjectStatusTest(unittest.TestCase):
    def test_counts_finished_over_total(self):
        got = line("merged", "done", "running", "review")
        self.assertEqual((got["finished"], got["total"], got["status_text"]), (2, 4, "2/4"))

    def test_closed_lanes_are_left_out(self):
        got = line("merged", "closed", "running")
        self.assertEqual((got["finished"], got["total"], got["status_text"]), (1, 2, "1/2"))

    def test_all_finished_is_done_closing_out(self):
        self.assertEqual(line("merged", "done", "closed")["status_text"], "Done - closing out")

    def test_blocked_lane_adds_the_waiting_marker(self):
        self.assertEqual(line("merged", "blocked", "running")["status_text"], "1/3 · waiting")

    def test_no_lanes_is_empty(self):
        got = line()
        self.assertEqual((got["finished"], got["total"], got["status_text"]), (0, 0, ""))
        self.assertEqual(line("closed")["status_text"], "")

    def test_unstarted_page_rows_count_in_the_total(self):
        lanes = [{"id": "P-L1", "status": "merged", "prs": []}]
        got = summary.project_line({"id": "p", "title": "P", "page": "p", "lanes": lanes, "unstarted": 2}, {}, "d")
        self.assertEqual((got["finished"], got["total"], got["status_text"]), (1, 3, "1/3"))


class LaneCountsTest(unittest.TestCase):
    def counts(self, status):
        lanes = [{"id": "A", "status": "merged"}, {"id": "B", "status": "done"}]
        return summary.lane_counts({"status": status, "lanes": lanes, "unstarted": 5, "page_done": 1})

    def test_a_done_project_counts_only_its_lanes(self):
        self.assertEqual(self.counts("done"), (2, 2))

    def test_any_other_project_keeps_counting_its_page_rows(self):
        for status in ("running", "parked", "paused", "decided"):
            self.assertEqual(self.counts(status), (3, 7), status)


class MergedTodayTest(unittest.TestCase):
    def test_lanes_are_counted_once_whatever_their_prs(self):
        lanes = [
            {"id": "A", "status": "merged", "prs": [1, 2]},
            {"id": "B", "status": "review", "prs": [3]},
            {"id": "C", "status": "done", "prs": [4]},
        ]
        at = {1: "2026-12-12T09:00", 2: "2026-12-12T10:00", 3: "2026-12-12T10:00", 4: "2026-12-11T10:00"}
        self.assertEqual(summary.merged_today_lanes({"lanes": lanes}, at, "2026-12-12"), ["A"])


class UnstartedRowsTest(unittest.TestCase):
    PAGE = (
        "# P\n\nStatus: running\n\n| Lane | What | Who |\n|---|---|---|\n"
        "| P-1 | First. | x |\n| P-2 | Second. | x |\n| P-3 | Third. | x |\n"
    )

    def finish(self):
        import work_projects
        from datetime import datetime, timezone

        b = work_projects.ProjectBuilder([], [], {"p": self.PAGE}, {}, [])
        p = b.project("p")
        p.lanes.append(work_model.Lane(id="P-1", status="merged"))
        p.lanes.append(work_model.Lane(id="P-2b-docs", status="running"))
        return b.finish({}, datetime(2026, 12, 12, tzinfo=timezone.utc))[0]

    def test_rows_without_a_lane_are_counted(self):
        self.assertEqual(self.finish().unstarted, 1)


class PageRowStatesTest(unittest.TestCase):
    HEAD = "# P\n\nStatus: running\n\n| Lane | Work | State |\n|---|---|---|\n"

    def build(self, rows, lanes):
        import work_projects
        from datetime import datetime, timezone

        b = work_projects.ProjectBuilder([], [], {"p": self.HEAD + rows}, {}, [])
        p = b.project("p")
        p.lanes.extend(work_model.Lane(id=i, status=s) for i, s in lanes)
        got = b.finish({}, datetime(2026, 12, 12, tzinfo=timezone.utc))[0]
        d = {
            "id": "p",
            "title": "P",
            "page": "p",
            "lanes": [{"id": ln.id, "status": ln.status, "prs": []} for ln in got.lanes],
        }
        d.update(unstarted=got.unstarted, page_done=got.page_done)
        return summary.project_line(d, {}, "d")

    ROWS = "| A1 | One. | Done |\n| A2 | Two. | Moved to X |\n| A3-A5 | Range. | |\n| A6 | Six. | Later |\n| A7 | Seven. | Merged |\n"

    def test_done_moved_range_later(self):
        got = self.build(self.ROWS, [("A7", "merged")])
        # why: A1 finished (no PR), A7 merged; A2 left out; A3-A5 skipped; A6 unstarted
        self.assertEqual((got["finished"], got["total"]), (2, 3))

    def test_only_moved_open_is_done_closing_out(self):
        rows = "| A1 | One. | Done |\n| A2 | Two. | Moved |\n"
        self.assertEqual(self.build(rows, [])["status_text"], "Done - closing out")

    def test_lanes_under_a_row_id_prefix_do_not_add_the_row(self):
        rows = "| S1 | Split. | |\n| T2\u2013T6 | Trim. | |\n"
        got = self.build(rows, [("S1-Fa", "merged"), ("S1-Fb", "merged"), ("T2", "merged")])
        self.assertEqual((got["finished"], got["total"], got["status_text"]), (3, 3, "Done - closing out"))


if __name__ == "__main__":
    unittest.main()
