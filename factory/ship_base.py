from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PY = sys.executable
HERE = Path(__file__).resolve().parent
GH_ALLOWED = {
    ("pr", "view"),
    ("pr", "create"),
    ("pr", "edit"),
    ("pr", "list"),
    ("pr", "ready"),
    ("pr", "update-branch"),
}
GH_WRITE = ("-X", "--method", "-f", "-F", "--field", "--raw-field", "--input")
MAKE_VARS = frozenset(
    "MAKEFLAGS MFLAGS MAKELEVEL MAKEOVERRIDES PR TITLE BODY_FILE FILES MSG MSG_FILE REPLACE_BODY TOPIC AGENT".split()
)
JOB_COLUMNS = ("id", "department", "owner", "state", "eta", "title", "pr", "updated")


class ShipError(Exception):
    pass


def say(text: str) -> None:
    print(text, flush=True)


def run(repo: Path, *argv: str, env: dict[str, str] | None = None, timeout: float | None = 900) -> str:
    return run_raw(repo, *argv, env=env, timeout=timeout).strip()


def run_raw(repo: Path, *argv: str, env: dict[str, str] | None = None, timeout: float | None = 900) -> str:
    # why: make puts its command-line values in the recipe's environment; the checks a step runs must not read them
    env = env or {k: v for k, v in os.environ.items() if k not in MAKE_VARS}
    try:
        done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ShipError(f"{' '.join(argv[:3])} did not finish: {exc}") from exc
    if done.returncode != 0:
        raise ShipError(
            f"{' '.join(argv[:3])} failed ({done.returncode}):\n{(done.stdout + done.stderr).strip()[-4000:]}"
        )
    return done.stdout


def git(repo: Path, *args: str) -> str:
    return run(repo, "git", *args, timeout=120)


def paths(repo: Path, *args: str) -> list[str]:
    # why: unstripped; git status -z starts with a space for an unstaged change, and strip() would eat it
    # why: -z goes right after the subcommand; after a "--" git would read it as a pathspec
    return [p for p in run_raw(repo, "git", args[0], "-z", *args[1:], timeout=120).split("\0") if p]


def gh_allowed(args: tuple[str, ...]) -> bool:
    kind, sub, given = args[0], args[1], set(args)
    if kind == "api":
        if sub == "graphql":
            return not any("mutation" in a.lower() for a in args)
        return sub.startswith("repos/") and not any(a.startswith(GH_WRITE) for a in args[2:])
    if (kind, sub) == ("pr", "edit"):
        return args[2].isdigit() and "--body-file" in args
    if (kind, sub) == ("pr", "merge"):
        return {"--auto", "--merge", "--match-head-commit"} <= given and not {"--admin", "--squash"} & given
    return (kind, sub) in GH_ALLOWED | {("run", "list")}


def gh(repo: Path, *args: str, check: bool = True, timeout: float | None = None) -> subprocess.CompletedProcess[str]:
    if not gh_allowed(args):
        raise ShipError(f"ship.py does not run this gh call: {' '.join(args)}")
    try:
        done = subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:  # why: the session-start sweep must not hang on one slow GitHub call
        done = subprocess.CompletedProcess(["gh", *args], 124, "", f"gh timed out after {timeout} s")
    if check and done.returncode != 0:
        raise ShipError(f"gh {' '.join(args[:2])} failed:\n{done.stdout}{done.stderr}")
    return done


def job_line(number: int, state: str = "review", title: str = "") -> None:
    jobs = Path(os.environ.get("HART_JOBS_FILE") or Path.home() / ".cache/hart/jobs.tsv")
    ident = os.environ.get("HART_JOB_ID", "") if state == "review" else ""
    try:
        rows = [dict(zip(JOB_COLUMNS, ln.split("\t"))) for ln in jobs.read_text().splitlines() if ln]
    except OSError:
        rows = []
    ident = ident or next((r["id"] for r in rows if r.get("pr") == str(number)), "")
    if not ident and title and state == "review":
        added = subprocess.run(
            [PY, str(HERE / "jobs.py"), "add", title, "--owner", "agent", "--state", "review"],
            capture_output=True,
            text=True,
        )
        ident = added.stdout.strip() if added.returncode == 0 else ""
    if ident:
        subprocess.run([PY, str(HERE / "jobs.py"), "set", ident, "--state", state, "--pr", str(number)])
