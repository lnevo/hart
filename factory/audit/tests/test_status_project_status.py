import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import summary  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
