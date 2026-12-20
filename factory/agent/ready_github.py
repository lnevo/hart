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
from dataclasses import replace
from pathlib import Path

import capacity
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
    without_habits,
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


CHECKS_PASSED = "READY CHECKS PASSED"
# why: the Windows box's python3 is ~/.cache/hart/venv-<version>'s (win_run.sh puts it first on PATH); this Mac's path means nothing there
WINDOWS_PY = "python3"


def check_probes(repo: Path) -> capacity.HeavyProbes:
    # why: make test's probes (capacity.py heavy --remote-ok), with the uncommitted-files test run in this worktree
    def git_here(*args: str) -> tuple[int, str]:
        try:
            done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as err:
            return 1, str(err)
        return done.returncode, done.stdout.strip()

    return capacity.HeavyProbes(sendable=lambda: capacity.not_sendable(git_here))


def portable(argv: Sequence[str]) -> list[str]:
    # why: a step may name this Mac's interpreter (sys.executable); on Windows python3 is ~/.cache/hart/venv-<version>'s (win_run.sh)
    head = argv[0]
    return [WINDOWS_PY, *argv[1:]] if head == sys.executable or Path(head).name.startswith("python") else list(argv)


def remote_script(steps: Sequence[Step], keep_going: bool = False) -> str:
    # why: lane FC; keep_going runs every step and ends 1 if any failed; a function, as make remote's CMD expands "$"
    stop = "ok() { false; }" if keep_going else "exit 1"
    parts = [
        f"echo {shlex.quote('--- ' + s.name)}; {shlex.join(portable(s.argv))} "
        f"|| {{ echo {shlex.quote('--- ' + s.name + ' FAILED')}; {stop}; }}"
        for s in steps
    ]
    if keep_going:
        return "; ".join(["ok() { true; }", *parts, f"ok && echo {shlex.quote(CHECKS_PASSED)}"])
    return "; ".join([*parts, f"echo {shlex.quote(CHECKS_PASSED)}"])


def run_checks(
    repo: Path,
    tools: Tools,
    steps: Sequence[Step],
    touched: set[str],
    local: Callable[[Sequence[Step]], object],
) -> str:
    # why: F1 of process-followups.md, make test's choice (run_heavy_or_remote); a step's outputs must land here
    # why: F42; the habits line when the host that ran them left habits to CI (TrimPlan.leaves_habits), else ""
    due = [s for s in steps if not s.only_if_changed or any(p.startswith(s.only_if_changed) for p in touched)]
    if not due:
        return ""
    left, trim = [""], tools.trim_plan

    def placed(on_box: bool) -> list[Step]:
        kept, dropped = without_habits(due) if trim.leaves_habits(on_box) else (due, False)
        left[0] = trim.line("on Windows" if on_box else "on the Mac") if dropped else ""
        return kept

    try:
        return checks_placed(repo, tools, due, local, (placed, left))
    except Failures as exc:
        exc.note = left[0]  # why: lane FC; the habits line still prints when a check failed
        raise


def checks_placed(
    repo: Path,
    tools: Tools,
    due: Sequence[Step],
    local: Callable[[Sequence[Step]], object],
    where: tuple[Callable[[bool], list[Step]], list[str]],
) -> str:
    placed, left = where
    trim = tools.trim_plan
    if tools.probes is None or any(s.outputs for s in due):
        local(placed(False))
        return left[0]
    log = tools.log_dir / f"checks-{repo.name}.log"
    box_steps = without_habits(due)[0] if trim.leaves_habits(True) else due

    def on_mac(_cmd: list[str]) -> int:
        local(placed(False))
        return 0

    def on_box(argv: list[str]) -> int:
        placed(True)
        tools.log_dir.mkdir(parents=True, exist_ok=True)
        tools.say(f"{time.strftime('%H:%M')} the checks run on Windows (log: {log})")
        code = tools.remote_checks(repo, argv, log)
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        if code == 0 and CHECKS_PASSED not in (line.strip() for line in text.splitlines()):
            return 1  # why: fail closed; a run that exits 0 without the pass line did not run every step
        return code

    def say(line: str) -> None:
        tools.say(line if len(line) <= 300 else line[:300] + " ...")  # why: the win_run.sh line holds every step

    code = capacity.run_heavy_or_remote(
        ["bash", "-c", remote_script(box_steps, tools.keep_going)], say, tools.probes, on_box, on_mac
    )
    if code != 0:
        text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        failed = [m[1] for m in re.finditer(r"^--- (.+?) FAILED$", text, re.M)]
        if tools.keep_going and failed:  # why: lane FC; one entry per failed step, each with the log path
            parts = [f"{name} failed on Windows (exit {code}); log: {log}" for name in failed]
            raise Failures([*parts[:-1], f"{parts[-1]}\n{text.strip()[-4000:]}"])
        raise ReadyError(
            f"the checks on Windows failed (exit {code}); failed: {', '.join(failed) or 'none named'}; log: {log}\n"
            + text.strip()[-4000:]
        )
    return left[0]


# why: lane FC; CHECKS, ux pages and light steps all run; one ReadyError names every failure
def fast_checks(repo: Path, tools: Tools, touched: set[str], local: Callable[[Sequence[Step]], object]) -> str:
    failed: list[str] = []
    note: list[str] = []

    def attempt(go: Callable[[], object]) -> object:
        try:
            return go()
        except Failures as exc:
            failed.extend(exc.parts)
            note.append(exc.note)
        except ReadyError as exc:
            failed.append(str(exc))
        return ""

    habits = attempt(lambda: run_checks(repo, replace(tools, keep_going=True), tools.checks, touched, local))
    light, missing = runnable(repo, tools.light)
    for line in missing:
        tools.say(line)
    after = [tools.ux_changed] if tools.ux_changed else []
    after += light
    attempt(lambda: local(after))
    if failed:
        heads = "; ".join(next(iter(part.splitlines()), "(no message)") for part in failed)
        raise ReadyError(
            f"{len(failed)} fast check(s) failed ({heads}); nothing slow ran (the tests, golden contract, push, "
            "remote run and PR wait for them):\n\n" + "\n\n".join([*failed, *filter(None, note)])
        )
    return str(habits or "")
