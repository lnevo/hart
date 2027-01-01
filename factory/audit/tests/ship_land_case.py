# why: the scratch repo, faked gh and helpers of the test_ship_land*.py files, four files so that they run side by side

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

from repo_template import git_in as git, load_module, ship_repo, ship_stage

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SHIP = load_module("hart_ship_land_under_test", hartlib.root.REPO_ROOT / "factory/ship.py")
MERGE = SHIP.ship_merge

GH_FAKE = (
    '#!/bin/sh\nline=$(LC_ALL=C; l=; for a; do case $a in (*[!\\ -~]*|*[\\"\\\\]*) exit 1;; esac\n'
    '  l="$l${l:+, }\\"$a\\""; done; printf %s "[$l]") ||\n'
    f"  line=$('{sys.executable}' -c 'import json, sys; print(json.dumps(sys.argv[1:]))' \"$@\") || exit 1\n"
    'printf "%s\\n" "$line" >>"$GH_CALLS" || exit 1\n'
    '[ -z "$GH_MEANWHILE" ] || /bin/sh -c "$GH_MEANWHILE"\n'
    '[ $# -gt 1 ] && [ -d "$GH_FAKE" ] || { echo "this fake has no answer to: $*" >&2; exit 1; }\nkey="$1 $2"\n'
    'if [ "$1" = api ] && [ "$2" != graphql ]; then\n'
    '  case $2 in (*-scanning/alerts*) exit 0;; (*/commits) key="api commits";; (*) key="api repos";; esac\n'
    "  for last; do :; done\n"
    '  [ "$last" = ".[]" ] || { echo "this fake knows only the filter .[]" >&2; exit 1; }\n'
    '  [ -f "$GH_FAKE/$key" ] || { echo "this answer is no list" >&2; exit 1; }\nfi\n'
    'case $key in (*/*) ;; (*) [ ! -f "$GH_FAKE/$key" ] || exec cat "$GH_FAKE/$key";; esac\necho\n'
)
HOOK = ".claude/hooks/x_guard.py"
HOOK_TEXT = "".join(f"line {n}\n" for n in range(20))
PULL = "refs/pull/5/head"
SHA = "a" * 40
PR = {
    "number": 5, "title": "t", "headRefName": "agent/claude/t", "state": "OPEN", "baseRefName": "main", "headRefOid": SHA, "isDraft": False,
    "body": "", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "statusCheckRollup": [], "labels": [],
    "author": {"login": "me"}, "autoMergeRequest": {"mergeMethod": "MERGE"}, "changedFiles": 0,
}  # fmt: skip
GREEN = [{"name": "check", "status": "COMPLETED", "conclusion": "SUCCESS", "completedAt": "1"}]
RED = [{"databaseId": 9, "status": "completed", "conclusion": "failure", "url": "u", "headSha": SHA}]


def raw(name: str, old: str = "") -> dict:
    record = {"sha": SHA, "filename": name, "status": "modified", "changes": 2, "patch": "@@ -1 +1 @@\n-a\n+b"}
    return {**record, "status": "renamed", "previous_filename": old} if old else record


def write_answers(folder: Path, data: dict[str, str]) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for key, said in data.items():
        text = said + "\n"
        if key in ("api repos", "api commits"):  # why: gh's filter .[] prints one record a line and fails on no list
            try:
                text = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in json.loads(said))
            except (TypeError, ValueError):
                continue
        (folder / key).write_text(text, encoding="utf-8")


class LandCase(unittest.TestCase):
    def setUp(self) -> None:
        files = {
            "factory/ci/risky_paths.csv": "prefix,why\n.claude/hooks/,hooks\n",
            HOOK: HOOK_TEXT,
            "www/scripts/deploy_hartrailroad.sh": "exit ${DEPLOY_EXIT:-0}\n",
        }
        root, self.main, self.tree = ship_repo(self, GH_FAKE, files)
        (self.main / "factory/agent").mkdir()
        self.fake, self.calls = root / "fake.json", root / "calls.txt"
        self.calls.write_text("")
        env = {
            "GH_FAKE": str(root / "answers"), "GH_CALLS": str(self.calls),
            "HART_LAND_LOGS": str(root / "land"), "HART_DEPLOY_STATE": str(root / "deploy"),
            "HART_EVENTS_DIR": "off", "HART_STEP_TIMINGS_LOG": "", "HART_JOBS_DIR": str(root / "jobs"),
        }  # fmt: skip
        patch = unittest.mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        poll = unittest.mock.patch.object(MERGE, "POLL", 0)
        poll.start()
        self.addCleanup(poll.stop)
        self.root = root
        self.set(pr=PR)

    def set(self, pr: dict | None = None, **other: object) -> None:
        data = (
            {
                "pr view": json.dumps(pr if pr is not None else json.loads(self.fake.read_text())["pr view"]),
                "run list": json.dumps([]),
                "api graphql": json.dumps([{"number": 5, "author": {"login": "me"}, "commits": {"nodes": []}}]),
                "api repos": "[]",
            }
            if not self.fake.exists()
            else json.loads(self.fake.read_text())
        )
        if pr is not None:
            data["pr view"] = json.dumps(pr)
        data.update({k.replace("_", " "): v if isinstance(v, str) else json.dumps(v) for k, v in other.items()})
        self.fake.write_text(json.dumps(data))
        write_answers(self.root / "answers", data)

    def pr(self, **fields: object) -> None:
        self.set(pr={**PR, **fields})

    def changes(self, *files: str | dict, **fields: object) -> None:
        records = [raw(f) if isinstance(f, str) else f for f in files]
        self.pr(**{"changedFiles": len(records), **fields})
        self.set(api_repos=records)

    def elsewhere(self, ref: str, name: str, text: str | None, merge: str = "") -> str:
        other = self.root / "other"
        if not other.exists():
            git(self.root, "clone", "-q", str(self.root / "origin.git"), str(other))
            for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
                git(other, "config", k, v)
        there = git(other, "ls-remote", "origin", ref)
        git(other, "fetch", "-q", "origin", ref if there else "refs/heads/main")
        git(other, "checkout", "-q", "--detach", "FETCH_HEAD")
        if merge:
            git(other, "fetch", "-q", "origin", merge)
            merge_main = ["git", "merge", "-q", "--no-commit", "-X", "ours", "FETCH_HEAD"]
            subprocess.run(merge_main, cwd=other, capture_output=True)
        if text is None:
            (other / name).unlink()
        elif name:
            (other / name).parent.mkdir(parents=True, exist_ok=True)
            (other / name).write_text(text)
        git(other, "add", "-A")
        git(other, "commit", "-qm", "work elsewhere")
        git(other, "push", "-q", "origin", f"HEAD:{ref}")
        return git(other, "rev-parse", "HEAD")

    def merged(self) -> list[list[str]]:
        return [c for c in map(json.loads, self.calls.read_text().splitlines()) if c[:2] == ["pr", "merge"]]

    def fails(self, call, *args, text: str) -> None:
        with self.assertRaises(SHIP.ShipError) as ctx:
            call(self.main, *args)
        self.assertIn(text, str(ctx.exception))
        self.assertEqual(self.merged(), [])

    def land(self, repo: Path, number: int) -> int:
        MERGE.fetch_main(repo)
        with unittest.mock.patch.dict(os.environ, HART_LAND_COMMIT=git(repo, "rev-parse", MERGE.MAIN_REF)):
            return MERGE.land(repo, number)

    def lands(self, *files: str | dict, **fields: object) -> None:
        self.calls.write_text("")
        self.changes(*files, **fields)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.land(self.main, 5), 0)
        self.assertEqual(len(self.merged()), 1)
        self.calls.write_text("")

    def refused(self, *files: str | dict, text: str, **fields: object) -> None:
        self.changes(*files, **fields)
        self.fails(self.land, 5, text=text)

    def lands_from_the_checkout(self, **env: str) -> subprocess.CompletedProcess[str]:
        argv = [sys.executable, "-I", "factory/land/ship.py", "land", "--pr", "5"]
        return subprocess.run(argv, cwd=self.main, capture_output=True, text=True, env={**os.environ, **env})

    def main_holds_the_real_code(self) -> None:
        ship_stage(self.root, "real-code", self.push_the_real_code)

    def push_the_real_code(self) -> None:
        for part in (
            "factory/repo",
            "factory/agent",
            "factory/audit",
            "factory/pipeline",
            "factory/status",
            "factory/land",
            "tools/hartlib",
        ):
            skip = shutil.ignore_patterns("tests", "__pycache__")
            shutil.copytree(hartlib.root.REPO_ROOT / part, self.main / part, ignore=skip, dirs_exist_ok=True)
        for part in (hartlib.root.REPO_ROOT / "factory").glob("ship*.py"):
            shutil.copy2(part, self.main / "factory")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "code")
        git(self.main, "push", "-q", "origin", "HEAD:main")

    def refuses_the_hook(self, **env: str) -> None:
        self.changes(HOOK)
        done = self.lands_from_the_checkout(**env)
        self.assertEqual((done.returncode, self.merged()), (1, []), done.stdout + done.stderr)
        self.assertIn("its description has no review line", done.stderr)

    def risky(self) -> str:
        out = io.StringIO()
        os.chdir(self.main)
        with contextlib.redirect_stdout(out):
            self.assertEqual(SHIP.main(["risky", "--pr", "5"]), 0)
        return out.getvalue()

    def land_a_change(self, name: str = "a.txt") -> str:
        with (self.main / name).open("a") as file:
            file.write("two\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "merged work")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        sha = git(self.main, "rev-parse", "HEAD")
        git(self.main, "reset", "-q", "--hard", "HEAD~1")
        self.pr(state="MERGED", mergeCommit={"oid": sha})
        self.set(
            run_list=[{"databaseId": 9, "status": "completed", "conclusion": "success", "url": "u", "headSha": sha}]
        )
        return sha

    def armed(self, text: str = SHA) -> None:
        (self.root / "land").mkdir(exist_ok=True)
        (self.root / "land/5.armed").write_text(text + "\n")

    def wait(self, code: int) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(MERGE.land_wait(self.main, 5), code)
        return out.getvalue()

    def sync(self, *args: str) -> tuple[int, str]:
        os.chdir(self.tree)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return SHIP.main(["sync-main", *args]), out.getvalue()

    def diverge(self) -> None:
        (self.tree / "a.txt").write_text("tree\n")
        git(self.tree, "commit", "-qam", "tree side")
        (self.main / "a.txt").write_text("main\n")
        git(self.main, "commit", "-qam", "main side")
        git(self.main, "push", "-q", "origin", "HEAD:main")
