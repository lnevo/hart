from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ready_text import (
    PrText,
    PrView,
    ReadyError,
    Request,
    check_update,
    pr_body,
    pr_text,
    without_unpushed_update,
)
from ready_tools import (
    BASE_KEY,
    BRANCH,
    Failures,
    Step,
    Tools,
    box_down,
    git,
    is_ancestor,
    load,
    on_mac,
    read_log,
    remote_event,
    runnable,
)

PASS_LINE = "ALL PASSED"
CHECK_NAME = "check"
CHECK_FAILED = ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE")
PROCESS_DIRS = ("factory/repo/", "factory/agent/", "factory/audit/", ".claude/hooks/")
# why: D1220-9fd5 A; a "remote:" verdict runs the jobs that read private files on the Mac (ready_private.py), not
# why: the full check.sh on Windows; GitHub's `check` runs the rest on the draft
PLAN_GATE = "plan checks:"
PLAN_NOTE = (
    "the jobs that read private files run here, GitHub's `check` the rest; a draft make land readies once it passed"
)


def gate_run(repo: Path, tools: Tools, branch: str, head: str, gate: str) -> Path | None:
    # why: the remote log, or None: no make remote ran (choose_gate ran the plan checks before the push)
    return remote_run(repo, tools, branch, head) if gate.startswith("remote") else None


def remote_run(repo: Path, tools: Tools, branch: str, head: str) -> Path:
    tools.log_dir.mkdir(parents=True, exist_ok=True)
    log = tools.log_dir / f"{branch.replace('/', '-')}-{head[:12]}.log"
    cmd = shlex.join(tools.heavy_cmd)
    tools.say(f"{time.strftime('%H:%M')} make remote CMD={cmd} (it waits for the remote lock; log: {log})")
    code = tools.remote(repo, log, tools.heavy_cmd)
    remote_event(code, branch)
    where = "the remote run"
    if reason := box_down(code, log):
        mac_code, why, log = on_mac(repo, tools, "the full check.sh", reason, log)
        if mac_code is None:
            # why: lane F17; this gate's checks read private files GitHub lacks, so a skip here would be a silent pass
            raise ReadyError(f"the full check.sh did not run: {why}; run make ready again when either is free")
        code, where = mac_code, "the full check.sh on the Mac"
    text = read_log(log)
    if code != 0 or PASS_LINE not in (line.strip() for line in text.splitlines()):
        failed = dict.fromkeys(m[1] for m in re.finditer(r"^--- (.+?) FAILED", text, re.M))
        far = next((line[5:] for line in reversed(text.splitlines()) if line.startswith("log: ")), "(none printed)")
        raise ReadyError(
            f"{where} did not end {PASS_LINE} (exit {code}); failed jobs: "
            f"{', '.join(failed) or 'none named'}; log: {log}; remote log: {far}"
        )
    return log


def pr_view(repo: Path, tools: Tools, branch: str) -> PrView | None:
    fields = "number,url,state,headRefName,isDraft,body,headRefOid,statusCheckRollup"
    view = tools.gh(repo, ["pr", "view", branch, "--json", fields])
    if view.returncode != 0:
        return None
    try:
        data = json.loads(view.stdout)
        return PrView(
            int(data["number"]),
            str(data["url"]),
            str(data["state"]),
            str(data.get("headRefName", "")),
            bool(data.get("isDraft", False)),
            str(data.get("body") or ""),
            str(data.get("headRefOid") or ""),
            check_conclusion(data.get("statusCheckRollup")),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise ReadyError(f"gh pr view gave no number, url and state: {view.stdout.strip()}") from exc


def check_conclusion(rollup: object) -> str:
    runs = (
        [r for r in rollup if isinstance(r, dict) and r.get("name") == CHECK_NAME] if isinstance(rollup, list) else []
    )
    return str(runs[-1].get("conclusion") or "") if runs else ""


def check_friction(view: PrView | None) -> None:
    if view is None or view.state != "OPEN" or view.check not in CHECK_FAILED:
        return
    try:
        import events

        events.friction(
            "check_failed",
            f"PR #{view.number}: `check` ended {view.check.lower()}",
            pr=view.number,
            once=True,
            head=view.oid,
            tool="ready",
        )
    except (ImportError, ValueError) as exc:  # why: a record, never a reason make ready stops
        print(f"make ready: friction event not written: {exc}", file=sys.stderr)


FINISHED = {
    "MERGED": "is already merged; start new work with make wt TOPIC=<topic>",
    "CLOSED": "is closed; reopen it or start a new branch",
}


def refuse_finished(view: PrView | None) -> None:
    # why: no PR or a gh failure (None) goes on; a worker re-ran make ready on a merged branch and held a Windows slot
    if view and (why := FINISHED.get(view.state)):
        raise ReadyError(f"PR #{view.number} for this branch {why}")


def open_pr_of(repo: Path, tools: Tools, branch: str) -> PrView | None:
    """The branch's open PR, or None. ReadyError when gh names a PR whose head is another branch."""
    found = pr_view(repo, tools, branch)
    if not (found and found.state == "OPEN"):
        return None
    if found.head and found.head != branch:
        raise ReadyError(f"gh pr view {branch} found PR #{found.number} for {found.head}; make ready leaves it alone")
    return found


def kept_base(repo: Path, branch: str) -> str:
    return subprocess.run(
        ["git", "config", "--get", f"branch.{branch}.{BASE_KEY}"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()


def pr_base(repo: Path, branch: str, say: Callable[[str], None]) -> str:
    kept = kept_base(repo, branch)
    if not BRANCH.fullmatch(kept):
        return "main"
    tip = next(iter(git(repo, "ls-remote", "--heads", "origin", kept).split()), "")
    if tip and not is_ancestor(repo, tip, "origin/main"):
        return kept
    say(f"the kept base {kept} is gone from origin or already in main; the PR's base is main")
    git(repo, "config", f"branch.{branch}.{BASE_KEY}", "main")
    return "main"


def gh_with_body(
    repo: Path, tools: Tools, body: str, args: Sequence[str], after: Sequence[str] = ()
) -> subprocess.CompletedProcess[str]:
    """gh `args` --body-file <a temp file holding body> `after`."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(body)
    try:
        return tools.gh(repo, [*args, "--body-file", f.name, *after])
    finally:
        os.unlink(f.name)


def edit_open_pr(repo: Path, tools: Tools, text: PrText, branch: str, head: str) -> bool:
    found = open_pr_of(repo, tools, branch)
    if not found or not text.req.body.strip():
        return False
    kept = without_unpushed_update(check_update(text.req, found, text.attribution, text.name_check), head, repo, branch)
    before = f"{kept}\n\n## Update {tools.clock()} ({head[:12]})\n\n" if kept else ""
    body = pr_body(text.req, text.kind, text.attribution, found.draft, before)
    done = gh_with_body(repo, tools, body, ["pr", "edit", str(found.number)])
    if done.returncode != 0:
        raise ReadyError(f"gh pr edit failed:\n{done.stdout}{done.stderr}")
    tools.say(f"PR #{found.number}: description {'added to' if kept else 'replaced'} with BODY/BODY_FILE")
    return True


def open_pr(repo: Path, tools: Tools, text: PrText, branch: str, draft: bool = False) -> tuple[int, str, bool]:
    """(number, url, False): an open PR's description is edit_open_pr's, made before the push."""
    found = open_pr_of(repo, tools, branch)
    if found:
        tools.say(f"PR #{found.number} is already open: {found.url}")
        return found.number, found.url, False
    title, body = pr_text(text.req, text.kind, text.attribution, draft)
    if text.name_check(title) or text.name_check(body):
        raise ReadyError("the PR title or body holds the private name")
    made = gh_with_body(
        repo,
        tools,
        body,
        ["pr", "create", "--base", pr_base(repo, branch, tools.say), "--head", branch, "--title", title],
        ["--draft"] if draft else [],
    )
    if made.returncode != 0:
        raise ReadyError(f"gh pr create failed:\n{made.stdout}{made.stderr}")
    created = pr_view(repo, tools, branch)
    if not created:
        raise ReadyError("the PR was created but gh pr view cannot find it")
    add_lane_line(repo, tools, created.number, body)
    return created.number, created.url, False


def add_lane_line(repo: Path, tools: Tools, number: int, body: str) -> None:
    # why: lanes.py reads a lane only from a Lane line that opens the body; without one the board shows a bare U-<pr>
    if load("eta.py").LANE_START.match(body.lstrip()):
        return  # why: eta.LANE_START is the start lanes.py and make land read as a Lane line; "Lanes now ..." is prose
    done = gh_with_body(repo, tools, f"Lane: U-{number} of unowned\n\n{body}", ["pr", "edit", str(number)])
    if done.returncode != 0:
        tools.say(f"PR #{number}: Lane line not added ({(done.stderr or done.stdout).strip()})")


def check_text_first(repo: Path, tools: Tools, branch: str, text: PrText) -> str:
    found = open_pr_of(repo, tools, branch)
    if not found:
        title, body = pr_text(text.req, text.kind, text.attribution)
        if text.name_check(title) or text.name_check(body):
            raise ReadyError("the PR title or body holds the private name")
        return text.req.body
    kept = check_update(text.req, found, text.attribution, text.name_check) if text.req.body.strip() else found.body
    return "\n\n".join(t for t in (kept, text.req.body) if t.strip())


def choose_gate(repo: Path, tools: Tools, req: Request, kind: str, touched: set[str]) -> tuple[str, bool]:
    """(the gate's one line, whether the PR opens as a draft). "remote" runs make remote, PLAN_GATE the plan checks."""
    if req.remote:
        return "remote: REMOTE=1 asks for it", False
    process = sorted(p for p in touched if p.startswith(PROCESS_DIRS) and not p.endswith((".md", ".txt")))
    if kind.startswith(("docs", "light")) and not process:
        return f"no remote run: a {kind.split(':', 1)[0]} change (make pr-kind); GitHub's check runs on the PR", False
    line = tools.private_gate(repo)
    if line.startswith("github:"):
        why = f"process code changed ({process[0]})" if process else line.removeprefix("github:").strip()  # why: #1600
        return f"GitHub gate: {why}; no make remote, a draft make land readies once `check` passed", True
    if not line.startswith("remote:"):
        line = f"remote: the private-reads check printed no verdict ({line!r})"
    # why: before the body edit and the push (ready.py), so a machine without the plan file changes nothing on GitHub
    tools.plan_checks(repo, tools.say)
    return f"{PLAN_GATE} {line.removeprefix('remote:').strip()}; {PLAN_NOTE}", True


def is_due(step: Step, touched: set[str]) -> bool:
    return not step.only_if_changed or any(p.startswith(step.only_if_changed) for p in touched)


def timed(tools: Tools, step: Step, touched: set[str], run: Callable[[Sequence[Step]], Any]) -> Any:
    # why: JOB 30b; a step of the checks step that runs gets its own sub-step row (run_progress.Steps.sub); one that is
    # why: not due writes none and returns what run_steps returns for it, no outputs
    if not is_due(step, touched):
        return []
    with tools.substep(step.name):
        return run([step])


def run_checks(
    repo: Path,
    tools: Tools,
    steps: Sequence[Step],
    touched: set[str],
    local: Callable[[Sequence[Step]], object],
) -> None:
    # why: D1220-2b96 A; the fast checks run on the Mac; no unit tests run here, CI's shards run them once
    due = [s for s in steps if is_due(s, touched)]
    failed: list[str] = []
    for step in due:  # why: one sub-step row per check or test command (run_progress.Steps.sub)
        try:
            with tools.substep(step.name):
                local([step])
        except Failures as exc:
            failed.extend(exc.parts)
    if failed:
        raise Failures(failed)


# why: lane FC; CHECKS, ux pages and light steps all run; one ReadyError names every failure
def fast_checks(repo: Path, tools: Tools, touched: set[str], local: Callable[[Sequence[Step]], object]) -> None:
    failed: list[str] = []

    def attempt(go: Callable[[], object]) -> None:
        try:
            go()
        except Failures as exc:
            failed.extend(exc.parts)
        except ReadyError as exc:
            failed.append(str(exc))

    attempt(lambda: run_checks(repo, tools, tools.checks, touched, local))
    if tools.ux_changed:
        attempt(lambda: timed(tools, tools.ux_changed, touched, local))
    if failed:
        # why: the guard cut (owner): a check other than public text warns here; CI gives its verdict
        heads = "; ".join(next(iter(part.splitlines()), "(no message)") for part in failed)
        tools.say(f"make ready warning: {len(failed)} fast check(s) failed ({heads}); GitHub's check will fail too:")
        tools.say("\n\n".join(failed))
        failed.clear()
    light, missing = runnable(repo, tools.light)
    for line in missing:
        tools.say(line)
    for step in light:  # why: one sub-step row each, and every one runs, as local(light) did
        attempt(lambda step=step: timed(tools, step, touched, local))
    if failed:
        raise ReadyError("public text failed; nothing was pushed:\n\n" + "\n\n".join(failed))
