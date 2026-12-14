from __future__ import annotations

import json
import subprocess
import sys
import tempfile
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
import ready_lane as RL  # noqa: E402
import ready_text as RT  # noqa: E402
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


class FakeGh:
    def __init__(self, prs: list) -> None:
        self.out = json.dumps(prs)

    def __call__(self, args):
        return subprocess.CompletedProcess(list(args), 0, self.out, "")


class ProposedLine(unittest.TestCase):
    def test_a_new_unowned_pr_gets_its_branch_topic(self) -> None:
        got = RL.scope_gate(RL.Scope("Work.", "", (), "", "agent/claude/tab-reset"), FakeGh([]), False, print, NOW)
        self.assertEqual(proposed.topic_in(got), "tab-reset")

    def test_a_harness_branch_proposes_nothing(self) -> None:
        for branch in ("agent/claude/wf_5d0fe4d8-7a1-1", "agent/claude/agent-a25e17dde9722835a", "main"):
            self.assertEqual(proposed.line_for(branch), "", branch)

    def test_a_project_pr_gets_no_proposed_line(self) -> None:
        body = "Lane F1 of wiki/projects/x.md\n\nWork."
        got = RL.scope_gate(RL.Scope(body, "", (), "", "agent/claude/tab-reset"), FakeGh([]), False, print, NOW)
        self.assertEqual(got, body)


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
        self.assertEqual(data["unowned"], [4])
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


class Stale(unittest.TestCase):
    def test_48_hours_idle_is_stale(self) -> None:
        found = proposed.topics([pr(1, idle=49, opened=50)], {}, NOW, never)
        self.assertEqual(found[0].label(), "stale proposed: tab-reset")
        self.assertIn("#1 idle 48 h", proposed.orient_lines(found)[1])

    def test_one_fresh_pr_keeps_the_topic_fresh(self) -> None:
        found = proposed.topics([pr(1, idle=49, opened=50), pr(2)], {}, NOW, never)
        self.assertEqual(found[0].state, "proposed")

    def test_a_cleared_session_is_stale(self) -> None:
        found = proposed.topics([pr(1)], {}, NOW, lambda s, since: s == SESSION and since == NOW - timedelta(hours=2))
        self.assertEqual(found[0].label(), "stale proposed: tab-reset")
        self.assertIn("session cleared", proposed.orient_lines(found)[1])

    def test_cleared_since_reads_the_registry_and_the_derived_from_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sessions, transcripts = Path(tmp) / "sessions", Path(tmp) / "projects" / "-repo"
            sessions.mkdir()
            transcripts.mkdir(parents=True)
            entry = {"pid": 1, "sessionId": "new-id", "bridgeSessionId": SESSION}
            (sessions / "1.json").write_text(json.dumps(entry), encoding="utf-8")
            record = {"type": "derived-from", "sessionId": "new-id", "sessions": [{"id": "old-id", "via": "clear"}]}
            (transcripts / "new-id.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
            base = transcripts.parent
            before = datetime.now(timezone.utc) - timedelta(hours=1)
            self.assertTrue(proposed.cleared_since(SESSION, before, sessions, base))
            self.assertFalse(proposed.cleared_since(SESSION, before + timedelta(hours=2), sessions, base))
            self.assertFalse(proposed.cleared_since("session_other", before, sessions, base))
            (transcripts / "new-id.jsonl").write_text("{}\n", encoding="utf-8")  # why: never cleared
            self.assertFalse(proposed.cleared_since(SESSION, before, sessions, base))


class ProjectQuestion(unittest.TestCase):
    def test_the_second_unowned_pr_asks_about_the_topic(self) -> None:
        other = {"number": 9, "state": "OPEN", "body": f"Lane: U-9 of unowned\n\n{SESSION}", "headRefName": "x"}
        scope = RL.Scope("Work.", "", (), SESSION, "agent/claude/tab-reset")
        with self.assertRaises(RT.ReadyError) as caught:
            RL.scope_gate(scope, FakeGh([other]), False, print, NOW)
        text = str(caught.exception)
        self.assertIn("Are we working on tab-reset as a project?", text)
        self.assertIn("make takeover PROJECT=tab-reset", text)
        self.assertIn("ONEOFF=1", text)
        self.assertIn("#9", text)

    def test_a_branch_with_no_topic_keeps_the_plain_refusal(self) -> None:
        other = {"number": 9, "state": "OPEN", "body": f"Lane: U-9 of unowned\n\n{SESSION}", "headRefName": "x"}
        scope = RL.Scope("Work.", "", (), SESSION, "agent/claude/wf_5d0fe4d8-7a1-1")
        with self.assertRaises(RT.ReadyError) as caught:
            RL.scope_gate(scope, FakeGh([other]), False, print, NOW)
        self.assertIn(RL.SCOPE_REFUSAL, str(caught.exception))

    def test_oneoff_still_ships_with_the_proposed_line(self) -> None:
        other = {"number": 9, "state": "OPEN", "body": f"Lane: U-9 of unowned\n\n{SESSION}", "headRefName": "x"}
        scope = RL.Scope("Work.", "", (), SESSION, "agent/claude/tab-reset")
        got = RL.scope_gate(scope, FakeGh([other]), True, print, NOW)
        self.assertIn("Proposed: tab-reset", got)
        self.assertIn(RL.ONEOFF_LINE, got)

    def test_a_proposed_pr_still_counts_toward_the_refusal(self) -> None:
        other = pr(9)  # why: a body carrying a Proposed line stays an Unowned PR of this session
        scope = RL.Scope("Work.", "", (), SESSION, "agent/claude/tab-reset")
        with self.assertRaises(RT.ReadyError):
            RL.scope_gate(scope, FakeGh([other]), False, print, NOW)


if __name__ == "__main__":
    unittest.main()
