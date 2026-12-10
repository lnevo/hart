"""wiki/decisions/ADR-042-strict-off-main-push-run-watched.md"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from typing import Any


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


T = load(Path(__file__).with_name("ready_case.py"), "hart_test_ready_base_wf")
R, sh = T.R, T.sh
ReadyCase: Any = T.ReadyCase


class WorkflowBranch(ReadyCase):
    def test_a_workflow_worktree_branch_is_renamed(self) -> None:
        sh("git", "branch", "-m", "worktree-wf_cf3e19c3-266-2", cwd=self.wt)
        self.change()
        R.ready(self.wt, R.Request(("a.txt",), "fix: a", "", "Body.", "agent/claude/p-l20"), self.tools())
        self.assertEqual("agent/claude/p-l20", sh("git", "branch", "--show-current", cwd=self.wt))

    def test_other_branches_still_need_their_own_name(self) -> None:
        for name in ("worktree-agent-abc123", "worktree-wf_abc-1"):
            self.assertTrue(R.ISOLATION_BRANCH.fullmatch(name), name)
        for name in ("worktree-other", "feature/x", "worktree-wf_"):
            self.assertFalse(R.ISOLATION_BRANCH.fullmatch(name), name)


if __name__ == "__main__":
    unittest.main()
