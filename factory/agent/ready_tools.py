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
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import ModuleType
from typing import Any

from ready_overlap import PR_LIST
from ready_text import SESSION_ID, SESSION_LIST_HEAD, SESSION_LIST_TAIL, ReadyError

# why: make ready runs this under $(PY), the repo's venv; a bare python3 lacks the pinned mypy and ruff
PY = sys.executable
BRANCH = re.compile(r"agent/claude/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")
LOG_DIR = Path("/tmp/hart-ready")
BASE_KEY = "hart-ready-base"
GH_ALLOWED = {("pr", "view"), ("pr", "create"), ("pr", "edit"), ("pr", "list")}
PRIVATE_GATE = ("factory/ci/changed_kind.py", "--git", "--private")
REMOTE_CHECKS_TIMEOUT = 2700.0  # why: a warm check.sh on Windows takes 15 to 17 min; past this the run is hung
COLD_TIMEOUT = 2 * REMOTE_CHECKS_TIMEOUT  # why: LE-22; a cold plugin cache made SA-0's first run pass 2700 s
PLUGIN = "external/model-railroad-skills"
TIMED_OUT = 124


@dataclass(frozen=True)
class Step:
    """One command the run makes; `outputs` are the files it may rewrite, staged by name when they change."""

    name: str
    argv: tuple[str, ...]
    outputs: tuple[str, ...] = ()
    only_if_changed: str = ""  # run only when the branch changes a path under this prefix
    show_output: bool = False  # why: a passing step's notes (ux_changed's make ux-measure line) reach the author


# why: lane FC; one pass names every failed fast check, each part "<name> failed (<code>):" and its log lines
class Failures(ReadyError):
    def __init__(self, parts: Sequence[str]) -> None:
        self.parts = list(parts)
        self.note = ""  # why: run_checks' habits line, printed with the failures
        super().__init__("\n\n".join(self.parts))


# why: a changed rubric not kept under its hash fails test_report_cards_v2_housekeeping on CI
REGENERATE: tuple[Step, ...] = (
    Step(
        "kept rubric",
        (PY, "factory/agent/report_cards_v2.py", "rubric"),
        ("docs/report-cards/rubrics",),
        only_if_changed="factory/agent/report_cards_v2.toml",
    ),
)
STATIC = ("make", "static")
STATIC_WITHOUT = (PY, "factory/agent/ready_tools.py", "static-without")
# why: lane D (D1214-636a); the static jobs CHECKS ran just before on the same tree, left out of its make static
STATIC_REPEATS = ("habits", "py-sizes", "boundaries")
# why: D1220-2b96 A item 6; make static runs the pipeline-map job, so CHECKS has no step of its own for it
CHECKS = (
    Step("manifest", (PY, "factory/pipeline/manifest.py", "check")),
    Step("mypy ratchet", (PY, "factory/audit/check_mypy.py")),
    Step("habits ratchet", (PY, "factory/audit/check_habits.py")),
    Step("py sizes", (PY, "factory/audit/check_py_sizes.py")),
    Step("ruff ratchet", (PY, "factory/audit/check_ruff.py")),
    Step("make static", (*STATIC_WITHOUT, *STATIC_REPEATS)),
)
# why: lane F16; make static TESTS=changed's tests; past its limit GitHub's check runs the whole suites (D1214-b34d)
DATA_TESTS = Step("changed tests", (PY, "factory/ci/changed_tests.py", "--quiet", "--over-limit-ok"), show_output=True)
# why: check.sh's {python}; pypdf, which the public text check needs for the PDFs, is in this venv only
HOPS_PY = "ops/hart-ops/.venv/bin/python"
# why: lane F16; light CI checks run on the Mac only: public-text (the trim gate runs before CHECKS, TRIM_GATE)
# why: the guard cut (owner Q2): the R26 and domain checks still stop make ready; the other fast checks only warn
LIGHT = (
    Step("public text", (HOPS_PY, "factory/audit/check_public_text.py")),
    Step("boundaries", (PY, "factory/audit/check_boundaries.py")),
)
# why: lane F42; CI skips habits in guards on fell=true and reruns it on trim-measure's records; a record is per host
TRIM_GATE = Step("trim coverage gate", (PY, "factory/ci/trim_coverage.py", "--fewer", "origin/main"), show_output=True)
HABITS_STEP = "habits ratchet"
HABITS_JOB = "habits"
# why: make ready's CHECKS ran every guard before the heavy check.sh; elsewhere makes check.sh skip them all
GUARDS_RAN = ("env", "CHECK_GUARDS=elsewhere")
# why: lane P1; make ready's steps in order: a progress line each and a step-timings record (run_progress.py)
READY_STEPS = ("start", "commit", "merge", "checks", "tests", "push", "gate", "pr")


@dataclass(frozen=True)
class TrimPlan:
    fell: bool = False
    records_here: bool = False
    base: str = ""

    def leaves_habits(self, on_box: bool) -> bool:
        return self.fell and (on_box or not self.records_here)

    def line(self, where: str) -> str:
        return (
            f"habits ratchet: not run {where}; the test count fell against {self.base[:12]}, so its test-coverage "
            "verdict is left to CI's trim-measure and habits jobs"
        )


def count_fell(out: str) -> bool:
    # why: one reader of TRIM_GATE's verdict for make ready and make land (land_conflict.py); only fell=true is a fall
    return "fell=true" in lines(out)


def default_trim(repo: Path, base: str, say: Callable[[str], None]) -> TrimPlan:
    # why: fails closed: a gate that fails stops make ready; a gate that prints no fell=true leaves habits running
    if not (repo / TRIM_GATE.argv[1]).is_file():
        say(f"{TRIM_GATE.name}: skipped, {TRIM_GATE.argv[1]} is missing here (GitHub runs it)")
        return TrimPlan(base=base)
    out = run(repo, *TRIM_GATE.argv[:-1], base)
    if out.strip():
        say(out.strip())
    if not count_fell(out):
        return TrimPlan(base=base)
    table = subprocess.run(
        [PY, "factory/ci/trim_coverage.py", "--table", base, "HEAD"], cwd=repo, capture_output=True, text=True
    )
    return TrimPlan(True, table.returncode == 0, base)


# why: G0 (D1213-8624); a golden-pool slot (D1220-2b96 A: 1 core, 2 slots, no load wait); the base comes last
GOLDEN_GATE = (
    *(PY, "factory/agent/capacity.py", "heavy", "--pool", "golden", "--"),
    *(PY, "factory/pipeline/snapshot_golden.py", "--base"),
)
GOLDEN_SCRIPT = "factory/pipeline/snapshot_golden.py"


def golden_skip(gold: ModuleType, repo: Path, base: str) -> str:
    # why: G0c-fix; snapshot_golden.main's skip tests, run before the heavy slot so a skip neither waits for nor holds it
    try:
        if not gold.has_contract(repo, base):
            return f"golden contract: skipped, the base {base[:12]} has no {gold.so.GOLDEN_TOML} (the PR that adds it)"
        contract = gold.so.default_contract()
        build = gold.needs_build(
            gold.changed_files(repo, base, "HEAD"), gold.so.contract_build(contract).steps, contract
        )
    except gold.so.SnapshotError:
        return ""  # why: the gate runs and reports the error itself
    return "" if build else str(gold.SKIPPED)


def note_golden(out: str) -> None:
    # why: lane H2; the tests step's row (the golden gate runs inside it) and the golden sub-step row say whether a
    # why: golden snapshot was built or came whole from the cache, and for a build the seconds snapshot_golden printed
    try:
        import run_progress

        built = re.findall(r"^(?:base|head) \w+: built in (\d+) s", out, re.M)
        mode, detail = ("built", f"secs={sum(map(int, built))}") if built else ("hit", "")
        run_progress.note("tests", mode=mode, detail=detail)
        run_progress.note("golden", mode=mode, detail=detail, runner=run_progress.SUB_RUNNER)
    except ImportError:
        return


def timed_parts(tools: Tools, golden: Callable[..., None], repeat_red: Callable[..., None]) -> None:
    # why: D1220-2b96 A log gaps; golden, repeat-red and the plan checks each get a sub-step row (tools.substep)
    def within(name: str, part: Callable[..., None]) -> Callable[..., None]:
        def run(*args: object) -> None:
            with tools.substep(name):
                part(*args)

        return run

    tools.golden = within("golden", golden)
    tools.repeat_red = within("repeat-red", repeat_red)
    tools.plan_checks = within("plan-checks", tools.plan_checks)


def default_golden(repo: Path, base: str, say: Callable[[str], None]) -> None:
    if not (repo / GOLDEN_SCRIPT).is_file():
        say(f"golden contract: skipped, {GOLDEN_SCRIPT} is missing here")
        return
    gold = load(repo / GOLDEN_SCRIPT)
    if skipped := golden_skip(gold, repo, base):
        say(skipped)
        return
    done = subprocess.run([*GOLDEN_GATE, base], cwd=repo, capture_output=True, text=True)
    out = (done.stdout + done.stderr).strip()
    note_golden(out)
    if done.returncode != 0:
        raise ReadyError(f"golden contract: the outputs differ from the merge base {base[:12]}'s (file, kind):\n{out}")
    say(out if "golden contract: " in out else f"golden contract: {out}")  # why: main prints its notes before the line


def without_habits(steps: Sequence[Step]) -> tuple[list[Step], bool]:
    kept, left = [], False
    for step in steps:
        if step.name == HABITS_STEP:
            left = True
            continue
        if step.argv == STATIC:
            step, left = replace(step, argv=(*STATIC_WITHOUT, HABITS_JOB)), True
        kept.append(step)
    return kept, left


def static_without(repo: Path, drop: Sequence[str]) -> int:
    # why: the Makefile's static target (check.sh's static group less the panels-* jobs), less the jobs in `drop`
    names = [
        line.split()[0]
        for line in lines(run(repo, PY, "factory/pipeline/manifest.py", "jobs", "check", "--group", "static"))
    ]
    if missing := sorted(set(drop) - set(names)):
        print(f"ready_tools.py static-without: not static jobs: {', '.join(missing)}", file=sys.stderr)
        return 2
    keep = [n for n in names if not n.startswith("panels-") and n not in drop]
    env = {**os.environ, "CHECK_VIA": "ready", "CHECK_ONLY": "^(" + "|".join(keep) + ")$"}
    return subprocess.run(["./factory/check.sh"], cwd=repo, env=env).returncode


UX_CHANGED = Step("ux changed pages", (PY, "factory/agent/ux_changed.py"), only_if_changed="www/", show_output=True)


# why: lane F16; the CI checks make ready does not run, each with why (test_ready_ci_parity.py keeps it whole)
# why: D1220-9fd5 A; after the plan checks, the skip line says which panels and check.sh jobs did run here
PLAN_RAN = "but the plan checks ran here the check.sh jobs that read private files"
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


def ci_skip_line(
    remote_ran: bool, path: Path = CI_SKIPS, left_to_ci: Sequence[CiSkip] = (), plan_ran: bool = False
) -> str:
    try:
        skips = ci_skips(path)
    except (OSError, ValueError) as exc:
        return f"CI checks make ready skipped: unknown, {path.name} did not load ({exc})"
    left = [*left_to_ci, *(s for s in skips if not (remote_ran and s.remote))]
    if not left:
        return "CI checks make ready skipped: none (make remote ran the rest)"
    here = f" ({PLAN_RAN})" if plan_ran else ""
    return f"CI checks make ready skipped (GitHub runs them{here}): " + "; ".join(f"{s.check}: {s.why}" for s in left)


# why: D1214-b34d, D1220-9fd5 A; the full check.sh, run by make ready only with REMOTE=1, and its portal job
HEAVY_CMD = "./factory/check.sh"  # why: CHECK_ONLY would reach the unit jobs; test_check_sh_guards fails under it
EXIT_BOX_DOWN = 3  # why: capacity.EXIT_BOX_DOWN, win_run.sh's exit when the box does not answer
FAILED_JOB = re.compile(r"^--- (.+?) FAILED", re.M)


def heavy_cmd(guards_ran: bool = False) -> tuple[str, ...]:
    return (*GUARDS_RAN, HEAVY_CMD) if guards_ran else (HEAVY_CMD,)


def win_run_argv(guards_ran: bool = False) -> list[str]:
    # why: lane F17; win_run.sh itself, not make remote: make exits 2 for any failed recipe, which hides exit 3
    import capacity

    return capacity.make_remote_argv(list(heavy_cmd(guards_ran)))


def default_heavy_place(repo: Path) -> str:
    import capacity

    box = capacity.remote_snapshot()
    if box.free == 0:
        return f"no Windows slot ({box.line()})"

    def git_here(*args: str) -> tuple[int, str]:
        try:
            done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as err:
            return 1, str(err)
        return done.returncode, done.stdout.strip()

    problem = capacity.not_sendable(git_here)
    return f"this checkout cannot go to Windows ({problem})" if problem else ""


def runnable(repo: Path, steps: Sequence[Step]) -> tuple[list[Step], list[str]]:
    kept, notes = [], []
    for step in steps:
        head = step.argv[0]
        if "/" in head and not Path(head).is_absolute() and not (repo / head).exists():
            notes.append(f"{step.name}: skipped, {head} is missing here (GitHub runs it)")
        else:
            kept.append(step)
    return kept, notes


GhRun = Callable[[Path, Sequence[str]], "subprocess.CompletedProcess[str]"]


def stream_logged(
    repo: Path, argv: Sequence[str], log: Path, timeout: float | None, pass_fds: Sequence[int] = ()
) -> int:
    # why: the output goes to the terminal and whole to `log`; TIMED_OUT when it runs past `timeout` seconds
    late: list[bool] = []

    def stop(proc: subprocess.Popen[str]) -> None:
        late.append(True)
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGTERM)

    with (
        log.open("w", encoding="utf-8") as out,
        subprocess.Popen(
            list(argv),
            cwd=repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            pass_fds=tuple(pass_fds),
        ) as proc,
    ):
        timer = None if timeout is None else threading.Timer(timeout, stop, (proc,))
        if timer:
            timer.start()
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                out.write(line)
            code = proc.wait()
        finally:
            if timer:
                timer.cancel()
        if late:
            out.write(f"make ready: {shlex.join(argv)} ran past {timeout:g} s and was stopped\n")
            return TIMED_OUT
        return code


def default_remote(repo: Path, log: Path, cmd: Sequence[str] = (HEAVY_CMD,)) -> int:
    """win_run.sh -- bash -c ./factory/check.sh (what make remote runs), with win_run.sh's exit code (3: box not used)."""
    # why: F42; cmd is heavy_cmd()'s tuple, and CHECK_GUARDS=elsewhere skips the guards make ready's CHECKS ran
    return stream_logged(repo, win_run_argv(tuple(cmd) != (HEAVY_CMD,)), log, None)


def cold_paths() -> tuple[str, ...]:
    # why: the layer files every key of the plugin's cache reads (schematic/cache.py), and the plugin itself
    import hartlib.root
    from hartlib.layout import layer_files

    kinds = (*layer_files.KINDS, *layer_files.GENERATED_OF.values())
    return (*(layer_files.path(k).relative_to(hartlib.root.REPO_ROOT).as_posix() for k in kinds), PLUGIN)


def remote_timeout(repo: Path, base: str = "origin/main") -> float:
    # why: an unread diff gets the longer limit; it only delays the stop of a hung run
    try:
        done = subprocess.run(
            ["git", "diff", "--name-only", f"{base}...HEAD"], cwd=repo, capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return COLD_TIMEOUT
    if done.returncode != 0:
        return COLD_TIMEOUT
    cold = cold_paths()
    return COLD_TIMEOUT if any(p in cold for p in done.stdout.split()) else REMOTE_CHECKS_TIMEOUT


def default_remote_checks(repo: Path, argv: Sequence[str], log: Path, timeout: float | None = None) -> int:
    # why: win_run.sh's ssh sets only ConnectTimeout; a hung remote run must not hold make ready forever
    if timeout is None:
        timeout = remote_timeout(repo)
        if timeout > REMOTE_CHECKS_TIMEOUT:
            print(f"make ready: the Windows run may rebuild the plugin cache cold; it may take up to {timeout:g} s")
    return stream_logged(repo, argv, log, timeout)


def default_mac_slot() -> str:
    # why: empty when a Mac heavy slot is free, else capacity.py's hold line
    import capacity

    go, line = capacity.snapshot().can("heavy")
    return "" if go else line


def default_mac_run(repo: Path, argv: Sequence[str], log: Path) -> int:
    # why: the lock is passed on, so a check.sh left running after make ready stops still holds the slot
    import capacity

    slots = capacity.env_int("HART_HEAVY_SLOTS", 1)
    with capacity.heavy_slot(capacity.heavy_dir(), slots, lambda line: print(line, file=sys.stderr)) as lock:
        return stream_logged(repo, argv, log, REMOTE_CHECKS_TIMEOUT, (lock.fileno(),))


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
    sys.modules[spec.name] = module  # type: ignore[union-attr]  # why: @dataclass reads its module from sys.modules
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


@dataclass
class Tools:
    """The parts the tests replace: GitHub, the remote run, the check commands and where logs go."""

    remote: Callable[[Path, Path, Sequence[str]], int] = default_remote  # why: F42; the third is tools.heavy_cmd
    # why: D1220-9fd5 A; on a "remote:" verdict, the jobs and tests that read the plan, run here (ready_private.py)
    plan_checks: Callable[[Path, Callable[[str], None]], None] = field(
        default=lambda *a: load("ready_private.py").plan_checks(*a)
    )
    gh_run: GhRun = default_gh
    pr_kind: Callable[[Path], str] = default_pr_kind
    private_gate: Callable[[Path], str] = default_private_gate
    regenerate: Sequence[Step] = REGENERATE
    checks: Sequence[Step] = CHECKS
    ux_changed: Step | None = UX_CHANGED
    light: Sequence[Step] = LIGHT  # why: on the Mac only, after the ux changed pages
    data_tests: Sequence[Step] = (
        DATA_TESTS,
        Step("github parity", (PY, "factory/ci/github_parity.py", "--git")),
    )
    log_dir: Path = LOG_DIR
    # why: D1214-b34d; None (the tests' default) runs no portal build check; ship() sets default_portal
    portal: Callable[[Path], str] | None = None
    # why: lane F17; None (the tests' default) has no Mac heavy slot to fall back on; ship() sets default_mac_slot
    mac_slot: Callable[[], str] | None = None
    mac_run: Callable[[Path, Sequence[str], Path], int] = default_mac_run
    # why: lane F42; None (the tests' default) runs no trim gate and keeps habits; ship() sets default_trim
    trim: Callable[[Path, str, Callable[[str], None]], TrimPlan] | None = None
    trim_plan: TrimPlan = TrimPlan()  # why: F42; run_checks leaves habits to CI by it
    # why: G0; None (the tests' default) runs no golden contract; ship() sets default_golden
    golden: Callable[[Path, str, str, Callable[[str], None]], None] | None = None
    heavy_cmd: tuple[str, ...] = (HEAVY_CMD,)  # why: F42; ready() sets heavy_cmd(True) for remote_run on fell=true
    # why: lane CM-2; None (the tests' default) skips the repeat-red gate; ship() sets ready_repeat.gate
    repeat_red: Callable[..., None] | None = None
    say: Callable[[str], None] = field(default=say_line)
    # why: lane P1; a no-op in the tests, ship() sets run_progress.Steps.step over READY_STEPS
    progress: Callable[[str], None] = field(default=lambda _name: None)
    # why: D1220-2b96 A log gaps; a no-op in the tests, ship() sets run_progress.Steps.sub (a row per part of a step)
    substep: Callable[[str], contextlib.AbstractContextManager[None]] = field(
        default=lambda _name: contextlib.nullcontext()
    )
    detail: Callable[[str], None] | None = None  # why: None sends the step lines to `say` (make ready VERBOSE=1)
    clock: Callable[[], str] = field(default=lambda: time.strftime("%Y-%m-%d %H:%M"))
    eta_gate: Callable[..., None] = field(default=lambda *a: load("eta.py").ready_gate(*a))
    owner: Callable[[int, str, str, Path], str] = field(
        default=lambda *a: importlib.import_module("pr_owner").record(*a)
    )

    def note(self, text: str) -> None:
        (self.detail or self.say)(text)

    def gh(self, repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        """gh `pr view`, `pr create`, `pr list` as PR_LIST or session_list and `pr edit <own PR number> --body-file <file>` only."""
        if tuple(args[:2]) not in GH_ALLOWED:
            raise ReadyError(f"make ready does not run gh {shlex.join(args[:2])}")
        if tuple(args[:2]) == ("pr", "edit") and not (
            len(args) == 5 and args[2].isdigit() and args[3] == "--body-file"
        ):
            raise ReadyError(
                f"make ready runs gh pr edit only as `pr edit <number> --body-file <file>`: {shlex.join(args)}"
            )
        if tuple(args[:2]) == ("pr", "list") and tuple(args) != PR_LIST and not session_list(args):
            raise ReadyError(f"make ready runs gh pr list only as `{shlex.join(PR_LIST)}`: {shlex.join(args)}")
        return self.gh_run(repo, args)


def session_list(args: Sequence[str]) -> bool:
    # why: F13: one `session_<id> in:body` search between SESSION_LIST_HEAD and SESSION_LIST_TAIL
    head, tail = len(SESSION_LIST_HEAD), tuple(args[len(SESSION_LIST_HEAD) + 1 :])
    search = args[head] if len(args) > head else ""
    found = SESSION_ID.fullmatch(search.removesuffix(" in:body"))
    return (
        tuple(args[:head]) == SESSION_LIST_HEAD
        and bool(found)
        and search.endswith(" in:body")
        and tail == SESSION_LIST_TAIL
    )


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


# why: D1214-b34d A; CI skips check.sh's portal job (no media/) and a site change takes no make remote, so it runs here
PORTAL = Step("portal build", ("env", *GUARDS_RAN[1:], "CHECK_ONLY=^portal( |$)", HEAVY_CMD))
PORTAL_TIMEOUT = 900  # why: the job took 14 to 64 s in the timings log; a hung build must not stall make ready


# why: D1220-2b96 A item 3; golden.toml's site step and the folder it keeps, and check.sh's skip rule for the portal job
GOLDEN_SITE = "site"
PORTAL_INPUTS = (PY, "factory/audit/portal_inputs.py")
NO_SITE_INPUT = 3
PORTAL_JOB = (PY, "factory/pipeline/manifest.py", "jobs", "check")


def portal_dist(repo: Path, site: Path) -> tuple[str, ...]:
    # why: check.sh's own portal line from the manifest (so the script is the one checks.toml names), on the built site
    found = next((shlex.split(x)[1:] for x in lines(run(repo, *PORTAL_JOB)) if x.split()[0] == "portal"), [])
    if not found:
        raise ReadyError(f"{shlex.join(PORTAL_JOB)} lists no portal job")
    head = PY if found[0] in ("python3", "{python}") else found[0]
    return (head, *found[1:], "--dist", str(site))


def golden_site(repo: Path, gold: ModuleType | None = None, gate: Any = None) -> Path | None:
    # why: the site the golden gate built at HEAD (a clean copy of the commit, --require-mirrors); None when it built
    # why: none here: the gate skipped, a step failed, or the site step came from the base (its inputs unchanged)
    if gold is None:
        if not (repo / GOLDEN_SCRIPT).is_file():
            return None
        try:
            gold = load(repo / GOLDEN_SCRIPT)
        except (OSError, ImportError, SystemExit):  # why: its import-time sys.exit (no hartlib) falls back to a build
            return None
    gate = gate or gold.Gate()
    try:
        folder = gate.cache / gold.cache_key(git(repo, "rev-parse", "HEAD"), gate.engine)
        steps = gold.so.read_manifest(folder / gold.so.MANIFEST_NAME).steps
    except (OSError, ReadyError, gold.so.SnapshotError):
        return None
    site = next((s for s in steps if s.name == GOLDEN_SITE), None)
    built = site is not None and site.why != gold.REUSED and all(s.status == "ok" for s in steps)
    return folder / GOLDEN_SITE if built and (folder / GOLDEN_SITE / "index.html").is_file() else None


def portal_on(repo: Path, site: Path, find_site: Callable[[Path], Path | None]) -> str:
    # why: "" sends default_portal to check.sh's own build: the cache entry went (pruned) while the check read it
    try:
        if os.environ.get("PORTAL_CHECK") != "1":  # why: check.sh's override of the skip rule, honoured the same way
            gate = subprocess.run(PORTAL_INPUTS, cwd=repo, capture_output=True, text=True, timeout=PORTAL_TIMEOUT)
            if gate.returncode == NO_SITE_INPUT:
                return f"{PORTAL.name}: portal skipped: {gate.stdout.strip()} (PORTAL_CHECK=1 runs it)"
        try:
            argv = portal_dist(repo, site)
        except ReadyError:
            return ""  # why: the manifest did not name the job; check.sh's own portal job then decides
        done = subprocess.run(argv, cwd=repo, capture_output=True, text=True, timeout=PORTAL_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise ReadyError(f"{PORTAL.name} stopped after {PORTAL_TIMEOUT} s; GitHub's check does not run it") from exc
    if done.returncode != 0:
        if find_site(repo) != site:
            return ""
        out = (done.stdout + done.stderr).strip()
        raise ReadyError(
            f"{PORTAL.name} failed ({done.returncode}) on the golden site {site}; GitHub's check does not run it:\n"
            f"{out[-4000:]}"
        )
    return f"{PORTAL.name}: passed on the golden gate's site build ({site.parent.name[:12]})"


def default_portal(repo: Path, find_site: Callable[[Path], Path | None] | None = None) -> str:
    # why: the golden gate's site when it built one at HEAD, else check.sh's portal job, which keeps its skip rule
    # why: (portal_inputs.py exit 3), named "portal skipped: <why>" then
    find_site = find_site or golden_site
    if (site := find_site(repo)) is not None and (on_golden := portal_on(repo, site, find_site)):
        return on_golden
    try:
        done = subprocess.run(PORTAL.argv, cwd=repo, capture_output=True, text=True, timeout=PORTAL_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise ReadyError(f"{PORTAL.name} stopped after {PORTAL_TIMEOUT} s; GitHub's check does not run it") from exc
    out = (done.stdout + done.stderr).strip()
    if done.returncode != 0:
        raise ReadyError(f"{PORTAL.name} failed ({done.returncode}); GitHub's check does not run it:\n{out[-4000:]}")
    said = [line.removeprefix("--- ") for line in out.splitlines() if line.startswith("--- portal")]
    return f"{PORTAL.name}: {'; '.join(said) or 'passed'}"


def remote_event(code: int, branch: str) -> None:
    # why: lane F17; the event the Makefile's remote recipe writes, which merge_flow.remote_breaks counts on the portal
    try:
        import events

        events.append("remote", f"make remote exit {code}", branch=branch, exit=code)
    except (ImportError, OSError, ValueError) as exc:  # why: the log is a record, never a reason make ready stops
        print(f"make ready: remote event not written: {exc}", file=sys.stderr)


def read_log(log: Path) -> str:
    return log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""


def box_down(code: int, log: Path) -> str:
    # why: win_run.sh turns the command's own 3 into 1, so exit 3 means the box was not used; a FAILED line still wins
    text = read_log(log)
    if code != EXIT_BOX_DOWN or FAILED_JOB.search(text):
        return ""
    said = [line.removeprefix("win_run.sh: ") for line in text.splitlines() if line.startswith("win_run.sh: ")]
    reason = said[-1].partition(";")[0].strip().rstrip(".") if said else ""
    return reason[:100] or f"win_run.sh exit {EXIT_BOX_DOWN}"


def on_mac(repo: Path, tools: Tools, job: str, reason: str, log: Path) -> tuple[int | None, str, Path]:
    # why: lane F17; (None, why, Windows log) is the skip path: a busy Mac never runs check.sh and never passes it
    if tools.mac_slot is None:
        return None, f"Windows unreachable: {reason}; no Mac heavy slot probe in this run", log
    if busy := tools.mac_slot():
        return None, f"Windows unreachable: {reason}; no Mac heavy slot ({busy})", log
    mac_log = log.with_name(f"{log.stem}-mac.log")
    tools.say(
        f"{time.strftime('%H:%M')} {job}: Windows unreachable: {reason}; "
        f"running {shlex.join(tools.heavy_cmd)} on the Mac in a heavy slot (log: {mac_log})"
    )
    return tools.mac_run(repo, list(tools.heavy_cmd), mac_log), "", mac_log


if __name__ == "__main__":
    if sys.argv[1:2] != ["static-without"] or len(sys.argv) < 3:
        sys.exit("usage: ready_tools.py static-without JOB [JOB ...] (make static less those jobs)")
    sys.exit(static_without(Path.cwd(), sys.argv[2:]))
