"""factory/agent/friction.py: per-day counts of hook blocks, land ends and turn-limit stops, from fixture logs."""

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

hartlib.root.use("factory/agent")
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
    stamp = when.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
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
        self.assertEqual(got["unreadable"], {"blocks": 3, "lands": 1, "turn_limits": 1, "block_sorting": 0})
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
        when = datetime.datetime(2026, 11, 27, 12, tzinfo=datetime.UTC)
        self.assertEqual(friction.local_day("2026-11-27T12:00:00.000Z"), when.astimezone().date().isoformat())

    def test_a_missing_transcript_folder_is_refused(self) -> None:
        with self.assertRaises(friction.FrictionError):
            friction.read_turn_limits([self.transcripts, self.root / "gone"], DAY1)

    def test_a_time_with_no_offset_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            friction.local_day("2026-11-27T10:00:00")


SESSION = "0b1c2d3e-0000-4000-8000-000000000001"
START = datetime.datetime(2026, 11, 26, 17, tzinfo=datetime.UTC)
REFUSAL = "PreToolUse:Bash hook error: [command hook 4]: BLOCKED [{rule}] x\nDo instead: y"
STASH = "git stash"


def use(n: int, tool: str, given: dict[str, str], seconds: int) -> str:
    stamp = (START + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    part = {"type": "tool_use", "id": f"t{n}", "name": tool, "input": given}
    return json.dumps({"type": "assistant", "timestamp": stamp, "sessionId": SESSION, "message": {"content": [part]}})


def result(n: int, rule: str | None = None) -> str:
    part: dict[str, object] = {"type": "tool_result", "tool_use_id": f"t{n}"}
    part |= {"content": REFUSAL.format(rule=rule), "is_error": True} if rule else {"content": "ok"}
    return json.dumps({"type": "user", "message": {"content": [part]}})


def bash(n: int, command: str, seconds: int, rule: str | None = None) -> list[str]:
    return [use(n, "Bash", {"command": command}, seconds), result(n, rule)]


class SortBlocks(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def kinds(self, *lines: list[str]) -> list[str]:
        path = self.folder / "agent.jsonl"
        path.write_text("\n".join(line for group in lines for line in group) + "\n", encoding="utf-8")
        return [s.kind for s in friction.sort_calls(friction.read_calls(path))]

    def two_blocks(self) -> None:
        self.kinds(
            bash(1, STASH, 0, "git-write"), bash(2, "R=/r; $R a", 3, "expansion-program"), bash(3, " R=/r; $R a ", 4)
        )

    def test_the_identical_command_allowed_on_retry_is_false(self) -> None:
        cmd = "R=/v/bin/ruff; $R check a.py && cd x"
        got = self.kinds(bash(1, cmd, 0, "expansion-program"), bash(2, "ls", 5), bash(3, cmd, 9))
        self.assertEqual(got, ["false"])

    def test_the_same_work_reworded_obeyed_the_block_so_it_is_real(self) -> None:
        got = self.kinds(
            bash(1, "R=/v/bin/ruff; $R check a.py && cd x", 0, "expansion-program"),
            bash(2, "ls", 5),
            bash(3, "/v/bin/ruff check a.py", 9),
        )
        self.assertEqual(got, ["real"])

    def test_a_part_that_never_ran_later_is_real(self) -> None:
        got = self.kinds(bash(1, f"{STASH} && ls b", 0, "git-write"), bash(2, "ls b", 5))
        self.assertEqual(got, ["real"])

    def test_a_later_command_with_a_word_more_is_other_work(self) -> None:
        got = self.kinds(
            bash(1, "git fetch -q --prune origin main:main", 0, "git-fetch-form"),
            bash(2, "git fetch -q --prune origin main", 5),
        )
        self.assertEqual(got, ["real"])
        got = self.kinds(bash(1, "git checkout -- a.py", 0, "git-write"), bash(2, "git checkout -- a.py b.py", 5))
        self.assertEqual(got, ["real"])

    def test_the_window_is_the_next_calls_blocked_ones_included(self) -> None:
        retries = [bash(n, "x=$(ls); wc a", n, "r") for n in range(2, friction.FOLLOW_CALLS + 2)]
        got = self.kinds(bash(1, "x=$(ls); wc a", 0, "r"), *retries, bash(99, "x=$(ls); wc a", 60))
        self.assertEqual(got[0], "real")
        self.assertEqual(got[-1], "false")

    def test_an_unfinished_last_line_is_skipped_not_the_file(self) -> None:
        path = self.folder / "agent.jsonl"
        lines = [*bash(1, "R=/r; $R a", 0, "expansion-program"), *bash(2, "R=/r; $R a", 3)]
        path.write_text("\n".join(lines) + "\n" + lines[0][:40], encoding="utf-8")
        by_session, bad = friction.read_sorted([self.folder], DAY1)
        self.assertEqual((bad, [s.kind for s in by_session[SESSION]]), (0, ["false"]))

    def test_a_stop_after_the_block_is_real(self) -> None:
        self.assertEqual(self.kinds(bash(1, STASH, 0, "git-write")), ["real"])

    def test_a_retry_that_was_blocked_again_does_not_make_it_false(self) -> None:
        got = self.kinds(bash(1, STASH, 0, "git-write"), bash(2, STASH, 5, "git-write"))
        self.assertEqual(got, ["real", "real"])

    def test_the_same_work_after_the_window_is_real(self) -> None:
        late = friction.FOLLOW_SECONDS + 1
        self.assertEqual(self.kinds(bash(1, "x=$(ls); wc a", 0, "r"), bash(2, "wc a", late)), ["real"])
        many = [bash(n, f"ls {n}", n) for n in range(2, friction.FOLLOW_CALLS + 2)]
        self.assertEqual(self.kinds(bash(1, "x=$(ls); wc a", 0, "r"), *many, bash(99, "wc a", 60)), ["real"])

    def test_an_edit_of_the_same_file_is_false_and_of_another_file_real(self) -> None:
        blocked = [use(1, "Edit", {"file_path": "/m/a.py"}, 0), result(1, "edit-main-checkout")]
        same = [use(2, "Write", {"file_path": "/m/a.py"}, 5), result(2)]
        other = [use(3, "Edit", {"file_path": "/w/a.py"}, 5), result(3)]
        self.assertEqual(self.kinds(blocked, same), ["false"])
        self.assertEqual(self.kinds(blocked, other), ["real"])

    def test_rows_with_no_time_and_calls_with_no_result_are_left_out(self) -> None:
        blob = json.dumps({"type": "api-request-blob", "message": {"content": [{"type": "tool_use", "id": "t7"}]}})
        got = self.kinds([blob, use(8, "Bash", {"command": "ls"}, 0)], bash(1, STASH, 1, "git-write"))
        self.assertEqual(got, ["real"])

    def test_a_block_log_line_takes_the_kind_of_its_call(self) -> None:
        self.two_blocks()
        by_session, bad = friction.read_sorted([self.folder], DAY1)
        self.assertEqual(bad, 0)
        at = START.astimezone().isoformat()
        row = {"at": at, "session": SESSION, "rule": "expansion-program", "command": "R=/r; $R a"}
        self.assertEqual(friction.sort_block(row, by_session), "false")
        self.assertEqual(friction.sort_block(row | {"rule": "git-write", "command": STASH}, by_session), "real")
        self.assertEqual(friction.sort_block(row | {"session": "other"}, by_session), "unknown")
        far = (START + datetime.timedelta(seconds=friction.MATCH_WINDOW + 5)).astimezone().isoformat()
        self.assertEqual(friction.sort_block(row | {"at": far}, by_session), "unknown")

    def test_the_table_counts_real_and_allowed_on_retry_per_day(self) -> None:
        self.two_blocks()
        blocks = self.folder / "blocks.jsonl"
        at = START.astimezone().isoformat()
        rows = [
            {"at": at, "hook": "subagent_guard", "rule": "git-write", "session": SESSION, "command": STASH},
            {"at": at, "hook": "subagent_guard", "rule": "expansion-program", "session": SESSION, "command": "R=/r"},
        ]
        blocks.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        land = self.folder / "land"
        land.mkdir()
        out = io.StringIO()
        day = START.astimezone().date().isoformat()
        argv = ["--since", day, "--blocks", str(blocks), "--land", str(land), "--transcripts", str(self.folder)]
        with contextlib.redirect_stdout(out):
            self.assertEqual(friction.main(argv), 0)
        self.assertIn(f"{day} blocks sorted  1 real, 1 allowed on retry", out.getvalue().splitlines())


class OwnConstants(unittest.TestCase):
    def test_the_land_exit_codes_and_log_folder_are_defined_here_and_land_is_not_imported(self) -> None:
        self.assertEqual((friction.MAIN_RED_EXIT, friction.UNWATCHED_EXIT), (4, 5))
        self.assertIsInstance(friction.LOG_DIR, Path)
        source = Path(friction.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(source, r"(?m)^\s*(from land\b|import land\b)")


if __name__ == "__main__":
    unittest.main()
