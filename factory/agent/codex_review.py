#!/usr/bin/env hart-python
# why: lane W9b of archive/history/wiki/projects/rerail.md; one command prepares a Codex review folder, runs Codex and reports
from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import git_cmd  # noqa: E402
import headquarters  # noqa: E402
import launch_log  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
STOP_PERCENT, CREW_PERCENT = 70, 25
LIMIT_S = 30 * 60
PROMPT = "Read brief.txt in this directory and carry it out."
CODEX = ["nice", "-n", "10", "codex", "exec", "--skip-git-repo-check", "-m", "gpt-6.3-astra"]
CODEX += ["-c", 'model_reasoning_effort="high"', "-s", "workspace-write"]
LAST = "last-message.md"
CODEX += ["--output-last-message", LAST, PROMPT]
# why: the code folders only; the whole repo is over 200 MB
CODE = [".claude", ".github", ".githooks", ".gitmodules", "AGENTS.md", "Makefile", "ruff.toml", "factory", "tools"]
CODE += ["wiki", "jmri/scripts", "ops/hart-ops/bin", "www/astro/src/pages/behind/agents.astro"]


class ReviewError(RuntimeError):
    pass


def git(*args: str, binary: bool = False) -> Any:
    return git_cmd.git(*args, cwd=ROOT, error=ReviewError, timeout=300, binary=binary)


def week() -> tuple[float | None, str]:
    folder = Path(os.environ.get("HART_CODEX_DIR") or Path.home() / ".codex/sessions")
    now = datetime.now().astimezone()
    pool = headquarters.codex_pool(folder, now, headquarters.usage_file("HART_CODEX_USAGE", "codex.json"))
    if pool is None:
        return None, "week not known (no reading)"
    reset = datetime.fromtimestamp(pool["resets_at"], now.tzinfo)
    return pool["used_percentage"], f"week {pool['used_percentage']:g}% (resets {reset:%a %m-%d %H:%M})"


def commit(sha: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{7,40}", sha):
        raise ReviewError(f"{sha!r} is not a commit sha of 7 to 40 characters")
    return git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")


def changes(pr: int, head: str, old: str) -> tuple[str, str, dict[str, bytes]]:
    tip = git("ls-remote", "origin", f"refs/pull/{pr}/head").split("\t")[0]
    git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main", f"refs/pull/{pr}/head")
    base, head = git("rev-parse", "origin/main^{commit}"), commit(head)
    if not tip or git_cmd.git_proc("merge-base", "--is-ancestor", head, tip, cwd=ROOT).returncode:
        raise ReviewError(f"{head[:8]} is not a commit of PR #{pr}")
    merged = git_cmd.git_proc("merge-tree", "--write-tree", "--no-messages", base, head, cwd=ROOT)
    if merged.returncode:
        raise ReviewError(f"{head[:8]} does not merge into main ({merged.stderr.strip() or 'conflict'})")
    tree = merged.stdout.strip()
    patches = {"change.patch": git("diff", base, tree, binary=True)}
    if not patches["change.patch"]:
        raise ReviewError(f"{head[:8]} changes nothing in main")
    if old:
        files = [f for f in git("diff", "--no-renames", "--name-only", "-z", base, tree).split("\0") if f]
        round_of = ("--literal-pathspecs", "diff", commit(old), head, "--", *files)
        patches["round.patch"] = git(*round_of, binary=True)
    return base, tree, patches


def fill(folder: Path, trees: dict[str, str], patches: dict[str, bytes], texts: dict[str, Path]) -> None:
    for side, tree in trees.items():
        (folder / side).mkdir()
        have = git("ls-tree", "--name-only", "-z", tree, "--", *CODE).split("\0")
        tar = git("archive", "--format=tar", tree, "--", *filter(None, have), binary=True)
        subprocess.run(["tar", "-x", "-C", str(folder / side)], input=tar, check=True)
        (folder / f"files-{side}.txt").write_text(git("ls-tree", "-r", "--name-only", tree) + "\n", encoding="utf-8")
    for name, patch in patches.items():
        (folder / name).write_bytes(patch)
    for name, source in texts.items():
        shutil.copyfile(source, folder / name)


def prepare(args: argparse.Namespace) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}", args.name):
        raise ReviewError("NAME is letters, digits, dot, dash and underscore, and starts with no dot or dash")
    if bool(args.old) != bool(args.last):
        raise ReviewError("a second round takes both OLD and LAST, a first review neither")
    named = {"brief.txt": args.brief, "lane-brief.md": args.lane, "last-review.md": args.last}
    named["checked.md"] = args.checked
    texts = {name: Path(path).expanduser() for name, path in named.items() if path}
    if missing := [str(path) for path in texts.values() if not path.is_file()]:
        raise ReviewError(f"no such file: {', '.join(missing)}")
    if not shutil.which("codex"):
        raise ReviewError("codex is not on PATH")
    used, said = week()
    print(f"codex-review: {said}", flush=True)
    if used is not None and used >= STOP_PERCENT:
        raise ReviewError(f"{said}: no review starts from {STOP_PERCENT}%")
    if used is not None and used >= CREW_PERCENT:
        print(f"codex-review: warning: the crew's share ({CREW_PERCENT} points of the week) may be used", flush=True)
    folder = Path.home() / ".cache/hart/codex-jobs" / args.name
    if folder.exists():
        raise ReviewError(f"{folder} exists; take another NAME")
    launch = launch_log.make("codex", "", f"PR {args.pr}", args.name, datetime.now().astimezone())
    base, tree, patches = changes(args.pr, args.head, args.old)
    folder.mkdir(parents=True)
    try:
        fill(folder, {"base": base, "head": tree}, patches, texts)
        launch_log.append(launch_log.log_path(), launch)
    except BaseException:
        shutil.rmtree(folder)
        raise
    return folder


def run(folder: Path) -> str:
    with (
        (folder / "run.log").open("wb") as log,
        subprocess.Popen(
            CODEX, cwd=folder, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True
        ) as proc,
    ):
        try:
            code = proc.wait(timeout=LIMIT_S)
        except BaseException as err:
            os.killpg(proc.pid, signal.SIGKILL)
            if isinstance(err, subprocess.TimeoutExpired):
                return f"stopped at the {LIMIT_S / 60:g} minute limit"
            raise
    return f"codex exit {code}" if code else ""


def report(folder: Path) -> str:
    # why: Codex sometimes gives its report as its last message and writes no file
    findings = folder / "findings.md"
    for path, source in ((findings, "findings.md"), (folder / LAST, "from Codex's last message")):
        if path.is_file() and (text := path.read_bytes()).strip():
            if path != findings:
                findings.write_bytes(text)
            return source
    return ""


def on_signal(signum: int, _frame: object) -> NoReturn:
    # why: an exception, so run() stops Codex, which has a process group of its own
    raise SystemExit(128 + signum)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="prepare a review folder for a PR, run Codex in it and report")
    for name in ("name", "head", "brief"):
        ap.add_argument(f"--{name}", required=True)
    ap.add_argument("--pr", required=True, type=int)
    for name in ("lane", "old", "last", "checked"):
        ap.add_argument(f"--{name}", default="")
    args = ap.parse_args(argv)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)
    try:
        folder = prepare(args)
    except (ReviewError, launch_log.LaunchError, OSError, subprocess.SubprocessError) as err:
        print(f"codex-review: refused {args.name}: {err}", file=sys.stderr)
        return 2
    print(f"codex-review: Codex runs in {folder}", flush=True)
    began = time.monotonic()
    source = "" if (why := run(folder)) else report(folder)
    if not source:
        why = why or "no findings.md, or an empty one, and no last message"
        print(f"failed {args.name}: {why}, see {folder / 'run.log'}")
        return 1
    minutes = round((time.monotonic() - began) / 60)
    print("The findings are unverified: check each one, and keep them off GitHub (the repo is public).")
    said = "" if source == "findings.md" else f" ({source})"
    print(f"done {args.name}: {folder / 'findings.md'}{said}, {minutes} minutes, {week()[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
