#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import datetime
import shutil
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/api-jobs")
from claude_api_job import JOB_NAME, JOB_NAME_HELP, Refused  # noqa: E402

hartlib.root.use("factory/agent")
import launch_log  # noqa: E402

JOBS = Path.home() / "Documents/Railroad org/jobs"
CLI = {"codex": "codex", "grok": "cursor-agent"}
MODEL = {"codex": "gpt-6.3-astra", "grok": "grok-4.7-high"}
HELP = (
    "Run one read-only Codex or Grok job in its own folder outside the repo and wait for it. "
    "The brief is sent to an outside service: it must hold no secrets, private hosts or addresses. "
    "See tools/api-jobs/README.md."
)


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="crew-job", description=HELP)
    ap.add_argument("--name", required=True, help=f"job folder name, {JOB_NAME_HELP}")
    ap.add_argument("--crew", required=True, choices=sorted(CLI))
    ap.add_argument("--model", help="default: " + ", ".join(f"{m} ({c})" for c, m in MODEL.items()))
    ap.add_argument(
        "--brief", required=True, type=Path, help="text file; no secrets, private hosts or addresses: it leaves the Mac"
    )
    a = ap.parse_args(argv)
    if not JOB_NAME.fullmatch(a.name):
        ap.error(f"--name must be {JOB_NAME_HELP}")
    return a


def crew_cmd(crew: str, cli: str, model: str, brief: str) -> list[str]:
    if crew == "codex":
        return [cli, "exec", "-m", model, "-s", "read-only", "--skip-git-repo-check", "-o", "result.md", "-"]
    # why: "--" keeps a brief that starts with a dash from being read as an option
    return [cli, "-p", "--mode", "ask", "--trust", "--model", model, "--", brief]


def read_brief(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read the brief: {exc}") from exc
    if not text.strip():
        raise Refused(f"{path} is empty")
    return text


# why: a brief prepared inside the job folder, beside copies of the files it names, is fine; any earlier run is not
def prepare(jobdir: Path, source: Path, brief: str) -> None:
    for name in ("result.md", "run.log"):
        if (jobdir / name).exists():
            raise Refused(f"{jobdir / name} exists: that job already ran or is running; use another --name")
    target = jobdir / "brief.txt"
    if target.exists():
        if not target.samefile(source):
            raise Refused(f"{target} exists and is not the --brief file; use another --name")
        return
    jobdir.mkdir(parents=True, exist_ok=True)
    target.write_text(brief, encoding="utf-8")


def record_launch(crew: str, name: str) -> None:
    try:
        now = datetime.datetime.now().astimezone()
        launch_log.append(launch_log.log_path(), launch_log.make(crew, None, None, name, now))
    except (launch_log.LaunchError, OSError) as exc:
        print(f"crew-job: launch log not updated: {exc}", file=sys.stderr)


def run(cmd: list[str], crew: str, jobdir: Path) -> int:
    with open(jobdir / "run.log", "xb") as log:
        if crew == "codex":
            with open(jobdir / "brief.txt", "rb") as brief:
                return subprocess.run(cmd, cwd=jobdir, stdin=brief, stdout=log, stderr=log).returncode
        with open(jobdir / "result.md", "xb") as out:
            return subprocess.run(cmd, cwd=jobdir, stdin=subprocess.DEVNULL, stdout=out, stderr=log).returncode


def launch(a: argparse.Namespace) -> int:
    cli = shutil.which(CLI[a.crew])
    if cli is None:
        raise Refused(f"{CLI[a.crew]} is not installed or not on PATH")
    brief = read_brief(a.brief)
    jobdir = JOBS / a.name
    prepare(jobdir, a.brief, brief)
    record_launch(a.crew, a.name)
    result = jobdir / "result.md"
    try:
        code = run(crew_cmd(a.crew, cli, a.model or MODEL[a.crew], brief), a.crew, jobdir)
    except OSError as exc:
        raise Refused(f"{a.crew} did not start: {exc}") from exc
    problem = ""
    if code:
        problem = f"{CLI[a.crew]} exited {code}"
    elif not result.is_file() or not result.read_bytes().strip():
        problem = "empty result"
    status = 1 if problem else 0
    print(f"result: {result}")
    print(f"crew-job {a.name}: " + (f"FAILED, {problem}; see {jobdir / 'run.log'}" if problem else "done"))
    print(f"exit status: {status}")
    return status


def main(argv: list[str] | None = None) -> int:
    a = parse(argv)
    try:
        return launch(a)
    except Refused as exc:
        print(f"crew-job {a.name}: FAILED, {exc}\nexit status: 2", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
