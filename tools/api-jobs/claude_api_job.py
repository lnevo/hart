#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import signal
import stat
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import api_pace  # noqa: E402

REPO = hartlib.root.REPO_ROOT
ROOT = Path.home() / ".cache/hart/api-jobs"
LEDGER = ROOT / "ledger.tsv"
KEY_FILE = Path.home() / ".config/hart/anthropic-api-key"
LAUNCH_LOG = REPO / "factory/agent/launch_log.py"
JOB_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
JOB_NAME_HELP = "[a-z0-9-], at most 41 characters"
HELP = "Run one headless claude -p job billed to the Anthropic API key; see tools/api-jobs/README.md."


# why: main prints the message and exits 2; a key message names where the key was looked for, never the value
class Refused(RuntimeError):
    pass


# why: None when there is no file; a file that is not plain, not the user's, or readable by others is refused
def key_from_file(path: Path) -> str | None:
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise Refused(f"{path} is not a plain file")
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise Refused(f"{path} must be yours with mode 600 (chmod 600 {path})")
    key = path.read_text(encoding="utf-8").strip()
    if not key:
        raise Refused(f"{path} is empty")
    return key


def key_from_keychain() -> str:
    r = subprocess.run(
        ["security", "find-generic-password", "-s", "anthropic-api-key", "-a", os.environ["USER"], "-w"],
        capture_output=True,
        text=True,
    )
    key = r.stdout.strip()
    if r.returncode or not key:
        raise Refused(f"no {KEY_FILE} and no Keychain item (service anthropic-api-key, account $USER)")
    return key


def read_key(path: Path = KEY_FILE) -> str:
    return key_from_file(path) or key_from_keychain()


def launch_log_end(resfile: Path, budget: float, brief: str | None) -> list[str]:
    cmd = [sys.executable, str(LAUNCH_LOG), "end", "--result", str(resfile), "--pool", "api", "--cap", f"{budget:.2f}"]
    if brief:
        cmd += ["--brief", brief]
    return cmd


# why: the job has already run and spent; a launch-log failure is reported, never raised
def record_spend(resfile: Path, budget: float, brief: str | None) -> int:
    try:
        r = subprocess.run(launch_log_end(resfile, budget, brief), cwd=REPO, capture_output=True, text=True)
    except OSError as exc:
        print(f"claude-api-job: launch log not updated: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    if r.returncode:
        print(f"claude-api-job: launch_log.py end exited {r.returncode}; run it again by hand", file=sys.stderr)
    return r.returncode


def make_worktree(topic: str, project: str | None, lane: str | None, what: str | None) -> Path:
    args = ["make", "-s", "wt", f"TOPIC={topic}"]
    if project:
        args.append(f"PROJECT={project}")
        if lane:
            args += [f"LANE={lane}", f"WHAT={what or topic}"]
    r = subprocess.run(args, cwd=REPO, capture_output=True, text=True)
    wt = Path((r.stdout.strip().splitlines() or [""])[-1])  # why: make wt renames a topic that an earlier PR used
    if r.returncode or not wt.is_absolute() or not wt.is_dir():
        raise Refused(f"make wt failed:\n{r.stdout}{r.stderr}")
    return wt


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="claude-api-job", description=HELP)
    ap.add_argument("--name", required=True, help="short job name, [a-z0-9-]")
    ap.add_argument("--agent", help="a named agent from .claude/agents/")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--prompt")
    g.add_argument("--prompt-file", type=Path)
    ap.add_argument("--model")
    ap.add_argument("--max-turns", type=int, default=80)
    ap.add_argument("--budget", type=float, default=5.0)
    ap.add_argument(
        "--total-cap",
        type=float,
        default=api_pace.default_total_cap(),
        help="today's API spend (launch log, local day) plus --budget may not pass this",
    )
    ap.add_argument("--permission-mode", default="auto")
    ap.add_argument("--no-worktree", action="store_true")
    ap.add_argument("--cwd", type=Path, help="run in this existing worktree (e.g. to fix an open PR)")
    ap.add_argument("--project", help="wiki/projects slug the job's PR belongs to")
    ap.add_argument("--lane", help="lane id on that page (a new row is added with --what)")
    ap.add_argument("--what", help="the lane's one line, for a lane with no row yet")
    ap.add_argument("--brief", help="brief id for the launch log; default: --lane")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not JOB_NAME.fullmatch(a.name):
        ap.error(f"--name must be {JOB_NAME_HELP}")
    return a


def claude_cmd(a: argparse.Namespace) -> list[str]:
    cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--max-turns", str(a.max_turns)]
    cmd += ["--max-budget-usd", f"{a.budget:.2f}", "--permission-mode", a.permission_mode]
    if a.agent:
        cmd += ["--agent", a.agent]
    if a.model:
        cmd += ["--model", a.model]
    return cmd


# why: the key lives only in the child's environment; every log line is scrubbed of it
def run_child(cmd: list[str], cwd: Path, prompt: str, jobdir: Path, result: dict) -> dict | None:
    key = read_key()
    drop = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE")
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env["ANTHROPIC_API_KEY"] = key
    env["HART_API_JOB"] = result["id"]
    proc = subprocess.Popen(
        cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        start_new_session=True,
    )  # fmt: skip
    del env
    assert proc.stdin is not None and proc.stdout is not None  # why: both are PIPE above
    proc.stdin.write(prompt)
    proc.stdin.close()
    final = None
    with open(jobdir / "log.jsonl", "w") as log:
        for raw in proc.stdout:
            line = raw.replace(key, "[key]") if key in raw else raw
            log.write(line)
            log.flush()
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "system" and ev.get("subtype") == "init":
                src = ev.get("apiKeySource")
                result["billing_source"] = src
                result["model"] = ev.get("model")
                if src != "ANTHROPIC_API_KEY":
                    # why: not billed to the API key; stop before it spends Max usage
                    os.killpg(proc.pid, signal.SIGTERM)
                    result["status"] = "aborted: not billed to the API key"
            elif ev.get("type") == "result":
                final = ev
    proc.wait()
    result["exit_code"] = proc.returncode
    return final


def main(argv: list[str] | None = None) -> int:
    a = parse(argv)
    try:
        return launch(a)
    except Refused as exc:
        print(f"claude-api-job: {exc}", file=sys.stderr)
        return 2


def launch(a: argparse.Namespace) -> int:
    prompt = a.prompt if a.prompt is not None else a.prompt_file.read_text()
    if a.project:
        lane = a.lane or "?"
        prompt += (
            f"\n\nThis job is Lane {lane} of wiki/projects/{a.project}.md: begin any PR body with the line "
            f"'Lane {lane} of wiki/projects/{a.project}.md', then the Brief: line.\n"
        )
    # why: budget-controls L4: today's spend against today's budget and --total-cap; a refusal is logged, a dry run only shows it
    pace = api_pace.check_launch(a.budget, a.total_cap, a.name, datetime.datetime.now().astimezone(), not a.dry_run)
    if pace.action != api_pace.LAUNCH and not a.dry_run:
        raise Refused(f"refused: {pace.reason}")

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    job_id = f"{stamp}-{a.name}"
    topic = f"api-{a.name}-{stamp[-6:]}"
    cmd = claude_cmd(a)
    # why: the prompt goes on stdin, so argv stays short and holds nothing private
    plan = {"id": job_id, "cmd": cmd, "worktree": None if a.no_worktree else topic,
            "budget": a.budget, "total_cap": a.total_cap, "pace": f"{pace.action}: {pace.reason}"}  # fmt: skip
    if a.dry_run:
        print(json.dumps(plan, indent=2))
        return 0

    jobdir = ROOT / job_id
    jobdir.mkdir(parents=True, exist_ok=True)
    (jobdir / "prompt.md").write_text(prompt)
    # why: a missing key must fail before make wt, so a refused job leaves no worktree
    try:
        read_key()
    except Refused:
        (jobdir / "result.json").write_text(
            json.dumps({"id": job_id, "name": a.name, "status": "refused: no key"}, indent=2)
        )
        raise
    cwd = a.cwd if a.cwd else (REPO if a.no_worktree else make_worktree(topic, a.project, a.lane, a.what))

    result = {"id": job_id, "name": a.name, "agent": a.agent, "cwd": str(cwd), "status": "running",
              "budget": a.budget, "max_turns": a.max_turns,
              "started": datetime.datetime.now().isoformat(timespec="seconds")}  # fmt: skip
    resfile = jobdir / "result.json"
    resfile.write_text(json.dumps(result, indent=2))
    t0 = datetime.datetime.now()
    try:
        final = run_child(cmd, cwd, prompt, jobdir, result)
    except Refused:
        result["status"] = "refused: no key"
        resfile.write_text(json.dumps(result, indent=2))
        raise
    result["seconds"] = round((datetime.datetime.now() - t0).total_seconds())
    if final:
        result.update({
            "status": result["status"] if result["status"].startswith("aborted") else final.get("subtype", "done"),
            "is_error": final.get("is_error"),
            "cost_usd": final.get("total_cost_usd"),
            "turns": final.get("num_turns"),
            "usage": final.get("usage"),
            "model_usage": final.get("modelUsage"),
            "text": final.get("result"),
        })  # fmt: skip
        (jobdir / "result.md").write_text(final.get("result") or "")
    elif result["status"] == "running":
        result["status"] = "no result event"
    resfile.write_text(json.dumps(result, indent=2))

    new = not LEDGER.exists()
    with open(LEDGER, "a") as f:
        if new:
            f.write("id\tagent\tstatus\tcost_usd\tturns\tseconds\n")
        f.write(f"{job_id}\t{a.agent or '-'}\t{result['status']}\t{result.get('cost_usd') or 0}\t"
                f"{result.get('turns') or 0}\t{result['seconds']}\n")  # fmt: skip
    print(f"{job_id}: {result['status']} ${result.get('cost_usd') or 0:.4f} "
          f"{result.get('turns') or 0} turns {result['seconds']}s -> {resfile}")  # fmt: skip
    record_spend(resfile, a.budget, a.brief or a.lane)
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
