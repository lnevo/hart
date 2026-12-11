from __future__ import annotations

import contextlib
import importlib.util
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

from ready_overlap import PR_LIST
from ready_text import ReadyError

if TYPE_CHECKING:
    from capacity import HeavyProbes

# why: make ready runs this under $(PY), the repo's venv; a bare python3 lacks the pinned mypy and ruff
PY = sys.executable
BRANCH = re.compile(r"agent/claude/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")
LOG_DIR = Path("/tmp/hart-ready")
BASE_KEY = "hart-ready-base"
GH_ALLOWED = {("pr", "view"), ("pr", "create"), ("pr", "edit"), ("pr", "list")}
PRIVATE_GATE = ("factory/ci/changed_kind.py", "--git", "--private")
REMOTE_CHECKS_TIMEOUT = 2700.0  # why: capacity.py's REMOTE_STALE; a remote slot held longer counts as stale
TIMED_OUT = 124


@dataclass(frozen=True)
class Step:
    """One command the run makes; `outputs` are the files it may rewrite, staged by name when they change."""

    name: str
    argv: tuple[str, ...]
    outputs: tuple[str, ...] = ()
    only_if_changed: str = ""  # run only when the branch changes a path under this prefix
    show_output: bool = False  # why: a passing step's notes (ux_changed's make ux-measure line) reach the author


# why: a changed rubric not kept under its hash fails test_report_cards_v2_housekeeping on CI
REGENERATE: tuple[Step, ...] = (
    Step(
        "kept rubric",
        (PY, "factory/agent/report_cards_v2.py", "rubric"),
        ("docs/report-cards/rubrics",),
        only_if_changed="factory/agent/report_cards_v2.toml",
    ),
)
CHECKS = (
    Step("manifest", (PY, "factory/pipeline/manifest.py", "check")),
    Step("pipeline map check", (PY, "factory/repo/build_pipeline_map.py", "--check")),
    Step("mypy ratchet", (PY, "factory/audit/check_mypy.py")),
    Step("habits ratchet", (PY, "factory/audit/check_habits.py")),
    Step("py sizes", (PY, "factory/audit/check_py_sizes.py")),
    Step("ruff ratchet", (PY, "factory/audit/check_ruff.py")),
    Step("make static", ("make", "static")),
)
# why: R59; CI's report-cards job runs the same script with --ci
REPORT_CARDS = Step("report cards gate", (PY, "factory/agent/report_cards_gate.py"), show_output=True)
DATA_TESTS = Step("data tests", (PY, "factory/ci/data_tests.py", "--git"))  # unit tests, after the checks
UX_CHANGED = Step("ux changed pages", (PY, "factory/agent/ux_changed.py"), only_if_changed="www/", show_output=True)


# why: lane F16; the CI checks make ready does not run, each with why (test_ready_ci_parity.py keeps it whole)
CI_SKIPS = Path(__file__).with_name("ready_ci_skips.toml")


@dataclass(frozen=True)
class CiSkip:
    check: str
    why: str
    remote: bool


def ci_skips(path: Path = CI_SKIPS) -> list[CiSkip]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if set(data) - {"skip"}:
        raise ValueError(f"{path.name}: keys other than [[skip]]: {sorted(set(data) - {'skip'})}")
    out = []
    for i, row in enumerate(data.get("skip", [])):
        if set(row) != {"check", "why", "remote"} or not isinstance(row["remote"], bool):
            raise ValueError(f"{path.name}: skip {i + 1} needs check, why and remote (true or false) only: {row}")
        if not str(row["check"]).strip() or not str(row["why"]).strip():
            raise ValueError(f"{path.name}: skip {i + 1} has an empty check or why")
        out.append(CiSkip(str(row["check"]), str(row["why"]), row["remote"]))
    return out


def ci_skip_line(remote_ran: bool, path: Path = CI_SKIPS) -> str:
    try:
        skips = ci_skips(path)
    except (OSError, ValueError) as exc:
        return f"CI checks make ready skipped: unknown, {path.name} did not load ({exc})"
    left = [s for s in skips if not (remote_ran and s.remote)]
    if not left:
        return "CI checks make ready skipped: none (make remote ran the rest)"
    return "CI checks make ready skipped (GitHub runs them): " + "; ".join(f"{s.check}: {s.why}" for s in left)


GhRun = Callable[[Path, Sequence[str]], "subprocess.CompletedProcess[str]"]


def default_remote(repo: Path, log: Path) -> int:
    """`make remote CMD="./factory/check.sh"`, its output streamed to the terminal and saved whole in `log`."""
    with (
        log.open("w", encoding="utf-8") as out,
        subprocess.Popen(
            ["make", "remote", "CMD=./factory/check.sh"],
            cwd=repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as proc,
    ):
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            out.write(line)
        return proc.wait()


def default_remote_checks(repo: Path, argv: Sequence[str], log: Path, timeout: float = REMOTE_CHECKS_TIMEOUT) -> int:
    # why: win_run.sh's ssh sets only ConnectTimeout; a hung remote run must not hold make ready forever
    late: list[bool] = []

    def stop(proc: subprocess.Popen[str]) -> None:
        late.append(True)
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGTERM)

    with (
        log.open("w", encoding="utf-8") as out,
        subprocess.Popen(
            list(argv), cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True
        ) as proc,
    ):
        timer = threading.Timer(timeout, stop, (proc,))
        timer.start()
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                out.write(line)
            code = proc.wait()
        finally:
            timer.cancel()
        if late:
            out.write(f"make ready: the checks on Windows ran past {timeout:g} s and were stopped\n")
            return TIMED_OUT
        return code


def default_gh(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True)


def default_pr_kind(repo: Path) -> str:
    return run(repo, "make", "-s", "pr-kind").strip()


def default_private_gate(repo: Path) -> str:
    """changed_kind.py's "remote: <why>" or "github: <why>" line; "remote: ..." when it fails (fail toward the
    remote run, which covers every check)."""
    try:
        line = run(repo, PY, *PRIVATE_GATE).strip()
    except ReadyError as exc:
        return f"remote: changed_kind.py --private failed ({str(exc).splitlines()[0]})"
    return line or "remote: changed_kind.py --private printed nothing"


def say_line(text: str) -> None:
    print(text, flush=True)


def load(path: str | Path) -> ModuleType:
    path = Path(__file__).with_name(path) if isinstance(path, str) else path
    spec = importlib.util.spec_from_file_location(f"hart_{path.stem}_ready", path)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


@dataclass
class Tools:
    """The parts the tests replace: GitHub, the remote run, the check commands and where logs go."""

    remote: Callable[[Path, Path], int] = default_remote
    gh_run: GhRun = default_gh
    pr_kind: Callable[[Path], str] = default_pr_kind
    private_gate: Callable[[Path], str] = default_private_gate
    regenerate: Sequence[Step] = REGENERATE
    checks: Sequence[Step] = CHECKS
    ux_changed: Step | None = UX_CHANGED
    report_cards: Step | None = REPORT_CARDS
    data_tests: Sequence[Step] = (
        DATA_TESTS,
        Step("github parity", (PY, "factory/ci/github_parity.py", "--git")),
    )
    log_dir: Path = LOG_DIR
    # why: None (the tests' default) runs the checks on the Mac; ship() sets the real ones
    probes: HeavyProbes | None = None
    remote_checks: Callable[[Path, Sequence[str], Path], int] = default_remote_checks
    say: Callable[[str], None] = field(default=say_line)
    detail: Callable[[str], None] | None = None  # why: None sends the step lines to `say` (make ready VERBOSE=1)
    clock: Callable[[], str] = field(default=lambda: time.strftime("%Y-%m-%d %H:%M"))
    eta_gate: Callable[..., None] = field(default=lambda *a: load("eta.py").ready_gate(*a, error=ReadyError))
    owner: Callable[[int, str, str, Path], str] = field(
        default=lambda *a: importlib.import_module("pr_owner").record(*a)
    )

    def note(self, text: str) -> None:
        (self.detail or self.say)(text)

    def gh(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        """gh `pr view`, `pr create`, `pr list` as PR_LIST and `pr edit <own PR number> --body-file <file>` only."""
        if tuple(args[:2]) not in GH_ALLOWED:
            raise ReadyError(f"make ready does not run gh {shlex.join(args[:2])}")
        if tuple(args[:2]) == ("pr", "edit") and not (
            len(args) == 5 and args[2].isdigit() and args[3] == "--body-file"
        ):
            raise ReadyError(
                f"make ready runs gh pr edit only as `pr edit <number> --body-file <file>`: {shlex.join(args)}"
            )
        if tuple(args[:2]) == ("pr", "list") and tuple(args) != PR_LIST:
            raise ReadyError(f"make ready runs gh pr list only as `{shlex.join(PR_LIST)}`: {shlex.join(args)}")
        return self.gh_run(repo, args)


def run(repo: Path, *argv: str, env: dict[str, str] | None = None) -> str:
    """The command's stdout; a failure raises ReadyError with its output."""
    done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, env=env)
    if done.returncode != 0:
        raise ReadyError(f"{shlex.join(argv)} failed ({done.returncode}):\n{(done.stdout + done.stderr).strip()}")
    return done.stdout


def git(repo: Path, *args: str) -> str:
    return run(repo, "git", *args).strip()


def lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line]


def git_paths(repo: Path, command: str, *args: str) -> list[str]:
    """The paths a git listing prints, read NUL-separated (-z): without it git quotes a name with a byte outside
    printable ASCII (core.quotePath), and the quoted name is not the file's."""
    return [p for p in run(repo, "git", command, "-z", *args).split("\0") if p]


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    return (
        subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=repo, capture_output=True).returncode
        == 0
    )
