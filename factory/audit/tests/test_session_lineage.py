"""A lead keeps its match after /clear through the derived-from chain: lane F40 of wiki/projects/process-followups.md."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import session_registry as sr  # noqa: E402

OLD, MID, NEW = "sid-old", "sid-mid", "sid-new"


def transcript(base: Path, session: str, parents: list[tuple[str, str]], folder: str = "-repo") -> None:
    lines: list[Any] = [
        {"type": "mode", "mode": "normal", "sessionId": session},
        {"type": "session-owner", "sessionId": session},
    ]
    if parents:
        srcs = [{"type": "claude_code_session", "id": sid, "via": via} for sid, via in parents]
        lines.append({"type": "derived-from", "v": 1, "sessionId": session, "sessions": srcs})
    lines.append({"type": "user", "message": "hello"})
    (base / folder).mkdir(parents=True, exist_ok=True)
    (base / folder / f"{session}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


class Lineage(unittest.TestCase):
    def setUp(self) -> None:
        self.projects = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, {sr.PROJECTS_ENV: str(self.projects)}))

    def test_a_two_step_clear_chain(self) -> None:
        transcript(self.projects, NEW, [(MID, "clear")])
        transcript(self.projects, MID, [(OLD, "clear")], folder="-repo--claude-worktrees-x")
        transcript(self.projects, OLD, [])
        self.assertEqual(sr.lineage(NEW), [NEW, MID, OLD])

    def test_only_a_clear_counts(self) -> None:
        transcript(self.projects, NEW, [(MID, "compact"), (OLD, "fork")])
        self.assertEqual(sr.lineage(NEW), [NEW])

    def test_a_loop_and_a_long_chain_are_bounded(self) -> None:
        transcript(self.projects, NEW, [(OLD, "clear")])
        transcript(self.projects, OLD, [(NEW, "clear")])
        self.assertEqual(sr.lineage(NEW), [NEW, OLD])
        ids = [f"sid-{i}" for i in range(sr.CLEAR_DEPTH + 5)]
        for child, parent in zip(ids, ids[1:]):
            transcript(self.projects, child, [(parent, "clear")])
        self.assertEqual(len(sr.lineage(ids[0])), sr.CLEAR_DEPTH + 1)


if __name__ == "__main__":
    unittest.main()
