"""make land tests' fake GitHub and LAND, no tests (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HEAD = "a" * 40
NEW_HEAD = "b" * 40
MERGE = "d" * 40
MAIN = "c" * 40
SLUG = "owner/repo"
MERGED_NOW = {"state": "MERGED", "mergeCommit": {"oid": MERGE}}
# why: HART_STEP_TIMINGS_LOG empty = no log; the land timings of a test are not the real ones
ENV = mock.patch.dict(os.environ, {"HART_CI_REPO": SLUG, "HART_STEP_TIMINGS_LOG": ""})


def setUpModule() -> None:
    ENV.start()


def tearDownModule() -> None:
    ENV.stop()


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


LAND = load(ROOT / "factory/agent/land.py", "hart_land_test")
# why: the mixing rule fetches origin/main; the fake commits are never on main and the tests stay offline
LAND.pr_mix.run_git = lambda args: 1 if args[0] == "merge-base" else 0


def check(status: str, conclusion: str = "") -> list[dict[str, str]]:
    return [{"__typename": "CheckRun", "name": "check", "status": status, "conclusion": conclusion}]


def push_run(status: str, conclusion: str = "", sha: str = MERGE) -> dict[str, object]:
    return dict(databaseId=90, headSha=sha, status=status, conclusion=conclusion, url="https://example.test/run/90")


@dataclass
class FakeGitHub:
    pr: dict[str, Any] = field(
        default_factory=lambda: {
            "state": "OPEN",
            "headRefOid": HEAD,
            "headRefName": "agent/x",
            "mergeable": "MERGEABLE",
            "baseRefName": "main",
            "isDraft": False,
            "autoMergeRequest": None,
            "mergeCommit": None,
            "statusCheckRollup": check("IN_PROGRESS"),
            "files": [{"path": "www/index.html"}, {"path": "jmri/layouts/hart/output/tables.xml"}],
            "body": "Reviewed: /code-review high, 1 finding, 1 fixed after finding-verifier",
        }
    )
    before: list[dict[str, Any]] = field(default_factory=list)  # changes for the reads before arming
    polls: list[dict[str, Any]] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    arm_errors: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    disable_error: str = ""
    direct_error: str = ""
    strict: bool = False
    push_runs: list[list[dict[str, object]]] = field(default_factory=lambda: [[push_run("completed", "success")]])
    calls: list[list[str]] = field(default_factory=list)
    main_conclusion: str = "success"
    armed: bool = False
    others: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, args: list[str]) -> str:
        self.calls.append(args)
        if args == ["api", f"repos/{SLUG}/commits/main"]:
            return json.dumps({"sha": MAIN})
        if args[:1] == ["api"] and "actions/workflows/check.yml/runs" in " ".join(args):
            return json.dumps(
                {
                    "total_count": 1,
                    "workflow_runs": [
                        {
                            "id": 1,
                            "run_number": 1,
                            "head_sha": MAIN,
                            "event": "push",
                            "head_branch": "main",
                            "path": ".github/workflows/check.yml",
                            "status": "completed",
                            "conclusion": self.main_conclusion,
                            "html_url": "https://example.test/main/1",
                        }
                    ],
                }
            )
        if args[:2] == ["pr", "view"]:
            if not self.armed and self.before:
                self.pr.update(self.before.pop(0))
            elif self.armed:
                self.pr.update(
                    self.polls.pop(0)
                    if len(self.polls) > 1
                    else (
                        self.polls[0]
                        if self.polls
                        else {
                            "state": "MERGED",
                            "mergeCommit": {"oid": MERGE},
                            "statusCheckRollup": check("COMPLETED", "SUCCESS"),
                        }
                    )
                )
            return json.dumps(self.pr)
        if args[:2] == ["api", "graphql"]:
            return json.dumps([{"number": 12, "commits": self.pr.get("commits", [])}, *self.others])
        if args[:2] == ["api", "--paginate"]:
            return "\n".join(p for f in self.pr["files"] for p in (f["path"], f.get("previous_filename")) if p)
        if args[:2] == ["pr", "ready"]:
            self.pr["isDraft"] = False
            return ""
        if args == ["api", f"repos/{SLUG}/branches/main/protection/required_status_checks"]:
            return json.dumps({"strict": self.strict, "contexts": ["check"]})
        if args[:2] == ["pr", "merge"] and "--disable-auto" in args:
            if self.disable_error:
                raise LAND.LandError(self.disable_error)
            self.pr["autoMergeRequest"], self.armed = None, False
            return ""
        if args[:2] == ["pr", "merge"] and "--auto" not in args:
            assert "--admin" not in args
            if self.direct_error:
                raise LAND.LandError(self.direct_error)
            self.pr.update(MERGED_NOW)
            return ""
        if args[:2] == ["pr", "merge"] and self.arm_errors:
            error, change = self.arm_errors.pop(0)
            self.pr.update(change)
            self.armed = bool(self.pr.get("autoMergeRequest"))
            raise LAND.LandError(error)
        if args[:2] == ["pr", "update-branch"]:
            assert args == ["pr", "update-branch", "12"], "a merge, never --rebase"
            change = self.updates.pop(0)
            if "error" in change:
                raise LAND.LandError(change["error"])
            self.pr.update(change)
            return ""
        if args[:2] == ["pr", "merge"]:
            assert "--admin" not in args
            self.pr["autoMergeRequest"], self.armed = {"enabledAt": "now"}, True
            return ""
        if args[:2] == ["run", "list"]:
            return json.dumps(self.push_runs.pop(0) if len(self.push_runs) > 1 else self.push_runs[0])
        raise AssertionError(f"unexpected gh call {args}")

    def merge_call(self) -> list[str] | None:
        return next((c for c in self.calls if c[:2] == ["pr", "merge"] and "--disable-auto" not in c), None)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def lander(gh: FakeGitHub, **kw: Any) -> Any:
    clock = Clock()
    return LAND.Lander(gh=gh, sleep=clock.sleep, clock=clock, poll=30, **kw)


def land(gh: FakeGitHub, **kw: Any) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lander(gh).land(12, **kw)
    return code, buf.getvalue()


THIRD_HEAD = "e" * 40
MERGED = {"state": "MERGED", "mergeCommit": {"oid": MERGE}}
CLEAN = {"statusCheckRollup": check("COMPLETED", "SUCCESS"), "mergeStateStatus": "CLEAN"}
BEHIND = {"statusCheckRollup": check("COMPLETED", "SUCCESS"), "mergeStateStatus": "BEHIND"}
TIMEOUT = "gh pr view failed (exit 1): dial tcp: i/o timeout"


def new_head(sha: str) -> dict[str, Any]:
    return {"headRefOid": sha, "mergeStateStatus": "BLOCKED", "statusCheckRollup": check("IN_PROGRESS")}
