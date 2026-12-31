#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import fcntl
import json
import math
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal, NamedTuple, TextIO
from collections.abc import Callable, Iterator

Kind = Literal["light", "edit", "heavy"]
POLL = 15.0
CPU_POLL = 3.0
FREE_CORES = 2  # why: owner 2026-12-31, start a heavy job on a few free cores rather than wait for its 4
WAIT_POLL = 30.0
WAIT_TIMEOUT = 1800.0
WAIT_SAY = 300.0
USAGE = (
    "Free agents, light or editing: the agent ceiling (HART_MAX_AGENTS, default the core count) minus the busy Claude "
    "processes, and none while the 1-minute load is over the overload guard. Heavy jobs are counted by their own slot locks, each weighted by "
    "the cores it declares: the heavy pool (full check.sh, make panels, make test) 4 cores in HART_HEAVY_SLOTS locks "
    "(default 1), the golden pool (`--pool golden`, the golden contract build) 1 core in 2 locks. For `--can heavy` "
    "and the Windows choice a heavy job fits while the held weights plus its own stay within the cores; `heavy -- CMD` "
    "itself takes any free lock of its pool. The load is only an overload guard: over "
    "HART_BUSY_LOAD (default the core count) no agent starts, and a heavy job starts once 2 cores are free. "
    "`--can KIND --wait [--timeout 20m]` checks again every 30 s until KIND fits (exit 0 on go) or the "
    "timeout passes (default 30m; exit 1 with the last hold line). "
    "`capacity.py heavy [--remote-ok] [--pool golden] -- CMD` runs CMD holding one lock of its pool; a heavy-pool job "
    "over the guard first waits for 2 free cores (at most HART_HEAVY_MAX_LOAD_WAIT, default 60 s), before it "
    "takes a lock, never while holding one; a golden job does not wait for the load. With --remote-ok, when the Mac "
    "is busy (the load over the guard, or no heavy-pool room; with HART_BUSY_LOAD set, only the load, so a taken lock "
    "waits on the Mac) and a Windows slot is free, it runs "
    "`tools/hosts/win_run.sh -- bash -c CMD` (what make remote runs) on this checkout's commit instead, sent as a git bundle when origin lacks it; a checkout with "
    "uncommitted or untracked files waits on the Mac. `--can heavy` says go, naming Windows, when the Mac is busy "
    "and a Windows slot is free. Overrides: HART_CORES, HART_MAX_AGENTS, HART_HEAVY_SLOTS, HART_BUSY_LOAD, "
    "HART_HEAVY_DIR, HART_HEAVY_MAX_LOAD_WAIT (default 60 s), HART_WIN_CORES (default the CPUs WSL showed in the "
    "newest remote log, else 16), WIN_RUN_SLOTS, "
    "WIN_RUN_LOCK, WIN_RUN_LOCK_STALE (a slot with no pid, default 2700 s), HART_OPERATING_FLAG, HART_PROBE_CACHE (a probe holds 30 s)."
)
EXIT_GO, EXIT_HOLD, EXIT_USAGE = 0, 1, 2
EXIT_BOX_DOWN = 3
REMOTE_PROBE = 3.0
REMOTE_SLOTS = 2
REMOTE_EDIT_PLACES = 2
# why: all of the box's 16 threads (Ryzen 7 5825U); no reserve for CATS (R74, owner 16:16 2026-12-21)
REMOTE_CORES = 16
REMOTE_STALE = 2700
PROBE_TTL = 30.0
# why: a golden build is about one core at any load (CPU 99 s in ~100 s wall), check.sh about four
HEAVY_CORES = 4
GOLDEN_CORES = 1
GOLDEN_SLOTS = 2
GOLDEN_DIR = "golden"
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/pipeline", "factory", root=hartlib.root.find_root(__file__))
import claude_busy  # noqa: E402
import ship_locks  # noqa: E402
import timing_rows  # noqa: E402
from session_registry import alive as pid_alive  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


@dataclass(frozen=True)
class Snapshot:
    cores: int
    load1: float
    load5: float
    claude: int
    max_agents: int
    heavy_slots: int
    heavy_busy: int
    busy_load: float | None = None
    claude_running: int | None = None
    claude_read: bool = True
    golden_busy: int = 0
    golden_slots: int = GOLDEN_SLOTS

    @property
    def busy_at(self) -> float:
        return float(self.cores) if self.busy_load is None else self.busy_load

    @property
    def overloaded(self) -> bool:
        return self.load1 > self.busy_at

    @property
    def own_cores(self) -> int:
        return self.heavy_busy * HEAVY_CORES + self.golden_busy * GOLDEN_CORES

    def fits(self, weight: int) -> bool:
        # why: an idle Mac with fewer cores than a job declares still runs one at a time
        return self.own_cores + weight <= max(self.cores, weight)

    @property
    def busy(self) -> bool:
        return self.overloaded or (self.busy_load is None and self.free_heavy == 0)

    @property
    def free_golden(self) -> int:
        free_locks = max(0, self.golden_slots - self.golden_busy)
        return 0 if self.overloaded or not self.fits(GOLDEN_CORES) else free_locks

    @property
    def free_agents(self) -> int:
        # why: an agent thinks on Anthropic's servers and uses the Mac only while it runs a command
        return 0 if self.overloaded else max(0, self.max_agents - self.claude)

    @property
    def free_heavy(self) -> int:
        free_locks = max(0, self.heavy_slots - self.heavy_busy)
        return 0 if self.overloaded or not self.fits(HEAVY_CORES) else free_locks

    def can(self, kind: Kind) -> tuple[bool, str]:
        free = self.free_heavy if kind == "heavy" else self.free_agents
        if free > 0:
            return True, f"go: {free} {kind} slot(s) free; {self.describe()}"
        if kind == "heavy" and self.heavy_busy >= self.heavy_slots:
            why = f"all {self.heavy_slots} heavy slot(s) taken"
        elif kind != "heavy" and not self.claude_read:
            why = f"Claude processes not read; held at the ceiling of {self.max_agents}"
        elif kind != "heavy" and self.claude >= self.max_agents:
            why = f"{self.claude} busy Claude processes at the ceiling of {self.max_agents}"
        elif self.overloaded:
            why = f"load {self.load1:.1f} is over the overload guard of {self.busy_at:g}"
        else:
            why = f"heavy jobs here hold {self.own_cores} of {self.cores} cores; one more needs {HEAVY_CORES}"
        return False, f"hold: {why}; {self.describe()}"

    def claude_line(self) -> str:
        if not self.claude_read:
            return "Claude processes not read"
        running = self.claude if self.claude_running is None else self.claude_running
        return f"{self.claude} of {self.max_agents} Claude busy ({running} running)"

    def describe(self) -> str:
        return (
            f"load {self.load1:.1f}/{self.load5:.1f} on {self.cores} cores (overload over {self.busy_at:g}), "
            f"{self.claude_line()}, heavy {self.heavy_busy}/{self.heavy_slots} busy, "
            f"golden {self.golden_busy}/{self.golden_slots} busy ({self.own_cores} cores held)"
        )

    def line(self) -> str:
        return (
            f"agents: {self.free_agents} free, light or editing; heavy: {self.free_heavy} free, "
            f"golden: {self.free_golden} free; "
            f"{self.describe()}"
        )


@dataclass(frozen=True)
class Remote:
    state: Literal["up", "unreachable", "operating", "unset"]
    slots: int
    busy: int
    cores: int
    host: str = ""
    edit_places: ClassVar[int] = REMOTE_EDIT_PLACES

    @property
    def free(self) -> int:
        return max(0, self.slots - self.busy) if self.state == "up" else 0

    @property
    def jobs(self) -> int:
        share = self.cores // self.slots
        return share if share > 1 else 2

    def line(self) -> str:
        held = f"{self.busy} of {self.slots} remote slot(s) held from this Mac"
        if self.state == "up":
            return (
                f"windows: {self.free} of {self.slots} remote slot(s) free, {self.jobs} check jobs each on "
                f"{self.cores} CPUs; {held}"
            )
        why = {
            "unreachable": f"{self.host or 'the box'} did not answer in {REMOTE_PROBE:g} s",
            "operating": "the operating flag is set (agents do nothing on the box, R74)",
            "unset": "HART_WIN_SSH or HART_WIN_SSH_PORT is not set",
        }[self.state]
        return f"windows: unusable: {why}; {held}"


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def busy_load() -> float | None:
    raw = os.environ.get("HART_BUSY_LOAD", "").strip()
    try:
        value = float(raw) if raw else math.nan
    except ValueError:
        value = math.nan
    return value if math.isfinite(value) and value >= 0 else None


def heavy_dir() -> Path:
    return Path(os.environ.get("HART_HEAVY_DIR") or Path.home() / ".cache/hart/heavy")


def lock_free(path: Path) -> bool:
    try:
        with open(path, "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(handle, fcntl.LOCK_UN)
            return True
    except BlockingIOError:
        return False
    except OSError:
        return True


def slot_paths(folder: Path, slots: int) -> list[Path]:
    return [folder / f"slot-{i}.lock" for i in range(slots)]


def heavy_busy(folder: Path, slots: int) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    return sum(1 for path in slot_paths(folder, slots) if not lock_free(path))


def snapshot(
    load: Callable[[], tuple[float, float, float]] = os.getloadavg,
    claude: Callable[[], claude_busy.ClaudeCount | None] = claude_busy.sample,
) -> Snapshot:
    cores = env_int("HART_CORES", os.cpu_count() or 1)
    slots = env_int("HART_HEAVY_SLOTS", 1)
    max_agents = env_int("HART_MAX_AGENTS", cores)
    load1, load5, _ = load()
    seen = claude()
    return Snapshot(
        cores=cores,
        load1=load1,
        load5=load5,
        # why: an unread process list holds at the ceiling rather than counting no one
        claude=max_agents if seen is None else seen.busy,
        claude_running=None if seen is None else seen.running,
        claude_read=seen is not None,
        max_agents=max_agents,
        heavy_slots=slots,
        heavy_busy=heavy_busy(heavy_dir(), slots),
        busy_load=busy_load(),
        golden_busy=heavy_busy(heavy_dir() / GOLDEN_DIR, GOLDEN_SLOTS),
    )


def host_setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    from hartlib.control import hosts

    return (hosts.read_env_file().get(name) or hosts.read_env_file(hosts.DEFAULTS_FILE).get(name) or "").strip()


def reachable(host: str, port: int, timeout: float = REMOTE_PROBE) -> bool:
    answered: list[bool] = []

    def connect() -> None:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                answered.append(True)
        except OSError:
            pass

    probe = threading.Thread(target=connect, daemon=True)
    probe.start()
    probe.join(timeout)
    return bool(answered)


def remote_busy(base: str, slots: int, now: float | None = None, alive: Callable[[int], bool] = pid_alive) -> int:
    now = time.time() if now is None else now
    busy = 0
    for i in range(1, slots + 1):
        folder = Path(f"{base}.{i}")
        if not folder.is_dir():
            continue
        try:
            fields = (folder / "owner").read_text().split()
        except OSError:
            fields = []
        pid = int(fields[0]) if fields[:1] and fields[0].isdigit() else 0
        since = int(fields[1]) if fields[1:2] and fields[1].isdigit() else int(folder.stat().st_mtime)
        # why: win_run.sh's take_lock rule; a gone holder frees the slot, the age covers only a slot with no pid yet
        if alive(pid) if pid else now - since <= env_int("WIN_RUN_LOCK_STALE", REMOTE_STALE):
            busy += 1
    return busy


def probe_cache() -> Path:
    return Path(os.environ.get("HART_PROBE_CACHE") or Path.home() / ".cache/hart/remote-probe.json")


def cached_probe(
    host: str, port: int, probe: Callable[[str, int], bool] = reachable, now: Callable[[], float] = time.time
) -> bool:
    path = probe_cache()
    try:
        seen = json.loads(path.read_text())
        if seen["host"] == host and seen["port"] == port and 0 <= now() - seen["at"] < PROBE_TTL:
            return bool(seen["ok"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    ok = probe(host, port)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"host": host, "port": port, "ok": ok, "at": now()}))
    except OSError:
        pass
    return ok


def win_cores(logs: Path | None = None) -> int:
    # why: win_run.sh's status line says "(WSL, N CPUs, ...)": nproc there, after any .wslconfig cap
    from hartlib.core.paths import cache_dir

    try:
        found = sorted((logs or cache_dir("remote-logs")).glob("*.log"), key=os.path.getmtime, reverse=True)
        heads = [log.read_bytes()[:200_000].decode("utf-8", "replace") for log in found[:3]]
    except OSError:
        return REMOTE_CORES
    seen = [int(m.group(1)) for head in heads if (m := re.search(r"\(WSL, (\d+) CPUs", head))]
    return seen[0] if seen else REMOTE_CORES


def remote_snapshot(probe: Callable[[str, int], bool] = cached_probe) -> Remote:
    slots = max(1, env_int("WIN_RUN_SLOTS", REMOTE_SLOTS))
    busy = remote_busy(os.environ.get("WIN_RUN_LOCK") or "/tmp/hart-remote.lock", slots)
    cores = env_int("HART_WIN_CORES", 0) or win_cores()
    flag = Path(os.environ.get("HART_OPERATING_FLAG") or Path.home() / ".hart_operating")
    if flag.exists():
        return Remote("operating", slots, busy, cores)
    host = host_setting("HART_WIN_SSH").rpartition("@")[2]
    port = host_setting("HART_WIN_SSH_PORT")
    if not host or not port.isdigit():
        return Remote("unset", slots, busy, cores)
    return Remote("up" if probe(host, int(port)) else "unreachable", slots, busy, cores, host)


@contextmanager
def heavy_slot(
    folder: Path, slots: int, say: Callable[[str], None], sleep: Callable[[float], None] = time.sleep
) -> Iterator[TextIO]:
    folder.mkdir(parents=True, exist_ok=True)
    waited = 0.0
    while True:
        for path in slot_paths(folder, slots):
            handle = open(path, "a+")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.close()
                continue
            try:
                handle.seek(0)
                handle.truncate()
                handle.write(f"{os.getpid()} {' '.join(sys.argv)}\n")
                handle.flush()
                yield handle
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
                handle.close()
            return
        if waited % 60 < POLL:
            say(f"capacity: all {slots} heavy slot(s) taken; waiting ({waited:.0f} s)")
        sleep(POLL)
        waited += POLL


Pool = Literal["heavy", "golden"]


class CpuUse(NamedTuple):
    free: float  # cores idle over the last second
    top: str  # the three busiest programs, name:percent of a core


def cpu_use(cores: int) -> CpuUse | None:
    # why: top's first sample is since boot, so the second one counts; None (not a Mac, no answer) leaves the load rule
    if sys.platform != "darwin":
        return None
    argv = ["/usr/bin/top", "-l", "2", "-s", "1", "-n", "3", "-o", "cpu", "-stats", "cpu,command"]
    try:
        out = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=20, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    last = out[out.rfind("CPU usage:") :]
    idle = re.search(r"([\d.]+)% idle", last)
    if idle is None:
        return None
    rows = re.findall(r"^([\d.]+)\s+(\S.*?)\s*$", last, re.M)
    return CpuUse(cores * float(idle[1]) / 100, ",".join(f"{timing_rows.slug(n)}:{float(c):.0f}" for c, n in rows))


def wait_for_load(
    say: Callable[[str], None],
    sleep: Callable[[float], None],
    snap: Callable[[], Snapshot],
    use: Callable[[int], CpuUse | None] = cpu_use,
) -> None:
    # why: before a lock is taken, so a wait never holds a slot another job could use. The load stays high for minutes
    # after a build ends, so over the guard the CPU decides: free cores start the job at once
    max_wait, began, first = env_int("HART_HEAVY_MAX_LOAD_WAIT", 60), time.monotonic(), True
    waited, detail = 0.0, ""
    while (current := snap()).overloaded:
        now = use(current.cores)
        if now is not None and now.free >= FREE_CORES:
            break
        seen = "CPU not read" if now is None else f"{now.free:.1f} cores free, busiest {now.top}"
        if waited >= max_wait:
            say(f"capacity: still busy after {waited:.0f} s; running anyway ({seen})")
            break
        if first:
            say(f"capacity: waiting up to {max_wait} s for {FREE_CORES} free cores ({seen}; {current.describe()})")
            detail = "" if now is None else f"free={now.free:.1f} top={now.top}"
            first = False
        sleep(CPU_POLL)
        waited = time.monotonic() - began
    if not first:
        timing_rows.note("heavy-load", detail=detail, runner="wait")
        timing_rows.record("wait", "heavy-load", time.monotonic() - began, "ok")


def run_heavy(
    cmd: list[str],
    say: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
    snap: Callable[[], Snapshot] = snapshot,
    pool: Pool = "heavy",
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> int:
    if pool == "heavy":
        wait_for_load(say, sleep, snap)
    folder, slots = (
        (heavy_dir(), env_int("HART_HEAVY_SLOTS", 1)) if pool == "heavy" else (heavy_dir() / GOLDEN_DIR, GOLDEN_SLOTS)
    )
    queued = time.monotonic()
    with heavy_slot(folder, slots, say, sleep) as lock:
        timing_rows.record("wait", f"{pool}-slot", time.monotonic() - queued, "ok")
        return subprocess.run(cmd, pass_fds=(lock.fileno(),), cwd=cwd, env=env, timeout=timeout).returncode


def git_out(*args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as err:
        return 1, str(err)
    return done.returncode, done.stdout.strip()


def not_sendable(git: Callable[..., tuple[int, str]] = git_out) -> str:
    rc, head = git("rev-parse", "--verify", "HEAD")
    if rc != 0 or not head:
        return "this checkout has no commit"
    rc, dirty = git("status", "--porcelain")
    if rc != 0 or dirty:
        return "uncommitted or untracked changes here would not be sent (commit them first)"
    return ""


def make_remote_argv(cmd: list[str]) -> list[str]:
    return [str(ROOT / "tools/hosts/win_run.sh"), "--", "bash", "-c", shlex.join(cmd)]


class HeavyProbes(NamedTuple):
    mac: Callable[[], Snapshot] = snapshot
    box: Callable[[], Remote] = remote_snapshot
    sendable: Callable[[], str] = not_sendable


def heavy_can(mac: Snapshot, box: Callable[[], Remote], host: str | None = None) -> tuple[bool, str]:
    go, line = mac.can("heavy")
    if host == "mac":
        return go, f"{line}; for a job that only runs on the Mac (HOST=mac)"
    if not mac.busy:
        return go, f"{line}; runs on the Mac"
    remote = box()
    if remote.free > 0:
        return True, (
            f"go: runs on Windows ({remote.free} remote slot(s) free; a job that only runs on the Mac: "
            f"{'go' if go else 'hold'}); {mac.describe()}"
        )
    return go, f"{line}; runs on the Mac (no free Windows slot)"


def run_heavy_or_remote(
    cmd: list[str],
    say: Callable[[str], None],
    probes: HeavyProbes = HeavyProbes(),
    run: Callable[[list[str]], int] = lambda argv: subprocess.run(argv).returncode,
    local: Callable[[list[str]], int] | None = None,
) -> int:
    on_mac = local or (lambda c: run_heavy(c, say))
    mac = probes.mac()
    if not mac.busy:
        return on_mac(cmd)
    box = probes.box()
    if box.free == 0:
        say(f"capacity: the Mac is busy and no Windows slot is free ({box.line()}); running on the Mac")
        return on_mac(cmd)
    problem = probes.sendable()
    if problem:
        say(f"capacity: the Mac is busy; not sent to Windows: {problem}; running on the Mac")
        return on_mac(cmd)
    argv = make_remote_argv(cmd)
    say(f"capacity: the Mac is busy ({mac.describe()}); running on Windows: {shlex.join(argv)}")
    code = run(argv)
    if code == EXIT_BOX_DOWN:
        say("capacity: the Windows box could not take it (exit 3); running on the Mac")
        return on_mac(cmd)
    return code


def duration(text: str) -> float:
    raw = text.strip().lower()
    unit = {"s": 1, "m": 60, "h": 3600}.get(raw[-1:], 0)
    try:
        value = float(raw[:-1] if unit else raw) * (unit or 1)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a duration: {text!r} (use 90s, 20m or 1h)") from None
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"not a finite, non-negative duration: {text!r}")
    return value


class Clock(NamedTuple):
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.monotonic


def wait_for(
    kind: Kind | Literal["mac-heavy"],
    timeout: float,
    snap: Callable[[], Snapshot] = snapshot,
    clock: Clock = Clock(),
    say: Callable[[str], None] = lambda line: print(line, file=sys.stderr, flush=True),
) -> tuple[bool, str]:
    host = "mac" if kind == "mac-heavy" else None
    slot: Kind = "heavy" if kind == "mac-heavy" else kind
    sleep, now = clock
    start, next_say = now(), 0.0
    while True:
        go, line = heavy_can(snap(), remote_snapshot, host) if slot == "heavy" else snap().can(slot)
        waited = now() - start
        if go or waited + WAIT_POLL > timeout:
            return go, line
        if waited >= next_say:
            say(f"capacity: waiting for a {kind} slot ({waited:.0f} of {timeout:.0f} s); {line}")
            next_say = (waited // WAIT_SAY + 1) * WAIT_SAY
        sleep(WAIT_POLL)


def main_heavy(args: list[str]) -> int:
    flag = next((f for f in (["--remote-ok"], ["--pool", "golden"]) if args[: len(f)] == f), [])
    rest = args[len(flag) :]
    cmd = rest[1:] if rest[:1] == ["--"] else rest
    if not cmd or cmd[0].startswith("--"):
        print("usage: capacity.py heavy [--remote-ok | --pool golden] -- CMD [ARG ...]", file=sys.stderr)
        return EXIT_USAGE

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    if flag == ["--remote-ok"]:
        return run_heavy_or_remote(cmd, say)
    return run_heavy(cmd, say, pool="golden" if flag else "heavy")


def main_can(opts: argparse.Namespace, out: TextIO) -> int:
    if opts.wait:
        want: Kind | Literal["mac-heavy"] = "mac-heavy" if opts.host == "mac" else opts.can
        go, line = wait_for(want, WAIT_TIMEOUT if opts.timeout is None else opts.timeout)
    elif opts.can == "heavy":
        go, line = heavy_can(snapshot(), remote_snapshot, opts.host)
    else:
        go, line = snapshot().can(opts.can)
    print(line, file=out)
    if opts.can == "heavy" and opts.host != "mac":
        print(remote_snapshot().line(), file=out)
    return EXIT_GO if go else EXIT_HOLD


def worktrees_live(git: Callable[..., tuple[int, str]] = git_out) -> int | None:
    code, out = git("worktree", "list", "--porcelain")
    if code != 0:
        return None
    paths = [line.removeprefix("worktree ") for line in out.splitlines() if line.startswith("worktree ")]
    return sum(not ship_locks.held(path) for path in paths[1:])


def worktrees_line(live: int | None) -> str:
    # why: decision 2 of wiki/projects/housekeeping-rest.md: the count is shown here, not scored on the card
    return "worktrees: not read" if live is None else f"worktrees: {live} live besides the main checkout (unscored)"


def print_slots(out: TextIO) -> int:
    import pool_lines

    print(*pool_lines.lines(snapshot, remote_snapshot), worktrees_line(worktrees_live()), sep="\n", file=out)
    return EXIT_GO


def print_advice(kind: str, out: TextIO) -> int:
    import pool_lines

    print(*pool_lines.advice(kind, snapshot, remote_snapshot), sep="\n", file=out)
    return EXIT_GO


def main(argv: list[str] | None = None, out: TextIO = sys.stdout) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["heavy"]:
        return main_heavy(args[1:])
    parser = argparse.ArgumentParser(description="Free agent and heavy-job slots now.", epilog=USAGE)
    parser.add_argument("--can", choices=("light", "edit", "heavy"))
    parser.add_argument("--wait", action="store_true", help="with --can: check every 30 s until it fits")
    parser.add_argument("--timeout", type=duration, help="with --wait: give up after this long (default 30m)")
    parser.add_argument(
        "--host", choices=("mac",), help="with --can heavy: the job only runs on the Mac; ignore Windows"
    )
    parser.add_argument(
        "--for",
        dest="job",
        choices=("edit", "review", "heavy", "measure"),
        help="which pool should take this kind of job, and the next best; advice only, exits 0 (goes without --can)",
    )
    opts = parser.parse_args(args)
    if opts.job and opts.can:
        parser.error("--for goes without --can")
    if opts.host and opts.can != "heavy":
        parser.error("--host needs --can heavy")
    if (opts.wait or opts.timeout is not None) and not opts.can:
        parser.error("--wait and --timeout need --can")
    if opts.timeout is not None and not opts.wait:
        parser.error("--timeout needs --wait")
    if opts.job:
        return print_advice(opts.job, out)
    return main_can(opts, out) if opts.can else print_slots(out)


if __name__ == "__main__":
    sys.exit(main())
