from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import proposed  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402
import work_state  # noqa: E402

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
SESSION = "session_0162gHsPvsx8RN8ajyczyWgM"


def at(hours_ago: float) -> str:
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr(number: int, topic: str = "tab-reset", state: str = "OPEN", idle: float = 1, opened: float = 2, **kw):
    body = f"Lane: U-{number} of unowned\n\nWork.\n\nProposed: {topic}\n\nhttps://claude.ai/code/{SESSION}"
    return {
        "number": number,
        "state": state,
        "body": body,
        "headRefName": f"agent/claude/{topic}",
        "updatedAt": at(idle),
        "createdAt": at(opened),
        "mergedAt": at(idle) if state == "MERGED" else "",
        **kw,
    }


def never(_session: str, _since: datetime) -> bool:
    return False


class Grouping(unittest.TestCase):
    def test_prs_with_one_topic_group_under_it(self) -> None:
        found = proposed.topics([pr(1), pr(2), pr(3, "other")], {}, NOW, never)
        self.assertEqual(
            [(t.label(), t.open) for t in found], [("proposed: other", [3]), ("proposed: tab-reset", [1, 2])]
        )
        lines = proposed.orient_lines(found)
        self.assertIn("  proposed: tab-reset: #1, #2", lines)

    def test_the_portal_lane_shows_the_label(self) -> None:
        ln = SimpleNamespace(prs=[1], what="Tab reset")
        project = SimpleNamespace(id=unowned.ID, wave="", lanes=[ln])
        unowned.label_proposed([project], proposed.by_pr(proposed.topics([pr(1)], {}, NOW, never)))
        self.assertEqual(ln.what, "proposed: tab-reset · Tab reset")


class Portal(unittest.TestCase):
    def build(self, prs: list, pages: dict) -> dict:
        return work.build(work.Logs([], prs, pages, []), NOW, name_check=lambda _t: None)

    def test_an_unowned_pr_shows_its_proposed_topic(self) -> None:
        data = self.build([{**pr(4), "title": "Tab reset", "url": "u", "closedAt": None}], {})
        lanes = [ln for p in data["projects"] if p.get("wave") == unowned.ID for ln in p["lanes"]]
        self.assertEqual([ln["what"] for ln in lanes], ["proposed: tab-reset · Tab reset"])
        self.assertEqual([(t["topic"], t["state"]) for t in data["proposed"]], [("tab-reset", "proposed")])

    def test_an_adopted_pr_is_a_lane_of_the_page(self) -> None:
        pages = {"tab-reset": "# Tab reset\n\nStatus: active\n"}
        data = self.build([{**pr(4), "title": "Tab reset", "url": "u", "closedAt": None}], pages)
        self.assertEqual(data["unowned"], [])
        owned = {p["id"]: [n for ln in p["lanes"] for n in ln["prs"]] for p in data["projects"]}
        self.assertEqual(owned.get("tab-reset"), [4])


class Adoption(unittest.TestCase):
    def test_a_page_with_the_topic_name_adopts_its_prs(self) -> None:
        got = proposed.adopt([pr(5)], {"tab-reset": "# Tab reset"}, work_state.pr_lane)
        self.assertEqual(work_state.pr_lane(got[0]), ("tab-reset", "U-5"))
        self.assertEqual(proposed.topics([pr(5)], {"tab-reset": ""}, NOW, never)[0].state, "project")

    def test_a_page_claiming_the_topic_adopts_its_prs(self) -> None:
        pages = {"session-tabs": "# Session tabs\n\nProposed as: tab-reset\n"}
        got = proposed.adopt([pr(6)], pages, work_state.pr_lane)
        self.assertEqual(work_state.pr_lane(got[0]), ("session-tabs", "U-6"))

    def test_no_page_leaves_the_pr_unowned(self) -> None:
        got = proposed.adopt([pr(7)], {"other": ""}, work_state.pr_lane)
        self.assertEqual(work_state.pr_lane(got[0]), ("unowned", "U-7"))

    def test_a_pr_of_another_project_is_not_moved(self) -> None:
        moved = {**pr(8), "body": "Lane F1 of wiki/projects/x.md\n\nProposed: tab-reset"}
        self.assertEqual(proposed.adopt([moved], {"tab-reset": ""}, work_state.pr_lane), [moved])


class Closing(unittest.TestCase):
    def test_all_merged_or_closed_is_a_closed_one_off(self) -> None:
        found = proposed.topics([pr(1, state="MERGED"), pr(2, state="CLOSED")], {}, NOW, never)
        self.assertEqual(found[0].state, "one-off")
        self.assertEqual(proposed.orient_lines(found), [])
        self.assertEqual(proposed.by_pr(found), {})

    def test_one_open_pr_keeps_it_proposed(self) -> None:
        found = proposed.topics([pr(1, state="MERGED"), pr(2)], {}, NOW, never)
        self.assertEqual(found[0].label(), "proposed: tab-reset")


if __name__ == "__main__":
    unittest.main()
