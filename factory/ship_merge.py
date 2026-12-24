from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(p / "tools/hartlib/src") for p in HERE.parents if (p / "tools/hartlib/src").is_dir()][:1]
sys.path.insert(0, str(HERE))
from hartlib.core.paths import main_checkout  # noqa: E402
from ship_base import PY, ShipError, gh, git, job_line, paths, run, say  # noqa: E402

WORD = "highball"
RISKY_CSV = "factory/agent/risky_paths.csv"
REVIEWED = re.compile(r"^[ \t]*Reviewed:.*?\b\d+[ \t]+findings?\b", re.I | re.M)
BOTS = ("app/dependabot", "dependabot[bot]")
FIX_TITLE = "Fixes main red:"
RED = ("failure", "cancelled", "timed_out")
MIX_QUERY = (
    "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){pullRequests(states:OPEN,first:100)"
    "{nodes{number author{login} commits(first:250){nodes{commit{oid messageHeadline}}}}}}}"
)
FROM_MAIN = re.compile(r"^Merge (?:remote-tracking )?branch '(?:origin/)?main'|^Merge origin/main\b")
PR_FIELDS = (
    "number,title,state,baseRefName,headRefOid,isDraft,body,mergeable,mergeStateStatus,statusCheckRollup,labels,"
    "author,mergeCommit,autoMergeRequest"
)
RUNS = ("run", "list", "--workflow", "check.yml", "--branch", "main", "--event", "push")
RUN_FIELDS = "databaseId,status,conclusion,url,headSha"
FEED = "www/admin/data/build-times.json"
FEED_SCRIPT = "www/scripts/build_times_feed.py"
SITE_SCRIPT = "www/scripts/deploy_hartrailroad.sh"
LOCK_HELD = 3
POLL, MERGE_WAIT, REGISTER_WAIT, RUN_WAIT = 15, 3600, 600, 3600


def land_dir() -> Path:
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")


def note(number: int, text: str, stamp: bool = False) -> None:
    say(text)
    try:
        land_dir().mkdir(parents=True, exist_ok=True)
        with (land_dir() / f"{number}.log").open("a", encoding="utf-8") as log:
            log.write((time.strftime("%Y-%m-%d %H:%M:%S ") if stamp else "") + text + "\n")
    except OSError as exc:
        say(f"log not written: {exc}")


def finish(number: int, code: int, text: str) -> int:
    note(number, f"{WORD} of #{number} ended with exit {code}: {text}")
    try:
        (land_dir() / f"{number}.result").write_text(json.dumps({"code": code, "at": time.time()}), encoding="utf-8")
    except OSError as exc:
        say(f"result not written: {exc}")
    return code


def pr_data(repo: Path, number: int) -> dict:
    done = gh(repo, "pr", "view", str(number), "--json", PR_FIELDS, check=False)
    if done.returncode:
        raise ShipError(f"PR #{number} cannot be read: {done.stderr.strip()[-200:]}")
    return json.loads(done.stdout)


def pr_files(repo: Path, number: int) -> list[str]:
    jq = ".[] | .filename, (.previous_filename // empty)"
    return gh(repo, "api", f"repos/{{owner}}/{{repo}}/pulls/{number}/files", "--paginate", "--jq", jq).stdout.split()


def check_state(pr: dict) -> tuple[str, str]:
    runs = [r for r in pr.get("statusCheckRollup") or [] if r.get("name") == "check"]
    newest = max(runs, key=lambda r: str(r.get("completedAt") or r.get("startedAt") or ""), default={})
    return str(newest.get("status") or "").upper(), str(newest.get("conclusion") or "").upper()


def main_runs(repo: Path, *extra: str) -> list[dict]:
    done = gh(repo, *RUNS, *extra, "--json", RUN_FIELDS, check=False)
    return json.loads(done.stdout) if done.returncode == 0 else []


def mixed(repo: Path, number: int) -> list[str]:
    fields = ["-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={MIX_QUERY}"]
    nodes = json.loads(gh(repo, "api", "graphql", *fields, "--jq", ".data.repository.pullRequests.nodes").stdout)

    def commits(pr: dict) -> set[str]:
        found = (c["commit"] for c in pr["commits"]["nodes"])
        return {c["oid"] for c in found if not FROM_MAIN.search(c["messageHeadline"])}

    own = next((p for p in nodes if p["number"] == number), None)
    if own is None:
        raise ShipError(f"gh does not list PR #{number} among the open PRs")
    others = [p for p in nodes if p is not own and (p.get("author") or {}).get("login") not in BOTS]
    shared = sorted({oid for p in others for oid in commits(p) & commits(own)})
    git(repo, "fetch", "-q", "origin", "main")
    onto = ["git", "merge-base", "--is-ancestor"]
    return [o for o in shared if subprocess.run([*onto, o, "origin/main"], cwd=repo, capture_output=True).returncode]


def warn_unreviewed(repo: Path, pr: dict) -> None:
    try:
        with (repo / RISKY_CSV).open(encoding="utf-8", newline="") as f:
            prefixes = tuple(r["prefix"].strip() for r in csv.DictReader(f) if (r.get("prefix") or "").strip())
    except (OSError, KeyError, csv.Error) as exc:
        raise ShipError(f"{RISKY_CSV} cannot be read ({exc}): no PR merges until it can") from exc
    bot = (pr.get("author") or {}).get("login") in BOTS
    risky = [
        f
        for f in pr_files(repo, pr["number"])
        if f.startswith(prefixes) and (not f.endswith(".md") or f.startswith(".claude/agents/"))
        and (not bot or f.startswith(".github/"))
    ]  # fmt: skip
    if risky and not REVIEWED.search(pr.get("body") or ""):
        say(f"WARNING: risky path(s) {' '.join(risky[:5])} and no 'Reviewed: ... N findings' line in the PR body")


def highball(repo: Path, number: int) -> int:
    pr = pr_data(repo, number)
    sha = pr.get("headRefOid", "")
    if pr.get("state") != "OPEN" or pr.get("baseRefName") != "main" or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ShipError(f"PR #{number} is {pr.get('state')} into {pr.get('baseRefName')}: only an open PR into main")
    if "hold" in {label.get("name") for label in pr.get("labels") or []}:
        raise ShipError(f"PR #{number} is held: remove the label only on a recorded owner decision")
    if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
        raise ShipError(
            f"PR #{number} conflicts with main; run make sync-main2 PR={number}, then make ready2 PR={number}"
        )
    last = next(iter(main_runs(repo, "--limit", "1")), {})
    if last.get("conclusion") in RED and last.get("status") == "completed" and not pr["title"].startswith(FIX_TITLE):
        raise ShipError(
            f"main is red (run {last.get('databaseId')}, {last.get('url')}): only a PR titled '{FIX_TITLE} ...' merges"
        )
    if shared := mixed(repo, number):
        raise ShipError(f"PR #{number} carries commits of another open PR: {', '.join(o[:12] for o in shared)}")
    warn_unreviewed(repo, pr)
    if pr.get("mergeStateStatus") == "BEHIND":
        gh(repo, "pr", "update-branch", str(number))
        raise ShipError(f"PR #{number} was behind main and is updated: run make {WORD} again when the check is green")
    if pr.get("isDraft") and check_state(pr) != ("COMPLETED", "SUCCESS"):
        raise ShipError(f"PR #{number} is a draft and its check has not passed; run make {WORD} again once it has")
    (land_dir() / f"{number}.result").unlink(missing_ok=True)
    note(number, f"make land PR={number} (make {WORD})", stamp=True)
    if pr.get("isDraft"):
        gh(repo, "pr", "ready", str(number))
        note(number, f"PR #{number} marked ready")
    gh(repo, "pr", "merge", str(number), "--auto", "--merge", "--match-head-commit", sha)
    note(
        number,
        f"auto-merge armed on #{number} at {sha[:12]}; GitHub merges once `check` passes: make {WORD}-wait PR={number}",
    )
    return 0


def notice(text: str, trigger: str, key: str, number: int) -> str:
    argv = [PY, str(HERE / "agent/events.py"), "notice", text, f"trigger={trigger}", f"key={key}", f"pr={number}"]
    done = subprocess.run(argv, capture_output=True, text=True)
    return text if done.returncode == 0 else f"{text} (notice not written: {done.stderr.strip()[-120:]})"


def watch_main(repo: Path, sha: str) -> tuple[int, dict]:
    start, seen = time.monotonic(), 0.0
    while True:
        mine = [r for r in main_runs(repo, "--commit", sha) if r.get("headSha") == sha]
        run = max(mine, key=lambda r: int(r.get("databaseId", 0)), default={})
        if run.get("status") == "completed":
            return (0 if run.get("conclusion") == "success" else 4), run
        seen = seen or (time.monotonic() if run else 0.0)
        if time.monotonic() - (seen or start) > (RUN_WAIT if seen else REGISTER_WAIT):
            return 5, run
        time.sleep(POLL)


def fast_forward(main: Path) -> str:
    try:
        branch = git(main, "branch", "--show-current")
        changed = [e[3:] for e in paths(main, "status", "--porcelain", "--untracked-files=no") if e[3:] != FEED]
        busy = [n for n in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD")
                if (main / git(main, "rev-parse", "--git-path", n)).exists()]  # fmt: skip
        if branch != "main" or changed or busy:
            return f"main checkout: not fast-forwarded: on {branch or 'a detached HEAD'}, changes {changed[:3]}, {busy}"
        git(main, "fetch", "-q", "--no-recurse-submodules", "origin", "main")
        ahead, behind = git(main, "rev-list", "--left-right", "--count", "HEAD...origin/main").split()
        if int(ahead):
            return f"main checkout: not fast-forwarded: it has {ahead} commit(s) not on origin/main"
        if int(behind):
            if git(main, "status", "--porcelain", "--untracked-files=no", "--", FEED):
                git(main, "checkout", "-q", "--", FEED)
            git(main, "merge", "-q", "--ff-only", "origin/main")
        if (main / FEED_SCRIPT).is_file():
            run(main, PY, FEED_SCRIPT, timeout=300)
        return f"main checkout: fast-forwarded {behind} commit(s) to origin/main; build-times feed refreshed"
    except ShipError as exc:
        return f"main checkout: not fast-forwarded ({str(exc).splitlines()[0]})"


def deploy_site(main: Path, number: int, sha: str, files: list[str]) -> str:
    state = Path(os.environ.get("HART_DEPLOY_STATE") or Path.home() / ".cache/hart/auto-deploy")
    pending, failed = state / "pending", state / "failed"
    if not [f for f in files if f.startswith("www/") and "/tests/" not in f] and not pending.exists():
        return "site deploy: nothing under www/ changed"

    def hold(why: str) -> str:
        state.mkdir(parents=True, exist_ok=True)
        pending.write_text(sha + "\n")
        return f"site deploy: skipped, {why}; the next green merge deploys it, or run make deploy-site"

    head = git(main, "rev-parse", "HEAD")
    if head != sha or git(main, "rev-parse", "origin/main") != sha:
        return hold(f"the main checkout is at {head[:12]}, not {sha[:12]}")
    if failed.exists() and failed.read_text().strip() == sha:
        return f"site deploy: skipped, it already failed on {sha[:12]} (owner notice sent); not retried"
    try:
        done = subprocess.run(["bash", str(main / SITE_SCRIPT)], cwd=main, capture_output=True, text=True, timeout=1800)
        code, tail = done.returncode, ((done.stderr or done.stdout).strip().splitlines() or [""])[-1]
    except (OSError, subprocess.SubprocessError) as exc:
        code, tail = -1, str(exc)
    if code == 0:
        pending.unlink(missing_ok=True)
        return f"site deploy: deployed {sha[:12]} (owner decision D1222-2def)"
    if code == LOCK_HELD:
        return hold(f"another deploy holds the lock ({tail})")
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=main, capture_output=True)
    if git(main, "rev-parse", "origin/main") != sha:
        return hold(f"origin/main moved past {sha[:12]} during the deploy (exit {code}: {tail})")
    pending.unlink(missing_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    failed.write_text(sha + "\n")
    text = f"The website deploy after PR #{number} failed on {sha[:12]} (exit {code}: {tail[-200:]}). It is not retried on that commit: run {SITE_SCRIPT} by hand once the cause is fixed."
    return f"site deploy: FAILED; {notice(text, 'site-deploy-failed', f'site-deploy-failed:{sha}', number)}"


def highball_wait(repo: Path, number: int) -> int:
    began, off = time.monotonic(), 0
    while (pr := pr_data(repo, number))["state"] != "MERGED":
        conclusion = check_state(pr)[1]
        off = off + 1 if pr["state"] == "OPEN" and not pr.get("autoMergeRequest") else 0
        why = (
            "it is closed" if pr["state"] == "CLOSED" else "auto-merge is off" if off >= 2
            else f"its check ended {conclusion}" if conclusion in ("FAILURE", "TIMED_OUT") else ""
        )  # fmt: skip
        if why:
            return finish(number, 1, f"nothing merged: {why}")
        if time.monotonic() - began > MERGE_WAIT:
            return finish(number, 5, "not merged within the hour; auto-merge may still be armed")
        time.sleep(POLL)
    sha = (pr.get("mergeCommit") or {}).get("oid", "")
    note(number, f"Merged #{number}: {sha}")
    code, red = watch_main(repo, sha)
    if code == 5:
        return finish(number, 5, f"merged {sha}, main's push run not watched to the end")
    if code == 4:
        text = f"main's check failed on run {red.get('databaseId')} ({red.get('url')}) after PR #{number} merged: main needs a fix before more merges (PR #{number} fixes forward or one PR reverts it)."
        say(notice(text, "main-red", f"main-red:{red.get('databaseId')}", number))
        return finish(number, 4, f"merged {sha}, main red")
    main = main_checkout(repo)
    note(number, fast_forward(main))
    job_line(number, "done")
    note(number, deploy_site(main, number, sha, pr_files(repo, number)))
    return finish(number, 0, f"merged {sha}, main green")
