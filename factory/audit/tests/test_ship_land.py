# why: the refusals of factory/ship_merge.py (make land, land-wait) and ship.py's sync-main: git in a temporary repo, gh faked

from __future__ import annotations

import argparse
import contextlib
import csv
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
    '  case $2 in (*/commits) key="api commits";; (*) key="api repos";; esac\n'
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
    "number": 5, "title": "t", "state": "OPEN", "baseRefName": "main", "headRefOid": SHA, "isDraft": False,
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

    def test_a_closed_held_or_conflicting_pr_or_another_base_is_refused(self) -> None:
        base, conflict = "only an open PR into main", "conflicts with main"
        for field, value, text in (
            ("state", "CLOSED", base), ("baseRefName", "other", base), ("labels", [{"name": "hold"}], "is held"),
            ("mergeable", "CONFLICTING", conflict), ("mergeStateStatus", "DIRTY", conflict),
        ):  # fmt: skip
            with self.subTest(field=field):
                self.pr(**{field: value})
                self.fails(self.land, 5, text=text)

    def test_red_main_refused_unless_the_title_fixes_it(self) -> None:
        self.set(run_list=RED)
        self.fails(self.land, 5, text="main is red")
        self.pr(title="Fixes main red: tweak")
        self.fails(self.land, 5, text="main is red")
        self.pr(title="Fixes main red: tweak", body="Fixes main red: 9")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.land(self.main, 5), 0)
        self.assertEqual(self.merged(), [["pr", "merge", "5", "--auto", "--merge", "--match-head-commit", SHA]])
        self.pr(number=6, title="Fixes main red: tweak", body="Fixes main red: 9")
        with self.assertRaisesRegex(SHIP.ShipError, "already used by #5"):
            self.land(self.main, 6)
        self.assertEqual(len(self.merged()), 1)

    def test_a_use_of_a_red_run_that_cannot_be_read_counts_and_is_looked_up_again_before_arming(self) -> None:
        self.set(run_list=RED)
        self.pr(title="Fixes main red: tweak", body="Fixes main red: 9")
        uses = self.root / "land/fix_forward.json"
        uses.parent.mkdir()
        for text in ("", "[]", '{"9": 4', "\udcff"):
            with self.subTest(text=text):
                uses.write_bytes(text.encode(errors="surrogateescape"))
                self.fails(self.land, 5, text=f"{uses} cannot be read")
        uses.write_text("{}")
        late = unittest.mock.patch.object(MERGE, "mixed", side_effect=lambda *_: uses.write_text('{"9": 6}') and [])
        with late, contextlib.redirect_stdout(io.StringIO()):
            self.fails(self.land, 5, text="already used by #6")

    def test_an_event_that_does_not_end_is_reported_and_holds_nothing(self) -> None:
        hung = subprocess.TimeoutExpired("events.py", 60)
        with unittest.mock.patch.object(MERGE.subprocess, "run", side_effect=hung) as ran:
            self.assertEqual(MERGE.event("notice", "x"), "x (event not written: no answer in 60 s)")
        self.assertEqual(ran.call_args.kwargs["timeout"], 60)

    def test_only_a_run_of_main_that_ended_green_lets_a_pr_through(self) -> None:
        waits, green = (
            {**RED[0], "status": s, "conclusion": c} for s, c in (("waiting", ""), ("completed", "success"))
        )
        for ended in ("failure", "cancelled", "timed_out", "startup_failure", "action_required"):
            with self.subTest(ended=ended):
                self.set(run_list=[waits, {**RED[0], "conclusion": ended}, green])
                self.fails(self.land, 5, text="main is red (run 9")
        self.set(run_list=[waits, green, *RED])
        self.assertEqual(MERGE.check_main_red(self.main, PR), 0)

    def test_unreadable_or_in_progress_main_runs(self) -> None:
        self.set(run_list="not json")
        with self.assertRaises(SHIP.ShipError):
            MERGE.check_main_red(self.main, PR)
        running = [{"databaseId": 10, "status": "in_progress", "conclusion": "", "headSha": SHA}]
        self.set(run_list=[*running, *RED])
        self.fails(self.land, 5, text="main is red")

    def test_wait_gives_five_when_the_pr_cannot_be_read(self) -> None:
        self.set(pr_view="not json")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 5)

    def test_mixed_pr_refused(self) -> None:
        commit = {"oid": "b" * 40, "messageHeadline": "work"}
        own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
        self.set(api_graphql=[own, {**own, "number": 6}])
        self.fails(self.land, 5, text="another open PR")

    def test_only_a_real_merge_of_main_is_left_out_of_the_comparison(self) -> None:
        for headline in ("Merge branch 'main' into x", "Merge remote-tracking branch 'origin/main'"):
            for parents, shared in ((1, ["b" * 40]), (2, [])):
                with self.subTest(headline=headline, parents=parents):
                    commit = {"oid": "b" * 40, "messageHeadline": headline, "parents": {"totalCount": parents}}
                    own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
                    self.set(api_graphql=[own, {**own, "number": 6}])
                    self.assertEqual(MERGE.mixed(self.main, 5), shared)
        asked = [c for c in map(json.loads, self.calls.read_text().splitlines()) if c[1] == "graphql"]
        self.assertIn("messageHeadline parents{totalCount}", " ".join(asked[0]))

    def test_behind_branch_is_updated_and_stops(self) -> None:
        self.pr(mergeStateStatus="BEHIND")
        self.fails(self.land, 5, text="make land again when the check is green")
        self.assertIn(["pr", "update-branch", "5"], map(json.loads, self.calls.read_text().splitlines()))

    def test_draft_waits_for_its_check_then_is_marked_ready(self) -> None:
        self.pr(isDraft=True)
        self.fails(self.land, 5, text="draft and its check has not passed")
        self.pr(isDraft=True, statusCheckRollup=GREEN)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.land(self.main, 5), 0)
        self.assertEqual(len(self.merged()), 1)
        self.assertIn('["pr", "ready", "5"]', self.calls.read_text())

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

    def test_risky_path_without_a_high_review_line_is_refused(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        moved = (raw("factory/x_guard.py", old=HOOK), "www/a.html")
        self.refused(*moved, text=f"risky path(s) {HOOK} and its description has no review line")
        for body in (
            f"Reviewed: low review in the lane workflow at {head}, 0 finding(s)", f"Reviewed: high {head}",
            f"Reviewed: high {head}, no findings", f"Reviewed: 3 findings, high {head}",
            f"Not Reviewed: high {head}, 3 findings", f"Reviewed: high {head}\n3 findings",
        ):  # fmt: skip
            with self.subTest(body=body):
                self.refused(*moved, body=body, headRefOid=head, text=MERGE.REVIEWED_EXAMPLE.format(head[:12]))

    def test_risky_path_with_a_high_review_line_lands(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        lane = f"Reviewed: high review in the lane workflow at {head}, 0 finding(s): 0 confirmed"
        for line in (MERGE.REVIEWED_EXAMPLE.format(head[:12]), lane):
            with self.subTest(line=line):
                self.lands(HOOK, headRefOid=head, body=f"Lane: W1c of rerail\r\n\r\n{line}\r\n")

    def test_a_risky_change_after_the_reviewed_commit_is_refused_until_the_line_names_it(self) -> None:
        first = self.elsewhere(PULL, HOOK, "if a:\n    b()\nc()\n")
        old, late = MERGE.REVIEWED_EXAMPLE.format(first), f"changed after the reviewed commit {first}"
        self.lands(HOOK, "a.txt", body=old, headRefOid=self.elsewhere(PULL, "a.txt", "not risky\n"))
        head = self.elsewhere(PULL, HOOK, "if a:\n    b()\n    c()\n")
        self.refused(HOOK, body=old, headRefOid=head, text=f"{HOOK} {late}")
        self.lands(HOOK, body=f"{old}\n\n{MERGE.REVIEWED_EXAMPLE.format(head)}", headRefOid=head)
        added = self.elsewhere(PULL, ".claude/hooks/new.py", "new\n")
        text = f".claude/hooks/new.py changed after the reviewed commit {head}"
        self.refused(HOOK, body=MERGE.REVIEWED_EXAMPLE.format(head), headRefOid=added, text=text)

    def test_a_merge_of_main_alone_keeps_the_review_and_a_conflict_settled_by_hand_does_not(self) -> None:
        reviewed = self.elsewhere(PULL, HOOK, HOOK_TEXT.replace("line 0\n", "ours\n"))
        body = MERGE.REVIEWED_EXAMPLE.format(reviewed)
        self.elsewhere("refs/heads/main", HOOK, HOOK_TEXT.replace("line 19\n", "main's\n"))
        self.elsewhere("refs/heads/main", ".claude/hooks/other.py", "main's\n")
        head = self.elsewhere(PULL, "", "", merge="refs/heads/main")
        self.assertIn("main's", git(self.root / "other", "show", f"{head}:{HOOK}"))
        self.lands(HOOK, body=body, headRefOid=head)
        self.elsewhere("refs/heads/main", HOOK, HOOK_TEXT.replace("line 0\n", "theirs\n"))
        head = self.elsewhere(PULL, HOOK, HOOK_TEXT.replace("line 0\n", "both\n"), merge="refs/heads/main")
        self.refused(HOOK, body=body, headRefOid=head, text=f"changed after the reviewed commit {reviewed}")

    def test_a_hook_deleted_on_main_and_kept_by_hand_is_refused(self) -> None:
        kept = HOOK_TEXT.replace("line 0\n", "ours\n")
        body = MERGE.REVIEWED_EXAMPLE.format(self.elsewhere(PULL, HOOK, kept))
        self.elsewhere("refs/heads/main", HOOK, None)
        head = self.elsewhere(PULL, HOOK, kept, merge="refs/heads/main")
        self.refused(HOOK, body=body, headRefOid=head, text=f"{HOOK} changed after the reviewed commit")

    def test_a_conflict_on_a_path_that_is_not_risky_keeps_the_review(self) -> None:
        self.elsewhere(PULL, HOOK, "new\n")
        body = MERGE.REVIEWED_EXAMPLE.format(self.elsewhere(PULL, "a.txt", "ours\n"))
        self.elsewhere("refs/heads/main", "a.txt", None)
        head = self.elsewhere(PULL, "a.txt", "ours\n", merge="refs/heads/main")
        self.lands(HOOK, "a.txt", body=body, headRefOid=head)

    def test_a_review_line_that_names_no_single_commit_is_refused(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        for named, text in (("no commit", "names 0 commits"), (f"{SHA}, {head}", "names 2 commits"), (SHA, "not a commit")):  # fmt: skip
            with self.subTest(named=named):
                self.refused(HOOK, body=MERGE.REVIEWED_EXAMPLE.format(named), headRefOid=head, text=text)

    def test_a_review_line_in_a_comment_a_code_block_or_a_quote_does_not_count(self) -> None:
        head = self.elsewhere(PULL, HOOK, "new\n")
        line = MERGE.REVIEWED_EXAMPLE.format(head)
        for body in (
            f"<!--\n{line}\n-->", f"<!-- open\n{line}", f"```\n{line}\n```", f"~~~~ text\n~~~\n{line}\n~~~~",
            f"````\n```\n{line}\n````", f"```\n{line}", f"- ```\n  {line}\n  ```", f"    {line}", f"\t{line}",
            f"<pre>\n{line}\n</pre>", f"> {line}", f"> said\n{line}",
        ):  # fmt: skip
            with self.subTest(body=body):
                self.refused(HOOK, body=body, headRefOid=head, text="its description has no review line")
        around = f"<!-- a -->\n```\ncode\n```\n> said\n\n{line}\n<!-- b -->"
        self.lands(HOOK, body=around, headRefOid=head)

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

    def test_the_code_of_origins_main_lands(self) -> None:
        self.main_holds_the_real_code()
        own = "import sys\nsys.exit('not the code of main')\n"
        for name in ("ship.py", "ship_merge.py", "repo/job_record.py", "agent/ship_merge.py", "land/json.py"):
            (self.main / "factory" / name).write_text(own)
        for name in ("subprocess.py", "ship_merge.py", "job_record.py", "main.tar"):
            (self.main / name).write_text(own)
        self.refuses_the_hook(PYTHONPATH=str(self.main))
        self.changes("www/a.html")
        done = self.lands_from_the_checkout(PYTHONPATH=str(self.main))
        self.assertEqual((done.returncode, len(self.merged())), (0, 1), done.stdout + done.stderr)

    def test_a_landing_reads_main_as_one_commit(self) -> None:
        self.main_holds_the_real_code()
        self.elsewhere("refs/heads/newer", MERGE.RISKY_CSV, "prefix,why\nother/,x\n")
        self.refuses_the_hook(GH_MEANWHILE="git fetch -q origin && git push -q origin origin/newer:main")

    def test_every_comparison_reads_the_commit_of_the_landing(self) -> None:
        began = git(self.main, "rev-parse", "HEAD")
        reviewed = self.elsewhere(PULL, "a.txt", "ours\n")
        newer = self.elsewhere("refs/heads/main", HOOK, "main's\n")
        head = self.elsewhere(PULL, "", "", merge="refs/heads/main")
        git(self.main, "fetch", "-q", "origin", f"+refs/heads/main:{MERGE.MAIN_REF}", PULL)
        commit = {"oid": newer, "messageHeadline": "work"}
        own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
        self.set(api_graphql=[own, {**own, "number": 6}])
        for at, shared, late in ((began, [newer], f"{HOOK} changed after"), (newer, [], "")):
            with self.subTest(at=at), unittest.mock.patch.dict(os.environ, HART_LAND_COMMIT=at):
                self.assertEqual(MERGE.mixed(self.main, 5), shared)
                said = MERGE.since_review(self.main, {**PR, "headRefOid": head}, reviewed)
                self.assertEqual(said[: len(late) or None], late)

    def test_a_landing_reads_this_repository(self) -> None:
        self.main_holds_the_real_code()
        mirror, stale = self.root / "mirror.git", self.root / "stale"
        git(self.root, "clone", "-q", "--bare", str(self.root / "origin.git"), str(mirror))
        git(self.root, "clone", "-q", str(mirror), str(stale))
        (stale / MERGE.RISKY_CSV).write_text("prefix,why\nother/,x\n")
        git(stale, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "other list")
        git(stale, "push", "-q", "origin", "HEAD:main")
        self.refuses_the_hook(GIT_DIR=str(stale / ".git"))

    def test_a_landing_reads_the_objects_as_committed(self) -> None:
        self.main_holds_the_real_code()
        other = self.root / "other.py"
        other.write_text("import sys\nsys.exit('not the code of main')\n")
        blob = git(self.main, "hash-object", "-w", str(other))
        git(self.main, "replace", git(self.main, "rev-parse", "HEAD:factory/ship_merge.py"), blob)
        self.refuses_the_hook()

    def test_the_copy_of_main_is_exact_and_its_exit_code_is_passed_on(self) -> None:
        self.main_holds_the_real_code()
        said = "import os, sys\nraw = open(__file__, 'rb').read()\n"
        said += "print(os.environ['HART_LAND_COMMIT'], sys.argv[1:], sys.flags.isolated, raw.count(b'\\r'), os.environ.get('GH_REPO'))\nsys.exit(7)\n"
        commit = self.elsewhere("refs/heads/main", "factory/ship.py", said)
        git(self.main, "config", "core.autocrlf", "true")
        done = self.lands_from_the_checkout(GH_REPO="o/other")
        self.assertEqual((done.returncode, done.stdout), (7, f"{commit} ['land', '--pr', '5'] 1 0 None\n"), done.stderr)

    def test_a_landing_not_started_by_make_land_is_refused(self) -> None:
        self.fails(MERGE.land, 5, text="start it with make land PR=N")

    def test_markdown_and_dependabot_outside_github_need_no_review_line(self) -> None:
        (self.main / MERGE.RISKY_CSV).write_text("prefix,why\n.claude/hooks/,hooks\n.github/workflows/,ci\n")
        git(self.main, "commit", "-qam", "list")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.lands(".claude/hooks/a b.md")
        bot, its = {"login": "app/dependabot"}, {"sha": SHA, "author": {"login": "dependabot[bot]"}, "m": "a\u2028b"}
        self.set(api_commits=[its])
        self.lands(".claude/hooks/x.py", author=bot)
        self.refused(".github/workflows/check.yml", author=bot, text="risky path(s) .github/workflows/check.yml")
        mine = {"sha": "b" * 40, "author": {"login": "me"}}
        for name, commits in (
            ("a person's commit", [mine, its]), ("no login", [{**mine, "author": None}, its]), ("no commit", []),
            ("not the head", [{**its, "sha": "b" * 40}]), ("no list", "not json"),
        ):  # fmt: skip
            with self.subTest(name=name):
                self.set(api_commits=commits)
                self.refused(".claude/hooks/x.py", author=bot, text="risky path(s) .claude/hooks/x.py")

    def test_an_incomplete_file_list_from_github_is_refused(self) -> None:
        moved = raw("www/b.html", old="www/a.html")
        self.lands(moved)
        self.refused(moved, changedFiles=2, text="GitHub listed 1 of the 2 files")
        for total in (None, "1", True):
            with self.subTest(total=total):
                self.refused(moved, changedFiles=total, text="GitHub gave no file count")
        self.refused(moved, changedFiles=3001, text="split the PR")
        self.refused({"message": "Not Found"}, text="cannot be read from GitHub")

    def test_the_risky_list_is_the_one_on_origins_main(self) -> None:
        listed = self.main / MERGE.RISKY_CSV
        listed.write_text("prefix,why\nother/,x\n")
        git(self.main, "commit", "-qam", "a list without the hooks")
        git(self.main, "branch", "origin/main")
        self.refused(HOOK, text="risky path(s)")

    def test_a_row_added_to_main_since_the_last_fetch_counts(self) -> None:
        for prefix, call in (("b/", lambda: self.fails(self.land, 5, text="risky path(s) b/x.py")),
                             ("c/", lambda: self.assertEqual("risky: true c/x.py\n", self.risky()))):  # fmt: skip
            self.elsewhere("refs/heads/main", MERGE.RISKY_CSV, f"prefix,why\n{prefix},new\n")
            self.changes(f"{prefix}x.py")
            call()

    def test_a_broken_risky_list_is_refused(self) -> None:
        hooks = ".claude/hooks/,hooks\n"
        for text in (
            "", "prefix,why\n", hooks, f'prefix,why\nb/,"open\n{hooks}', f'prefix,why\n"b/,x\n{hooks}c/",y\n',
            f"prefix,why\nb/\n{hooks}", f"prefix,why\nb/,\n{hooks}", f"prefix,why\n,x\n{hooks}",
            f"prefix,why\nb/,x,y\n{hooks}", f"prefix,why\n\n{hooks}",
        ):  # fmt: skip
            with self.subTest(text=text):
                self.elsewhere("refs/heads/main", MERGE.RISKY_CSV, text)
                self.refused("www/a.html", text="on origin/main cannot be read")
        for path in ('.claude/hooks/"', "'.claude/hooks/'"):
            with self.subTest(path=path):
                self.elsewhere("refs/heads/main", MERGE.RISKY_CSV, f"prefix,why\nb/,x\n{path},hooks\n")
                self.refused("www/a.html", text="line 3")
        git(self.root / "other", "rm", "-q", MERGE.RISKY_CSV)
        git(self.root / "other", "commit", "-qm", "gone")
        git(self.root / "other", "push", "-q", "origin", "HEAD:main")
        self.refused("www/a.html", text="on origin/main cannot be read")

    def risky(self) -> str:
        out = io.StringIO()
        os.chdir(self.main)
        with contextlib.redirect_stdout(out):
            self.assertEqual(SHIP.main(["risky", "--pr", "5"]), 0)
        return out.getvalue()

    def test_the_risky_command_prints_the_verdict_for_the_lane_workflow(self) -> None:
        for name, said in ((HOOK, f"risky: true {HOOK}\n"), ("www/a.html", "risky: false\n")):
            self.changes(name)
            self.assertEqual(self.risky(), said)

    def test_every_risky_prefix_matches_a_tracked_file(self) -> None:
        root = hartlib.root.REPO_ROOT
        with (root / MERGE.RISKY_CSV).open(encoding="utf-8", newline="") as f:
            prefixes = [r["prefix"] for r in csv.DictReader(f)]
        tracked = git(root, "ls-files").splitlines()
        self.assertEqual([], [p for p in prefixes if not any(t.startswith(p) for t in tracked)])
        pi_scripts = {
            "jmri/layouts/hart/scripts/speedmatch/drop_job.sh", "jmri/scripts/pull_tables_pi.sh",
            "ops/hart-ops/bin/pull_ops.sh", "ops/hart-ops/bin/pull_roster.sh",
        }  # fmt: skip
        self.assertLessEqual({MERGE.RISKY_CSV, *pi_scripts}, set(prefixes))

    def test_gh_never_merges_with_admin_or_squash_or_unmatched(self) -> None:
        for bad in (("--admin",), ("--squash",), ()):
            with self.assertRaises(SHIP.ShipError):
                SHIP.gh(self.main, "pr", "merge", "5", "--auto", "--merge", *bad)
        for bad in ("-X", "--method=PUT", "-XPUT", "--raw-field", "--field", "-f"):
            with self.assertRaises(SHIP.ShipError):
                SHIP.gh(self.main, "api", "repos/x/y/pulls/5/merge", bad, "PUT")
        with self.assertRaises(SHIP.ShipError):
            SHIP.gh(self.main, "api", "graphql", "-f", "query=mutation{mergePullRequest(input:{})}")

    def test_wait_ends_one_when_nothing_merged(self) -> None:
        self.pr(state="CLOSED")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 1)
        self.assertEqual(json.loads((self.root / "land/5.result").read_text())["code"], 1)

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

    def test_wait_green_fast_forwards_main_and_ends_zero(self) -> None:
        sha = self.land_a_change()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 0)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), sha)
        self.assertIn("main green", (self.root / "land/5.log").read_text())

    def test_an_ordinary_landing_of_a_site_change_keeps_its_lines_and_exit_codes(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.land(self.main, 5), 0)
            sha = self.land_a_change("www/x.html")
            self.set(api_repos=[raw("www/x.html")])
            self.assertEqual(MERGE.land_wait(self.main, 5), 0)
        lines = [
            "make land PR=5",
            f"auto-merge armed on #5 at {SHA[:12]}; GitHub merges once `check` passes: make land-wait PR=5",
            f"Merged #5: {sha}",
            "worktree: PR branch unknown, none removed",
            "main checkout: fast-forwarded 1 commit(s) to origin/main; build-times feed refreshed",
            "golden warm: skipped, golden_warm.py is missing",
            f"site deploy: deployed {sha[:12]} (owner decision D1222-2def)",
            f"land of #5 ended with exit 0: merged {sha}, main green",
        ]
        said = [ln for ln in out.getvalue().splitlines() if not ln.startswith("submodule pins: ")]  # why: none here
        self.assertEqual(said, lines)

    def armed(self, text: str = SHA) -> None:
        (self.root / "land").mkdir(exist_ok=True)
        (self.root / "land/5.armed").write_text(text + "\n")

    def test_an_armed_pr_that_changed_is_disarmed_and_does_not_merge(self) -> None:
        pushed, off = PR | {"headRefOid": "b" * 40}, {"autoMergeRequest": None}
        held = PR | {"labels": [{"name": "hold"}]}
        cases = (
            ("a push", SHA, [PR, pushed, pushed | off, pushed | off], 1, 1, "its head is bbbbbbbbbbbb"),
            ("a hold label", SHA, [PR, held, held | off, held | off], 1, 1, "it has the hold label"),
            ("a push, no record", "", [PR, pushed, pushed | off, pushed | off], 1, 1, "its head is bbbbbbbbbbbb"),
            ("a record that cannot be read", "\udcff", [PR, PR | off, PR | off], 1, 1, "unknown"),
            ("gh does not turn it off", SHA, [pushed] * 5, 5, 5, "gh pr merge 5 --disable-auto"),
            ("no change", SHA, [PR, PR | off, PR | off], 1, 0, "nothing merged: auto-merge is off\n"),
        )
        for name, record, reads, code, disarmed, text in cases:
            with self.subTest(name=name):
                self.calls.write_text("")
                self.armed(record) if record.isascii() else (self.root / "land/5.armed").write_bytes(b"\xff")
                if not record:
                    (self.root / "land/5.armed").unlink()
                with unittest.mock.patch.object(MERGE, "pr_data", side_effect=[dict(r) for r in reads]):
                    self.assertIn(text, self.wait(code))
                self.assertEqual(self.merged(), [["pr", "merge", "5", "--disable-auto"]] * disarmed)

    def test_a_new_make_land_during_the_wait_is_not_disarmed(self) -> None:
        pushed = PR | {"headRefOid": "b" * 40}
        for name, second in (("the read shows the new head", pushed), ("the read still shows the old head", PR)):
            self.armed()
            reads = [pushed | {"state": "CLOSED"}, pushed, second, PR]

            def read(*_: object, reads: list[dict] = reads) -> dict:
                if len(reads) == 3:
                    self.armed("b" * 40)
                return dict(reads.pop())

            with self.subTest(name=name), unittest.mock.patch.object(MERGE, "pr_data", side_effect=read):
                self.assertIn("nothing merged: it is closed\n", self.wait(1))
                self.assertEqual((self.merged(), reads), ([], []))

    def test_a_merge_of_what_make_land_did_not_check_is_said_and_the_rest_still_runs(self) -> None:
        for field, green in (({"headRefOid": "b" * 40}, True), ({"labels": [{"name": "hold"}]}, True), ({"headRefOid": "b" * 40}, False)):  # fmt: skip
            with self.subTest(field=field, green=green):
                self.armed()
                sha = self.land_a_change()
                self.set(pr=json.loads(json.loads(self.fake.read_text())["pr view"]) | field)
                if not green:
                    self.set(run_list=[{**RED[0], "headSha": sha}])
                said = self.wait(6 if green else 4)
                self.assertIn("PR #5 merged, but it", said)
                self.assertEqual("site deploy:" in said, green)
                git(self.main, "merge", "-q", "--ff-only", "origin/main")

    def test_a_head_that_cannot_be_written_down_is_not_armed(self) -> None:
        with unittest.mock.patch.object(MERGE, "put", side_effect=OSError("full")):
            self.fails(self.land, 5, text="its head could not be written down (full)")

    def test_the_merge_of_a_forks_pr_ends_no_lane_and_removes_no_worktree(self) -> None:
        jobs = MERGE.job_record
        self.land_a_change()
        pr = json.loads(json.loads(self.fake.read_text())["pr view"])
        body, at = "Lane: W1 of rerail\n", "2099-01-01T00:00:00Z"
        jobs.start("agent/claude/topic", ("rerail", "W1"), "t", {})
        jobs.save(jobs.read_all()[0][0] | {"pr": 5, "state": "review"})
        for field, state in (({}, "review"), ({"isCrossRepository": None}, "review"),
                             ({"isCrossRepository": True}, "review"), ({"isCrossRepository": False}, "merged")):  # fmt: skip
            ours = state == "merged"
            with self.subTest(field=field):
                named = {"body": body, "headRefName": "agent/claude/topic", "createdAt": at, "mergedAt": at}
                self.set(pr={**pr, **named, **field})
                with (
                    unittest.mock.patch.object(MERGE.ship_tidy, "sweep", return_value=[]) as sweep,
                    unittest.mock.patch.object(MERGE.ship_rows, "merge_event") as merged,
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(MERGE.land_wait(self.main, 5), 0)
                self.assertEqual([j["state"] for j in jobs.read_all()[0]], [state])
                self.assertEqual([c.args[1] for c in sweep.call_args_list], ["agent/claude/topic"] if ours else [])
                self.assertEqual(merged.call_args.args[2], body if ours else "")
        self.assertIn("isCrossRepository", MERGE.PR_FIELDS)

    def test_after_green_moves_the_pins_before_the_golden_warm_build(self) -> None:
        calls = unittest.mock.Mock()
        calls.update_pins.return_value = calls.warm_golden.return_value = "done"
        with (
            unittest.mock.patch.object(MERGE, "update_pins", calls.update_pins),
            unittest.mock.patch.object(MERGE.ship_tidy, "warm_golden", calls.warm_golden),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            MERGE.after_green(self.main, 5, SHA)
        call = unittest.mock.call
        self.assertEqual(calls.mock_calls, [call.update_pins(self.main), call.warm_golden(self.main)])

    def wait(self, code: int) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(MERGE.land_wait(self.main, 5), code)
        return out.getvalue()

    def test_a_site_change_whose_merge_did_not_end_green_goes_out_with_the_next_green_merge(self) -> None:
        pending = self.root / "deploy/pending"
        for code, files, held in (
            (4, ["www/x.html"], True), (5, ["www/x.html"], True), (4, [{"message": "Not Found"}], True),
            (4, ["a.txt", "www/tests/x.py"], False), (5, ["a.txt"], False),
        ):  # fmt: skip
            with self.subTest(code=code, files=files):
                sha = self.land_a_change()
                self.set(api_repos=[raw(f) if isinstance(f, str) else f for f in files])
                self.set(run_list=[{**RED[0], "headSha": sha}] if code == 4 else [])
                with unittest.mock.patch.object(MERGE, "REGISTER_WAIT", 0):
                    said = self.wait(code)
                self.assertEqual("site deploy: skipped" in said, held)
                self.assertNotIn("site deploy: deployed", said)
                self.assertEqual(pending.exists() and pending.read_text(), held and sha + "\n")
                git(self.main, "merge", "-q", "--ff-only", "origin/main")
                sha = self.land_a_change()
                self.set(api_repos=[raw("a.txt")])
                self.assertEqual(f"site deploy: deployed {sha[:12]}" in self.wait(0), held)
                self.assertFalse(pending.exists())

    def test_a_mark_that_cannot_be_written_does_not_stop_the_wait(self) -> None:
        sha = self.land_a_change()
        self.set(run_list=[{**RED[0], "headSha": sha}], api_repos=[raw("www/x.html")])
        (self.root / "deploy").write_text("a file, no folder")
        self.assertIn("site deploy: not kept for the next merge", self.wait(4))

    def test_a_file_list_that_hangs_or_is_odd_still_gives_the_result(self) -> None:
        sha = self.land_a_change()
        self.set(run_list=[{**RED[0], "headSha": sha}], api_repos=[raw("a.txt") | {"filename": None}])
        self.assertIn("files could not be read", self.wait(4))
        with unittest.mock.patch.object(MERGE, "gh", side_effect=SHIP.ShipError("slow")) as ran:
            MERGE.leave_site(self.main, 5, sha)
        self.assertEqual(ran.call_args.kwargs["timeout"], 120)
        self.assertEqual(json.loads((self.root / "land/5.result").read_text())["code"], 4)

    def test_site_deploy_failure_or_held_lock_keeps_the_change_pending(self) -> None:
        sha = self.land_a_change("www/x.html")
        self.set(api_repos=[raw("www/x.html")])
        git(self.main, "fetch", "-q", "origin", "main")
        git(self.main, "merge", "-q", "--ff-only", "origin/main")
        with unittest.mock.patch.dict(os.environ, {"DEPLOY_EXIT": "3"}):
            self.assertIn("another deploy holds the lock", MERGE.deploy_site(self.main, 5, sha, ["www/x.html"]))
        self.assertTrue((self.root / "deploy/pending").exists())
        self.assertIn("deployed", MERGE.deploy_site(self.main, 5, sha, []))
        self.assertFalse((self.root / "deploy/pending").exists())

    def test_fast_forward_refuses_a_dirty_file_and_names_its_full_path(self) -> None:
        self.land_a_change("b.txt")
        (self.main / "a.txt").write_text("dirty\n")
        self.assertIn("changes ['a.txt']", MERGE.fast_forward(self.main))

    def test_ready_default_file_list_keeps_the_first_unstaged_path(self) -> None:
        (self.tree / "a.txt").write_text("two\n")
        (self.tree / "n.txt").write_text("new\n")
        args = argparse.Namespace(files="", body_file="", msg_file="")
        self.assertEqual(SHIP.change_files(self.tree, args), ["a.txt", "n.txt"])

    def test_paths_after_a_double_dash_has_no_trailing_newline(self) -> None:
        self.assertEqual(SHIP.paths(self.tree, "ls-files", "--cached", "--", "a.txt"), ["a.txt"])

    def test_link_and_init_links_the_mirrors(self) -> None:
        (self.main / "media").mkdir()
        SHIP.link_and_init(self.tree, self.main)
        self.assertTrue((self.tree / "media").is_symlink())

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

    def test_sync_main_refuses_the_main_checkout_and_main(self) -> None:
        os.chdir(self.main)
        self.assertEqual(SHIP.main(["sync-main"]), 1)
        git(self.tree, "checkout", "-q", "--detach")
        code, text = self.sync()
        self.assertEqual(code, 1)
        self.assertIn("merges into a lane's branch only", text)

    def test_sync_main_conflict_continue_and_abort(self) -> None:
        self.diverge()
        code, text = self.sync()
        self.assertEqual((code, "a.txt" in text), (1, True))
        self.assertIn("a merge is in progress", self.sync()[1])
        code, text = self.sync("--continue")
        self.assertEqual((code, "a.txt" in text), (1, True))
        self.assertEqual(self.sync("--abort")[0], 0)
        self.assertEqual(self.sync("--abort")[0], 1)
        self.sync()
        (self.tree / "a.txt").write_text("both\n")
        self.assertEqual(self.sync("--continue")[0], 0)

    def test_sync_main_refuses_uncommitted_changes(self) -> None:
        (self.tree / "a.txt").write_text("edited\n")
        code, text = self.sync()
        self.assertEqual((code, "commit them first" in text), (1, True))

    def test_sync_main_continue_refuses_a_file_left_as_the_merge_stopped(self) -> None:
        git(self.main, "rm", "-q", "a.txt")
        git(self.main, "commit", "-qm", "main deletes it")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        (self.tree / "a.txt").write_text("tree\n")
        git(self.tree, "commit", "-qam", "tree edits it")
        self.assertEqual(self.sync()[0], 1)
        code, text = self.sync("--continue")
        self.assertEqual((code, "unchanged since the merge stopped" in text), (1, True))
        self.assertEqual(self.sync("--continue", "--keep", "a.txt")[0], 0)

    def test_sync_main_clean_merge(self) -> None:
        (self.main / "b.txt").write_text("b\n")
        git(self.main, "add", "b.txt")
        git(self.main, "commit", "-qm", "b")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(self.sync()[0], 0)
        self.assertTrue((self.tree / "b.txt").exists())


if __name__ == "__main__":
    unittest.main()
