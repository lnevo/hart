from __future__ import annotations

import contextlib
import csv
import functools
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(p / "tools/hartlib/src") for p in HERE.parents if (p / "tools/hartlib/src").is_dir()][:1]
sys.path[:0] = [str(HERE), str(HERE / "repo"), str(HERE / "audit")]
from hartlib.core.paths import main_checkout  # noqa: E402
from ship_base import ShipError, events_run, gh, git, paths, run, say  # noqa: E402
import job_record  # noqa: E402
import portal_inputs  # noqa: E402
import ship_locks  # noqa: E402
import ship_rows  # noqa: E402
import ship_tidy  # noqa: E402

RISKY_CSV = "factory/ci/risky_paths.csv"
MAIN_REF = "refs/remotes/origin/main"
FILE_CAP = 3000
REVIEWED = re.compile(r" {0,3}Reviewed:[ \t]*high\b.*?\b\d+[ \t]+findings?\b", re.I)
REVIEWED_EXAMPLE = "Reviewed: high (Codex, {}), 3 findings, all fixed"
COMMIT = re.compile(r"\b[0-9a-f]{7,40}\b")
HIDDEN = re.compile(r"<!--.*?(?:-->|\Z)|<pre\b.*?(?:</pre>|\Z)", re.I | re.S)
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)*(`{3,}(?!.*`)|~{3,})")
BOTS = ("app/dependabot", "dependabot[bot]")
FIX_BRANCH = "agent/claude/"
# why: the levels that stop merges; the rest, and Dependabot's, reach the owner as a notice (owner, 2026-12-31)
SERIOUS = '.[] | select((.rule.security_severity_level // .rule.severity) | IN("critical", "high", "error"))'
RED = ("failure", "cancelled", "timed_out", "startup_failure", "action_required")
FAILED = ("failure", "timed_out", "startup_failure")
MIX_QUERY = (
    "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){pullRequests(states:OPEN,first:100)"
    "{nodes{number author{login} commits(first:250){nodes{commit{oid messageHeadline parents{totalCount}}}}}}}}"
)
FROM_MAIN = re.compile(r"^Merge (?:remote-tracking )?branch '(?:origin/)?main'|^Merge origin/main\b")
PR_FIELDS = (
    "number,title,headRefName,state,baseRefName,headRefOid,isDraft,body,mergeable,mergeStateStatus,statusCheckRollup,labels,"
    "author,mergeCommit,autoMergeRequest,changedFiles,createdAt,mergedAt,closedAt,isCrossRepository"
)
RUNS = ("run", "list", "--workflow", "check.yml", "--branch", "main", "--event", "push")
RUN_FIELDS = "databaseId,status,conclusion,url,headSha"
SITE_SCRIPT = "www/scripts/deploy_hartrailroad.sh"
LOCK_HELD = 3
POLL, MERGE_WAIT, REGISTER_WAIT, RUN_WAIT, HEAD_WAIT = 5, 3600, 600, 3600, 90


def land_dir() -> Path:
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")


def put(path: Path, text: str) -> None:
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(text, encoding="utf-8")
    os.replace(part, path)


def note(number: int, text: str, stamp: bool = False) -> None:
    say(text)
    try:
        land_dir().mkdir(parents=True, exist_ok=True)
        with (land_dir() / f"{number}.log").open("a", encoding="utf-8") as log:
            log.write((time.strftime("%Y-%m-%d %H:%M:%S ") if stamp else "") + text + "\n")
    except OSError as exc:
        say(f"log not written: {exc}")


def finish(number: int, code: int, text: str) -> int:
    note(number, f"land of #{number} ended with exit {code}: {text}")
    try:
        (land_dir() / f"{number}.result").write_text(json.dumps({"code": code, "at": time.time()}), encoding="utf-8")
    except OSError as exc:
        say(f"result not written: {exc}")
    return code


def pr_data(repo: Path, number: int) -> dict:
    done = gh(repo, "pr", "view", str(number), "--json", PR_FIELDS, check=False)
    if done.returncode:
        raise ShipError(f"PR #{number} cannot be read: {done.stderr.strip()[-200:]}")
    try:
        return json.loads(done.stdout)
    except ValueError as exc:
        raise ShipError(f"PR #{number} cannot be read: {exc}") from exc


def pr_records(repo: Path, number: int) -> list[list[str]]:
    done = gh(repo, "api", f"repos/{{owner}}/{{repo}}/pulls/{number}/files", "--paginate", "--jq", ".[]", timeout=120)
    try:
        found = [json.loads(line) for line in done.stdout.split("\n") if line.strip()]
        return [[r["filename"], *filter(None, [r.get("previous_filename")])] for r in found]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ShipError(f"the files of PR #{number} cannot be read from GitHub: {exc!r}") from exc


def pr_files(repo: Path, number: int) -> list[str]:
    return [name for record in pr_records(repo, number) for name in record]


def held(pr: dict) -> bool:
    return "hold" in {label.get("name") for label in pr.get("labels") or []}


def check_state(pr: dict) -> tuple[str, str]:
    runs = [r for r in pr.get("statusCheckRollup") or [] if r.get("name") == "check"]

    def order(run: dict) -> tuple[bool, str]:
        pending = str(run.get("status")).upper() != "COMPLETED"  # why: its times may be empty or 0001-01-01
        return pending, str(run.get("startedAt") or "")

    newest = max(runs, key=order, default={})
    return str(newest.get("status") or "").upper(), str(newest.get("conclusion") or "").upper()


def main_runs(repo: Path, *extra: str, strict: bool = False) -> list[dict]:
    done = gh(repo, *RUNS, *extra, "--json", RUN_FIELDS, check=False)
    try:
        if done.returncode:
            raise ValueError(done.stderr.strip()[-200:])
        return json.loads(done.stdout)
    except ValueError as exc:
        if strict:
            raise ShipError(f"main's runs cannot be read: {exc}") from exc
        return []


def arm(repo: Path, number: int, sha: str) -> subprocess.CompletedProcess[str]:
    try:
        put(land_dir() / f"{number}.armed", sha + "\n")
    except OSError as exc:
        raise ShipError(f"PR #{number} is not armed: its head could not be written down ({exc})") from exc
    how = ("--auto", "--merge", "--match-head-commit", sha)
    return gh(repo, "pr", "merge", str(number), *how)


class Waits(ShipError):
    """Merges are stopped and another landing's session has the fix."""


def one_fixer(pr: dict, topic: str, why: str) -> None:
    """Merges are stopped: only the branch of the one job that fixes it goes on. The first landing stopped gets that
    job; every other one waits in land() for it."""
    if pr["headRefName"] == f"{FIX_BRANCH}{topic}":
        return
    try:
        held = job_record.claim(topic, why)
    except (OSError, ValueError) as exc:
        raise ShipError(f"{why}. Who fixes it cannot be read from the job records ({exc})") from exc
    if held:
        raise Waits(f"{why}. {held}")
    raise ShipError(f"{why}. {yours(topic)}, and run make land PR={pr['number']} again")


def yours(topic: str) -> str:
    return (
        f"The fix is this session's job {topic}, and only its branch merges until then: make wt TOPIC={topic} "
        "(or go on in that folder if it is there), make ready and make land it"
    )


def check_main_red(repo: Path, pr: dict) -> bool:
    """Whether this PR is the fix of a red main. False when main is green; stops any other PR while it is red."""
    runs = [r for r in main_runs(repo, "--limit", "10", strict=True) if r.get("status") == "completed"]
    last = next(iter(runs), {})
    if last.get("conclusion") not in RED:
        return False
    run = str(last.get("databaseId"))
    one_fixer(pr, f"main-red-{run}", f"main is red (run {run}, {last.get('url')})")
    return True


def open_alerts(repo: Path, kind: str, jq: str, ref: str = "") -> dict[str, tuple[str, str]]:
    """{number: (page, file)} of the alerts open on GitHub now, on main or on `ref`; it starts no scan and waits for none."""
    url = f"repos/{{owner}}/{{repo}}/{kind}/alerts?state=open&per_page=100" + (f"&ref={ref}" if ref else "")
    line = '"\\(.number) \\(.html_url) \\(.most_recent_instance.location.path)"'
    done = gh(repo, "api", url, "--paginate", "--jq", f"{jq} | {line}", check=False)
    if done.returncode:
        raise ShipError(f"the {kind} alerts cannot be read: {done.stderr.strip()[-200:]}")
    found = (row.split(" ", 2) for row in done.stdout.splitlines())
    return {number: (page, path) for number, page, path in found}


def check_alerts(repo: Path, pr: dict) -> None:
    if leaked := open_alerts(repo, "secret-scanning", ".[]"):
        raise ShipError(
            f"a password or key is on GitHub ({', '.join(page for page, _ in leaked.values())}): nothing merges until the owner has "
            "replaced it and closed the alert there"
        )
    ask = "Dismiss a false alarm only with the owner's word"
    if on_main := open_alerts(repo, "code-scanning", SERIOUS):
        number = min(on_main, key=int)  # why: one job at a time, the oldest alert first
        one_fixer(pr, f"codeql-{number}", f"main has an open CodeQL alert ({on_main[number][0]}; {ask.lower()})")
    # why: only the scan of this head counts; GitHub leaves an older scan's alerts open on the PR
    if not any(
        run.get("name") == "CodeQL" and run.get("conclusion") == "FAILURE" for run in pr.get("statusCheckRollup") or []
    ):
        return
    own, files = (
        open_alerts(repo, "code-scanning", SERIOUS, f"refs/pull/{pr['number']}/merge"),
        set(pr_files(repo, pr["number"])),
    )
    # why: the scan of a PR that only deletes lines lists the faults of files it did not touch
    if new := [page for number, (page, path) in own.items() if number not in on_main and path in files]:
        raise ShipError(f"CodeQL found a fault in PR #{pr['number']} ({', '.join(new)}): fix it there. {ask}")


def scan_main(repo: Path, branch: str) -> str:
    """Start CodeQL on main after a fix: its alert stays open, and merges stay stopped, until a scan of main."""
    if not branch.startswith(f"{FIX_BRANCH}codeql-"):
        return ""
    done = gh(repo, "workflow", "run", "codeql.yml", "--ref", "main", check=False)
    if done.returncode:
        return f"CodeQL scan of main: not started ({done.stderr.strip()[-200:]}); run gh workflow run codeql.yml"
    return "CodeQL scan of main: started; merges stay stopped until it closes the alert, about 4 minutes"


def mixed(repo: Path, number: int) -> list[str]:
    fields = ["-F", "owner={owner}", "-F", "name={repo}", "-f", f"query={MIX_QUERY}"]
    nodes = json.loads(gh(repo, "api", "graphql", *fields, "--jq", ".data.repository.pullRequests.nodes").stdout)

    def commits(pr: dict) -> set[str]:
        found = (c["commit"] for c in pr["commits"]["nodes"])
        own = (c for c in found if not (FROM_MAIN.search(c["messageHeadline"]) and c["parents"]["totalCount"] > 1))
        return {c["oid"] for c in own}

    own = next((p for p in nodes if p["number"] == number), None)
    if own is None:
        raise ShipError(f"gh does not list PR #{number} among the open PRs")
    others = [p for p in nodes if p is not own and (p.get("author") or {}).get("login") not in BOTS]
    shared = sorted({oid for p in others for oid in commits(p) & commits(own)})
    onto = ["git", "merge-base", "--is-ancestor"]
    return [o for o in shared if subprocess.run([*onto, o, main_commit()], cwd=repo, capture_output=True).returncode]


def main_commit() -> str:
    return os.environ.get("HART_LAND_COMMIT") or MAIN_REF


def fetch_main(repo: Path) -> None:
    git(repo, "fetch", "-q", "origin", f"+refs/heads/main:{MAIN_REF}")


def risky_prefixes(repo: Path) -> tuple[str, ...]:
    try:
        lines = git(repo, "show", f"{main_commit()}:{RISKY_CSV}").splitlines()
        head, *rows = [[f.strip() for f in next(csv.reader([line], strict=True))] for line in lines]
        if bad := [n for n, r in enumerate(rows, 2) if len(r) != 2 or not all(r) or set(r[0]) & set("\"'")]:
            raise ValueError(f"line {bad[0]} needs a path without a quote mark, and a reason")
        if head != ["prefix", "why"] or not rows:
            raise ValueError("it needs the header prefix,why and at least one row")
    except (ShipError, ValueError, csv.Error) as exc:
        raise ShipError(f"{RISKY_CSV} on origin/main cannot be read ({exc}): no PR merges until it can") from exc
    return tuple(prefix for prefix, _ in rows)


def by_bot(repo: Path, pr: dict) -> bool:
    """Whether Dependabot opened the PR and wrote every commit up to its head; no when GitHub does not say so."""
    if (pr.get("author") or {}).get("login") not in BOTS:
        return False
    url = f"repos/{{owner}}/{{repo}}/pulls/{pr['number']}/commits"
    done = gh(repo, "api", url, "--paginate", "--jq", ".[]", check=False)
    try:
        wrote = {c["sha"]: c["author"]["login"] for c in map(json.loads, filter(str.strip, done.stdout.split("\n")))}
    except (ValueError, KeyError, TypeError):
        return False
    return done.returncode == 0 and pr["headRefOid"] in wrote and set(wrote.values()) <= set(BOTS)


def risky_among(repo: Path, pr: dict, files: list[str]) -> list[str]:
    prefixes = risky_prefixes(repo)
    risky = [f for f in files if f.startswith(prefixes) and "/tests/" not in f and not f.endswith(".md")]
    return [f for f in risky if f.startswith(".github/")] if risky and by_bot(repo, pr) else risky


def risky_files(repo: Path, pr: dict) -> list[str]:
    number, total = pr["number"], pr.get("changedFiles")
    if type(total) is not int:
        raise ShipError(f"GitHub gave no file count for PR #{number}, so its file list cannot be checked: try again")
    if total > FILE_CAP:
        raise ShipError(f"PR #{number} changes {total} files and GitHub lists at most {FILE_CAP}: split the PR")
    records = pr_records(repo, number)
    if len(records) != total:
        raise ShipError(f"GitHub listed {len(records)} of the {total} files PR #{number} changes: try again")
    return risky_among(repo, pr, [name for record in records for name in record])


def review_lines(body: str) -> list[str]:
    found, fence, quote = [], "", False
    for line in HIDDEN.sub("<!---->", body).splitlines():
        if fence:
            fence = "" if re.fullmatch(rf"\s*{fence[0]}{{{len(fence)},}}\s*", line) else fence
        elif opened := FENCE.match(line):
            fence = opened[1]
        else:
            quote = bool(line.strip()) and (quote or line.lstrip().startswith(">"))
            found += [line] if not quote and REVIEWED.match(line) else []
    return found


def since_review(repo: Path, pr: dict, line: str) -> str:
    named, head = set(COMMIT.findall(line)), pr["headRefOid"]
    if len(named) != 1:
        return f"its review line names {len(named)} commits, not the one that was reviewed"
    sha = named.pop()
    done = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"{sha}^{{commit}}"], cwd=repo, capture_output=True, text=True
    )
    full = done.stdout.strip()
    if done.returncode or not full.startswith(sha):
        return f"its review line names {sha}, which is not a commit of this PR"
    merge = ["git", "merge-tree", "--write-tree", "-z", "--name-only", "--no-messages"]
    onto = git(repo, "merge-base", main_commit(), head)
    done = subprocess.run([*merge, full, onto], cwd=repo, capture_output=True, text=True)
    if done.returncode not in (0, 1):
        raise ShipError(f"{sha} cannot be compared with the head of PR #{pr['number']}: {done.stderr.strip()[-200:]}")
    tree, *clashes = done.stdout.strip("\0").split("\0")
    changed = paths(repo, "diff-tree", "-r", "--no-renames", "--name-only", tree, head)
    late = risky_among(repo, pr, sorted({*changed, *clashes}))
    return f"{' '.join(late)} changed after the reviewed commit {sha}" if late else ""


def refuse_unreviewed(repo: Path, pr: dict) -> None:
    risky = risky_files(repo, pr)
    if not risky:
        return
    why = "its description has no review line (one in a comment, a code block or a quote does not count)"
    if lines := review_lines(pr.get("body") or ""):
        git(repo, "fetch", "-q", "origin", f"refs/pull/{pr['number']}/head")
        gaps = [since_review(repo, pr, line) for line in lines]
        if "" in gaps:
            return
        why = gaps[-1]
    raise ShipError(
        f"PR #{pr['number']} changes risky path(s) {' '.join(risky)} and {why}: have the head checked by a high review "
        "(the lane workflow, /code-review high or Codex; after fixes, a check of the fixes), then the description needs "
        f"a line that names the commit checked last, like '{REVIEWED_EXAMPLE.format(pr['headRefOid'][:12])}'"
    )


def print_risky(repo: Path, number: int) -> int:
    fetch_main(repo)
    risky = risky_files(repo, pr_data(repo, number))
    say(f"risky: {'true' if risky else 'false'} {' '.join(risky)}".rstrip())
    return 0


def pr_at_tip(repo: Path, number: int) -> dict:
    """The PR, once GitHub shows it at the commit its branch is at: after a push it can show the one before for a while."""
    end, told = time.monotonic() + HEAD_WAIT, False
    while True:
        pr = pr_data(repo, number)
        if pr.get("state") != "OPEN" or pr.get("isCrossRepository"):
            return pr
        tip = next(iter(git(repo, "ls-remote", "origin", f"refs/heads/{pr['headRefName']}").split()), "")
        head = str(pr.get("headRefOid") or "")
        if tip in ("", head):
            return pr
        shown = f"GitHub still shows PR #{number} at {head[:12]}, and its branch is at {tip[:12]}"
        if time.monotonic() > end:
            raise ShipError(f"{shown}: nothing armed; run make land PR={number} again in a minute")
        if not told:
            say(f"{shown}: waiting for GitHub to catch up")
            told = True
        time.sleep(POLL)


def landable(repo: Path, number: int) -> dict:
    """The PR, once nothing but a draft's running check stands in the way of its landing."""
    pr = pr_at_tip(repo, number)
    sha = pr.get("headRefOid", "")
    if pr.get("state") != "OPEN" or pr.get("baseRefName") != "main" or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ShipError(f"PR #{number} is {pr.get('state')} into {pr.get('baseRefName')}: only an open PR into main")
    if held(pr):
        raise ShipError(f"PR #{number} is held: remove the label only on a recorded owner decision")
    if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
        raise ShipError(
            f"PR #{number} conflicts with main; run make sync-main PR={number}, then make ready PR={number}"
        )
    if not check_main_red(repo, pr):  # why: a red main goes first, or its fix and an alert's would wait for each other
        check_alerts(repo, pr)
    if shared := mixed(repo, number):
        raise ShipError(f"PR #{number} carries commits of another open PR: {', '.join(o[:12] for o in shared)}")
    refuse_unreviewed(repo, pr)
    if pr.get("mergeStateStatus") == "BEHIND":
        gh(repo, "pr", "update-branch", str(number))
        raise ShipError(f"PR #{number} was behind main and is updated: run make land again when the check is green")
    return pr


def draft_waits(pr: dict) -> bool:
    if not pr.get("isDraft") or pr.get("state") != "OPEN":
        return False
    status, conclusion = check_state(pr)
    if status == "COMPLETED" and conclusion != "SUCCESS":
        raise ShipError(f"PR #{pr['number']} is a draft and its check ended {conclusion}: fix it and run make ready")
    return status != "COMPLETED"


def await_check(repo: Path, number: int) -> None:
    say(f"PR #{number} is a draft: waiting for its check, then it lands")
    end, fails = time.monotonic() + MERGE_WAIT, 0
    while True:
        try:
            pr, fails = pr_data(repo, number), 0
        except ShipError:
            fails += 1
            if fails >= 5:
                raise
        else:
            if not draft_waits(pr):
                return
        if time.monotonic() > end:
            raise ShipError(f"PR #{number} is a draft and its check did not end within the hour")
        time.sleep(POLL)


def once_fixed(repo: Path, number: int) -> dict:
    """landable(), after the job of another session has fixed what stops all merges."""
    end, told = time.monotonic() + MERGE_WAIT, ""
    while True:
        try:
            return landable(repo, number)
        except Waits as exc:
            if time.monotonic() > end:
                raise ShipError(f"{exc}. Not fixed within the hour: run make land PR={number} again") from exc
            if str(exc) != told:
                say(told := str(exc))
                say(f"PR #{number} waits and lands by itself once that is done")
        time.sleep(POLL * 6)


def land(repo: Path, number: int) -> int:
    if not re.fullmatch(r"[0-9a-f]{40}", os.environ.get("HART_LAND_COMMIT", "")):
        raise ShipError("a landing runs origin/main's code: start it with make land PR=N")
    while draft_waits(
        pr := once_fixed(repo, number)
    ):  # why: the PR and main may change in the wait, so all is read again
        await_check(repo, number)
    sha = pr["headRefOid"]
    (land_dir() / f"{number}.result").unlink(missing_ok=True)
    note(number, f"make land PR={number}", stamp=True)
    if pr.get("isDraft"):
        gh(repo, "pr", "ready", str(number))
        note(number, f"PR #{number} marked ready")
    arm(repo, number, sha)
    note(
        number,
        f"auto-merge armed on #{number} at {sha[:12]}; GitHub merges once `check` passes",
    )
    return 0


def event(kind: str, text: str, **fields: object) -> str:
    try:
        done = events_run(kind, text, fields)
    except subprocess.TimeoutExpired as exc:  # why: a hung events.py must not hold a landing
        done = subprocess.CompletedProcess(exc.cmd, 1, "", f"no answer in {exc.timeout:.0f} s")
    return text if done.returncode == 0 else f"{text} (event not written: {done.stderr.strip()[-120:]})"


def starts_red(repo: Path, red: dict) -> bool:
    if red.get("conclusion") not in FAILED:
        return False
    streak = []
    for r in main_runs(repo, "--limit", "20"):
        if r.get("conclusion") == "success":
            break
        if r.get("conclusion") in FAILED:
            streak.append(r)
    return not streak or streak[-1].get("databaseId") == red.get("databaseId")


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
        changed = [e[3:] for e in paths(main, "status", "--porcelain", "--untracked-files=no")]
        busy = [n for n in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD")
                if (main / git(main, "rev-parse", "--git-path", n)).exists()]  # fmt: skip
        if branch != "main" or changed or busy:
            return f"main checkout: not fast-forwarded: on {branch or 'a detached HEAD'}, changes {changed[:3]}, {busy}"
        git(main, "fetch", "-q", "--no-recurse-submodules", "origin", "main")
        ahead, behind = git(main, "rev-list", "--left-right", "--count", "HEAD...origin/main").split()
        if int(ahead):
            return f"main checkout: not fast-forwarded: it has {ahead} commit(s) not on origin/main"
        if int(behind):
            git(main, "merge", "-q", "--ff-only", "origin/main")
        return f"main checkout: fast-forwarded {behind} commit(s) to origin/main"
    except ShipError as exc:
        return f"main checkout: not fast-forwarded ({str(exc).splitlines()[0]})"


def on_site(repo: Path, files: list[str]) -> bool:
    return bool(portal_inputs.deploy_inputs(repo, files))


def deploy_state() -> Path:
    return Path(os.environ.get("HART_DEPLOY_STATE") or Path.home() / ".cache/hart/auto-deploy")


def hold_site(sha: str, why: str) -> str:
    state = deploy_state()
    state.mkdir(parents=True, exist_ok=True)
    (state / "pending").write_text(sha + "\n")
    return f"site deploy: skipped, {why}; the next green merge deploys it, or run make deploy-site"


def leave_site(repo: Path, number: int, sha: str) -> None:
    try:
        why = "main's run did not end green" if on_site(repo, pr_files(repo, number)) else ""
    except (ShipError, OSError, ValueError, AttributeError, TypeError):
        why = "the PR's changed files could not be read"
    try:
        if why:
            note(number, hold_site(sha, why))
    except OSError as exc:
        note(number, f"site deploy: not kept for the next merge ({exc}); run make deploy-site if the site is due")


def deploy_site(main: Path, number: int, sha: str, files: list[str] | None) -> str:
    state = deploy_state()
    pending, failed = state / "pending", state / "failed"
    hold = functools.partial(hold_site, sha)

    if files is None:
        return hold("the PR's changed files could not be read")
    if not on_site(main, files) and not pending.exists():
        return "site deploy: nothing the site build reads changed"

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
        return f"site deploy: deployed {sha[:12]}"
    if code == LOCK_HELD:
        return hold(f"another deploy holds the lock ({tail})")
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=main, capture_output=True)
    if git(main, "rev-parse", "origin/main") != sha:
        return hold(f"origin/main moved past {sha[:12]} during the deploy (exit {code}: {tail})")
    pending.unlink(missing_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    failed.write_text(sha + "\n")
    text = f"The website deploy after PR #{number} failed on {sha[:12]} (exit {code}: {tail[-200:]}). It is not retried on that commit: run {SITE_SCRIPT} by hand once the cause is fixed."
    return f"site deploy: FAILED; {event('notice', text, trigger='site-deploy-failed', key=f'site-deploy-failed:{sha}', pr=number)}"


def armed_head(number: int) -> str:
    try:
        return (land_dir() / f"{number}.armed").read_text(encoding="utf-8").strip() or "unknown (empty)"
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as exc:
        return f"unknown ({exc})"


def strayed(pr: dict, armed: str) -> str:
    """How an armed PR differs from the one make land checked, or an empty string."""
    head = str(pr.get("headRefOid") or "")
    if held(pr):
        return "it has the hold label"
    return f"its head is {head[:12]}, and make land checked {armed[:12]}" if head != armed else ""


def await_merge(repo: Path, number: int) -> tuple[dict, int, str]:
    """(the PR, 0 merged or the exit code, why); a merge of something make land did not check is 0 with a why."""
    began, off, fails, tries, first = time.monotonic(), 0, 0, 0, ""
    while True:
        armed = armed_head(number)
        try:
            pr, fails = pr_data(repo, number), 0
        except ShipError as exc:
            fails += 1
            if fails >= 5:
                return (
                    {},
                    5,
                    f"the PR could not be read five times in a row ({str(exc).splitlines()[0]}); auto-merge may still be armed",
                )
            time.sleep(POLL)
            continue
        if armed_head(number) != armed:  # why: make land armed anew during the read, which may show the old head
            time.sleep(POLL)
            continue
        if not first and not armed:
            note(number, f"make land wrote down no head of #{number} here: a push from now on counts as a change")
        first = first or str(pr.get("headRefOid") or "")
        stray = strayed(pr, armed or first)
        if pr["state"] == "MERGED":
            return pr, 0, stray
        if stray and pr["state"] == "OPEN" and pr.get("autoMergeRequest"):
            done = gh(repo, "pr", "merge", str(number), "--disable-auto", check=False)
            tries += 1
            if tries >= 5:
                said = f"auto-merge is still on ({done.stderr.strip()[-120:]}): run gh pr merge {number} --disable-auto"
                return pr, 5, f"{stray}; {said}"
            time.sleep(POLL)
            continue
        conclusion = check_state(pr)[1]
        off = off + 1 if pr["state"] == "OPEN" and not pr.get("autoMergeRequest") else 0
        why = (
            "it is closed" if pr["state"] == "CLOSED" else "auto-merge is off" if off >= 2
            else f"its check ended {conclusion}" if conclusion in ("FAILURE", "TIMED_OUT") else ""
        )  # fmt: skip
        if why:
            return pr, 1, f"nothing merged: {why}" + (f"; {stray}: run make land again" if stray else "")
        if time.monotonic() - began > MERGE_WAIT:
            return pr, 5, "not merged within the hour; auto-merge may still be armed"
        time.sleep(POLL)


def update_pins(main: Path) -> str:
    try:
        there = [name for name in ship_tidy.SUBMODULES if (main / name / ".git").exists()]
        kept = {name: why for name in there if (why := ship_locks.pin_kept(functools.partial(git, main), name))}
        if move := [name for name in ship_tidy.SUBMODULES if name not in kept]:
            run(main, "git", "submodule", "update", "--init", "-q", "--", *move, timeout=120)
    except ShipError as exc:
        return f"submodule pins: not updated ({str(exc).splitlines()[0]}); the next landing tries again"
    return f"submodule pins: left alone, {'; '.join(kept.values())}" if kept else "submodule pins: updated"


def clear_worktree(repo: Path, branch: str) -> str:
    """What became of the merged PR's worktree; the hourly sweep takes one that this runs inside."""
    if not branch:
        return "worktree: PR branch unknown, none removed"
    try:
        return "; ".join(ship_tidy.sweep(repo, branch))
    except (ShipError, OSError, subprocess.SubprocessError) as exc:
        return f"worktree: not removed ({str(exc).splitlines()[0]})"


def after_green(repo: Path, number: int, sha: str) -> None:
    main = main_checkout(repo)
    note(number, fast_forward(main))
    try:
        note(number, update_pins(main))
        note(number, ship_tidy.warm_golden(main))
    except (ShipError, OSError, subprocess.SubprocessError) as exc:
        note(number, f"housekeeping after the merge: stopped ({str(exc).splitlines()[0]})")
    try:
        files = pr_files(repo, number)
    except ShipError:
        files = None
    try:
        note(number, deploy_site(main, number, sha, files))
    except (ShipError, OSError) as exc:
        note(number, f"site deploy: not run ({str(exc).splitlines()[0]}); run make deploy-site if the site is due")


def land_wait(repo: Path, number: int) -> int:
    pr, code, why = await_merge(repo, number)
    if pr.get("isCrossRepository") is False:
        job_record.from_github([pr])
    else:  # why: a fork's branch name and Lane line name no lane here
        pr |= {"headRefName": "", "body": ""}
    if code:
        return finish(number, code, why)
    sha = (pr.get("mergeCommit") or {}).get("oid", "")
    note(number, f"Merged #{number}: {sha}")
    if why:
        note(number, f"PR #{number} merged, but {why}: look at what make land did not check")
    ship_rows.landed(number)
    ship_rows.merge_event(number, sha, pr.get("body", ""))
    note(number, clear_worktree(repo, pr.get("headRefName", "")))
    if said := scan_main(repo, pr.get("headRefName", "")):
        note(number, said)
    code, red = watch_main(repo, sha)
    if code:
        leave_site(repo, number, sha)
    if code == 5:
        return finish(number, 5, f"merged {sha}, main's push run not watched to the end")
    if code == 4:
        if starts_red(repo, red):
            text = f"main's check failed on run {red.get('databaseId')} ({red.get('url')}) after PR #{number} merged: main needs a fix before more merges (PR #{number} fixes forward or one PR reverts it)."
            key = f"main-red:{red.get('databaseId')}"
            say(
                f"owner notice already raised for {key}"
                if ship_rows.noticed(key)
                else event("notice", text, trigger="main-red", key=key, pr=number)
            )
            topic = f"main-red-{red.get('databaseId')}"
            with contextlib.suppress(OSError, ValueError):  # why: the next landing it stops gets the job then
                note(number, job_record.claim(topic, f"main is red after PR #{number} merged") or yours(topic))
        return finish(number, 4, f"merged {sha}, main red")
    after_green(repo, number, sha)
    return finish(number, 6 if why else 0, f"merged {sha}, main green" + (f", but {why}" if why else ""))
