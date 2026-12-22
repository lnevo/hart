from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
hartlib.root.use(".claude/hooks")

from guards_case import ROOT, load, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
wait_loop = load(ROOT / ".claude/hooks/wait_loop.py", "hart_wait_loop")

# why: each of these waits on a pattern its own shell's command line holds, so it never ends
SELF_MATCHING = (
    'until ! pgrep -f "make land" >/dev/null; do sleep 30; done',
    "while pgrep -f ready.py; do sleep 5; done",
    "while pgrep -fl ready.py >/dev/null; do sleep 5; done",
    "while pgrep --full ready.py; do sleep 5; done",
    'while [ -n "$(pgrep -f ready.py)" ]; do sleep 5; done; echo done',
    'until [ -z "`pgrep -f ready.py`" ]; do sleep 5; done',
    "while true; do pgrep -f ready.py || break; sleep 5; done",
    "while sleep 5; do pgrep -f ready.py >/dev/null || break; done",
    "until false; do pgrep -f ready.py || break; done",
    'while :; do bash -c "pgrep -f ready.py" || break; done',
    "while pgrep -f '[r]eady.py'; do sleep 5; done; python3 ready.py",
    "while pgrep -if READY.PY; do sleep 5; done",
    "if true; then while timeout 5 pgrep -f ready.py; do sleep 1; done; fi",
    "while pkill -0 -f .claude/worktrees/x/run.py; do sleep 5; done",
    'bash -c "until ! pgrep -f ready.py; do sleep 5; done"',
    "nohup sh -lc 'while pgrep -f ready.py >/dev/null; do :; done' &",
    'eval "while pgrep -f ready.py; do sleep 1; done"',
    "bash <<'EOF'\nuntil ! pgrep -f ready.py; do sleep 5; done\nEOF",
    "until ! pgrep -f 'ready.py; do sleep 5; done",
)
# why: a PID wait, a name-only pgrep, a one-shot pgrep -f, a for loop and loop text that is only written pass
PASSING = (
    "while kill -0 $PID 2>/dev/null; do sleep 5; done",
    "pgrep -fl ready.py",
    "while pgrep python3; do sleep 1; done",
    'for p in a b; do pgrep -f "$p"; done',
    "until grep -q Ready log; do sleep 1; done; pgrep -f ready.py",
    'git commit -m "until pgrep -f ready.py ends, wait"',
    "echo 'while pgrep -f ready.py; do sleep 1; done' > notes.md",
    "cat > a.sh <<'EOF'\nwhile pgrep -f ready.py; do sleep 1; done\nEOF",
)
# why: a loop that ends on read, a counter or a file runs a body pgrep -f a bounded number of times
BOUNDED_BODIES = (
    'cat pids | while read p; do pgrep -f "$p"; done',
    "n=0; while [ $n -lt 3 ]; do pgrep -f x || break; n=$((n+1)); done",
    "until [ -f done ]; do pgrep -fl x; sleep 1; done",
)
# why: the bracket form's regex cannot match its own text, so no shell running the line matches it
UNSELF_MATCHING = (
    'while pgrep -f "[r]eady.py" >/dev/null; do sleep 5; done',
    "until ! pkill -0 -f '[.]claude/worktrees/x/run.py'; do sleep 5; done",
)


class WaitLoopSelfMatch(unittest.TestCase):
    def test_a_loop_on_pgrep_f_is_found(self) -> None:
        for command in SELF_MATCHING:
            with self.subTest(command=command):
                self.assertEqual(wait_loop.problem(command), ("wait-loop-self-match", ""))

    def test_other_waits_and_written_loop_text_pass(self) -> None:
        for command in PASSING:
            with self.subTest(command=command):
                self.assertIsNone(wait_loop.problem(command))

    def test_a_body_pgrep_in_a_loop_that_ends_on_its_condition_passes(self) -> None:
        for command in BOUNDED_BODIES:
            with self.subTest(command=command):
                self.assertIsNone(wait_loop.problem(command))

    def test_a_pattern_that_cannot_match_its_own_text_passes(self) -> None:
        for command in UNSELF_MATCHING:
            with self.subTest(command=command):
                self.assertIsNone(wait_loop.problem(command))

    def test_the_main_guard_blocks_with_the_pid_wait_to_use(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done = run(MAIN_GUARD, SELF_MATCHING[0], tmp)
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn("BLOCKED [wait-loop-self-match]", done.stderr)
            self.assertIn("kill -0 $PID", done.stderr)
            self.assertIn("PID=$!", done.stderr)
            self.assertEqual(run(MAIN_GUARD, PASSING[0], tmp).returncode, 0)

    def test_loops_nested_past_the_depth_limit_block(self) -> None:
        command = "pgrep -f x"
        for _ in range(12):
            command = f"bash -c {command!r}"
        with tempfile.TemporaryDirectory() as tmp:
            done = run(MAIN_GUARD, f"while true; do {command}; done", tmp)
        self.assertEqual(done.returncode, 2, done.stderr)


if __name__ == "__main__":
    unittest.main()
