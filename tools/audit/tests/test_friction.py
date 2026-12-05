"""tools/agent/friction.py: per-day counts of hook blocks, land ends and turn-limit stops, from fixture logs."""

from __future__ import annotations

import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import friction  # noqa: E402

DAY1, DAY2 = datetime.date(2026, 11, 26), datetime.date(2026, 11, 27)


def noon(day: datetime.date) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(12)).astimezone()


def notification(task: str, agent: str, limit: int = 80) -> str:
    return (
        f"<task-notification>\n<task-id>{task}</task-id>\n<status>completed</status>\n"
        f'<summary>Agent "{agent}" stopped at its {limit}-turn limit (partial result; SendMessage to task-id '
        "to continue)</summary>\n</task-notification>"
    )


def enqueue(task: str, agent: str, when: datetime.datetime) -> str:
    stamp = when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return json.dumps(
        {"type": "queue-operation", "operation": "enqueue", "timestamp": stamp, "content": notification(task, agent)}
    )


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.blocks = self.root / "blocks.jsonl"
        self.land = self.root / "land"
        self.transcripts = self.root / "projects"
        self.land.mkdir()
        (self.transcripts / "s1" / "subagents").mkdir(parents=True)
        self.blocks.write_text(
            "\n".join(
                [
                    json.dumps(
                        {"at": noon(DAY1).isoformat(), "hook": "main_guard", "rule": "push to main", "session": "a"}
                    ),
                    json.dumps(
                        {"at": noon(DAY1).isoformat(), "hook": "main_guard", "rule": "push to main", "session": "b"}
                    ),
                    json.dumps({"at": noon(DAY2).isoformat(), "hook": "subagent_guard", "rule": "blocked scp"}),
                    "not json",
                    json.dumps({"at": "2026-11-27T10:00:00", "hook": "edit_guard", "rule": "r"}),  # no offset
                    json.dumps({"at": noon(DAY2).isoformat(), "hook": "edit_guard", "rule": 5}),  # rule not text
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        for name, code, day in (
            ("1-t1", 0, DAY1),
            ("2-t2", 1, DAY1),
            ("3-t3", 4, DAY2),
            ("4-t4", 5, DAY2),
            ("5-t5", 0, DAY2),
        ):
            (self.land / f"{name}.result").write_text(
                json.dumps({"ticket": 1, "code": code, "at": noon(day).timestamp()}), encoding="utf-8"
            )
        (self.land / "6-t6.result").write_text('{"code": "x", "at": 1}', encoding="utf-8")
        stop = enqueue("t1", "L1 lane", noon(DAY1))
        parent = [
            stop,
            enqueue("t1", "L1 lane", noon(DAY2)),
            enqueue("t2", "L2 lane", noon(DAY2)),
            json.dumps({"type": "user", "content": notification("t9", "copy in a message")}),
            '{"broken": "-turn limit (partial',
        ]
        (self.transcripts / "s1.jsonl").write_text("\n".join(parent) + "\n", encoding="utf-8")
        (self.transcripts / "s1" / "subagents" / "agent-x.jsonl").write_text(stop + "\n", encoding="utf-8")

    def run_main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = friction.main(
                ["--blocks", str(self.blocks), "--land", str(self.land), "--transcripts", str(self.transcripts), *args]
            )
        return code, out.getvalue(), err.getvalue()


class Counts(Fixture):
    def test_json_counts_per_day(self) -> None:
        code, out, _err = self.run_main("--since", DAY1.isoformat(), "--json")
        self.assertEqual(code, 0)
        got = json.loads(out)
        one, two = got["days"][DAY1.isoformat()], got["days"][DAY2.isoformat()]
        self.assertEqual((one["blocks"], one["lands"], one["refused"], one["turn_limits"]), (2, 2, 1, 1))
        self.assertEqual(one["blocks_by_rule"], {"main_guard: push to main": 2})
        self.assertEqual(
            (two["blocks"], two["lands"], two["main_red"], two["unwatched"], two["turn_limits"]), (1, 3, 1, 1, 2)
        )
        self.assertEqual(two["stopped_agents"], ["L1 lane (80 turns)", "L2 lane (80 turns)"])
        self.assertEqual(got["unreadable"], {"blocks": 3, "lands": 1, "turn_limits": 1})
        self.assertIn("hand-resolved merge conflicts", got["not_counted"])
        self.assertEqual(got["sources"]["lands"], str(self.land))

    def test_every_day_from_since_has_a_row(self) -> None:
        events = [friction.Event(DAY1.isoformat(), "block", "x")]
        days = friction.tally(events, DAY1 - datetime.timedelta(days=1), DAY2)
        self.assertEqual(list(days), ["2026-11-25", "2026-11-26", "2026-11-27"])
        self.assertEqual(days["2026-11-25"]["blocks"], 0)

    def test_since_leaves_out_earlier_days(self) -> None:
        _code, out, _err = self.run_main("--since", DAY2.isoformat(), "--json")
        self.assertEqual(list(json.loads(out)["days"])[0], DAY2.isoformat())

    def test_table(self) -> None:
        code, out, _err = self.run_main("--since", DAY1.isoformat())
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(
            lines[0].split(), ["day", "blocks", "lands", "refused", "main", "red", "unwatched", "turn", "limits"]
        )
        self.assertEqual(lines[1].split(), [DAY1.isoformat(), "2", "2", "1", "0", "0", "1"])
        self.assertIn(f"{DAY1.isoformat()} block    2  main_guard: push to main", lines)
        self.assertNotIn("L1 lane", out)
        self.assertIn("unreadable lines in blocks: 3", lines)
        _code, out, _err = self.run_main("--since", DAY1.isoformat(), "--agents")
        self.assertIn(f"{DAY2.isoformat()} turn limit  L2 lane (80 turns)", out.splitlines())

    def test_transcript_folders_take_the_checkout_and_its_worktrees(self) -> None:
        for name in ("-Users-x-hart", "-Users-x-hart--claude-worktrees-a1", "-Users-x-hart-external-other"):
            (self.root / name).mkdir()
        got = friction.transcript_folders(self.root, Path("/Users/x/hart"))
        self.assertEqual([p.name for p in got], ["-Users-x-hart", "-Users-x-hart--claude-worktrees-a1"])
        self.assertEqual(friction.main_checkout(Path("/Users/x/hart/.claude/worktrees/a1")), Path("/Users/x/hart"))
        self.assertEqual(friction.main_checkout(Path("/Users/x/hart")), Path("/Users/x/hart"))

    def test_old_transcripts_are_not_read(self) -> None:
        for path in self.transcripts.rglob("*.jsonl"):
            os.utime(path, (noon(DAY1).timestamp(),) * 2)
        source = friction.read_turn_limits([self.transcripts], DAY2)
        self.assertEqual(source.events, [])


class Errors(Fixture):
    def test_a_bad_since_exits_2(self) -> None:
        code, _out, err = self.run_main("--since", "yesterday")
        self.assertEqual(code, 2)
        self.assertIn("--since takes YYYY-MM-DD", err)

    def test_a_since_after_today_is_refused(self) -> None:
        with self.assertRaises(friction.FrictionError):
            friction.since_day("2026-12-01", DAY2)

    def test_a_transcript_that_cannot_be_opened_counts_as_unreadable(self) -> None:
        (self.transcripts / "dir.jsonl").mkdir()
        source = friction.read_turn_limits([self.transcripts], DAY1)
        self.assertEqual(source.unreadable, 2)  # the folder named .jsonl and the broken line
        self.assertEqual(len(source.events), 4)

    def test_a_missing_land_folder_exits_2(self) -> None:
        self.land = self.root / "gone"
        code, _out, err = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("no land folder", err)

    def test_a_missing_block_log_counts_none(self) -> None:
        self.assertEqual(friction.read_blocks(self.root / "none.jsonl"), friction.Source([], 0))

    def test_a_z_time_reads_as_utc(self) -> None:
        when = datetime.datetime(2026, 11, 27, 12, tzinfo=datetime.timezone.utc)
        self.assertEqual(friction.local_day("2026-11-27T12:00:00.000Z"), when.astimezone().date().isoformat())

    def test_a_missing_transcript_folder_is_refused(self) -> None:
        with self.assertRaises(friction.FrictionError):
            friction.read_turn_limits([self.transcripts, self.root / "gone"], DAY1)

    def test_a_time_with_no_offset_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            friction.local_day("2026-11-27T10:00:00")


if __name__ == "__main__":
    unittest.main()
