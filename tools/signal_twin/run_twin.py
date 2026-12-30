#!/usr/bin/env hart-python
"""Run the signal twin once: JMRI on the twin tables copy, one block occupied, one mast read over JSON.

Every run makes a fresh scratch folder with the twin tables copy (``twin_tables``) and a twin profile with no hardware
connection (``twin_profile``), checks both and the operating flag, and only then starts JMRI from the install on that
profile and settings folder. ``--jmri gui`` (the default) starts the PanelPro app's own launcher (``StartJMRI``), as
``make panelpro-test`` does, because only a GUI JMRI loads Layout Editor panels and so the layout-block routing the
SML pairs use (owner decision 3, archive/history/wiki/projects/future-directions.md part B); ``--jmri faceless`` starts ``JmriFaceless``, which loads no panel.

The twin JMRI is kept apart from the owner's: it refuses to start while any other JMRI or CATS runs for this user
(``other_jmri``), its environment drops ``JMRI_OPTIONS`` and the other launcher variables, and ``HOME`` and
``user.home`` point into the scratch folder, so neither the settings folder, the profile nor the user files can fall
back to the owner's. After the start it reads the java command line and refuses one that does not name the twin's
settings folder and profile (``check_launch``). The JSON server listens on ``--port``; the runner talks to it on
127.0.0.1 only. It never publishes to MQTT, commands a turnout, Stores, or uses a host. JMRI is stopped through its
own process group (the launcher and its java child), never by name.

    python3 tools/signal_twin/run_twin.py --scratch <empty folder> [--mast "Mast 4LA"] [--block "OS Switch 3"]

Prints the timings and aspects and writes them to ``<scratch>/result.json``.
"""

from __future__ import annotations

import argparse
import codecs
import json
import os
import signal
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
from twin_profile import TwinProfile, check_profile, install_images, write_profile  # noqa: E402
from twin_routes import built_in  # noqa: E402
from twin_tables import TwinError, build_twin, check_twin_tables, logic_delay, paths, summary  # noqa: E402

OPERATING = paths.REPO_ROOT / "tools/hosts/operating.sh"
ACTIVE, INACTIVE = 2, 4  # JMRI JSON sensor states
CLOSED, THROWN = 2, 4  # JMRI JSON turnout states
HOST = "127.0.0.1"
LAUNCHERS = {"gui": Path("PanelPro.app/Contents/MacOS/StartJMRI"), "faceless": Path("JmriFaceless.command")}
# the launcher variables StartJMRI reads (JMRI_OPTIONS adds JVM options, DEBUG writes the launcher log)
LAUNCHER_ENV = ("JMRI_OPTIONS", "JMRI_SERIAL_PORTS", "DEBUG", "JEMMY", "CLASSNAME", "CONFIGNAME")
# any JMRI app or CATS: its launcher or its java (hartlib.layout.tables' pattern, plus JmriFaceless and the launchers)
OTHER_JMRI = (
    r"StartJMRI|JmriFaceless|apps\.JmriFaceless|cats\.apps\.Crandic|apps\.PanelPro\.PanelPro|"
    r"apps\.gui3\.dp3\.DecoderPro3|apps\.DecoderPro|apps\.DispatcherPro|apps\.SoundPro|apps\.LccPro"
)
OWNER_SETTINGS = Path.home() / "Library/Preferences/JMRI"


def operating_status() -> str:
    """The first line of ``operating.sh status``: "not operating" or who is operating."""
    try:
        proc = subprocess.run([str(OPERATING), "status"], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TwinError(f"cannot read the operating flag with {OPERATING}: {exc}") from exc
    lines = (proc.stdout or proc.stderr).strip().splitlines()
    return lines[0] if lines else f"operating.sh status printed nothing (exit {proc.returncode})"


def block_sensor(tables: ET.Element, block: str) -> str:
    """The occupancy sensor of the layout block whose user name is ``block``, in the parsed twin copy."""
    for lb in tables.iter("layoutblock"):
        if (lb.findtext("userName") or "").strip() == block:
            sensor = lb.get("occupancysensor", "")
            if not sensor:
                raise TwinError(f"layout block {block!r} has no occupancy sensor")
            return sensor
    raise TwinError(f"no layout block named {block!r} in the twin tables")


def system_name(tables: ET.Element, tag: str, name: str) -> str:
    """The system name of the ``tag`` bean (sensor, signalmast) whose user or system name is ``name``."""
    for bean in tables.iter(tag):
        system = (bean.findtext("systemName") or "").strip()
        if name in (system, (bean.findtext("userName") or "").strip()):
            return system
    raise TwinError(f"no {tag} named {name!r} in the twin tables")


class JsonClient:
    """A JMRI JSON socket client: one connection per request, the reply matched by the request's ``id``.

    JMRI 5.16's JSON socket server pushes an update for every bean a connection has named (the listener
    ``JsonNamedBeanSocketService`` adds after its reply) from whichever thread changed the bean, and
    ``JmriConnection.sendMessage`` writes a socket message with ``DataOutputStream.writeBytes`` and no lock, so a
    push can land in the middle of a reply and leave text that never parses. ``JsonServer.handleClient`` also reads
    each message with a fresh Jackson ``readTree``, which drops a second message that arrives in the same read.
    A connection that sends one request and closes after its reply gets no pushes (closing removes the listeners),
    and a positive root ``id``, which JMRI echoes, tells the reply from JMRI's opening ``hello``."""

    def __init__(self, port: int, timeout: float) -> None:
        self.port, self.timeout = port, timeout
        self._connect().close()  # an OSError here: the server is not up yet
        self.sock: Any = None
        self.buf = ""
        self.decoder = json.JSONDecoder()
        self.utf8 = codecs.getincrementaldecoder("utf-8")()  # a character split across two recv chunks
        self.skipped: list[str] = []  # replies that did not answer the request waited on, for the error text
        self.last_id = 0

    def _connect(self) -> Any:
        return socket.create_connection((HOST, self.port), timeout=self.timeout)

    def close(self) -> None:
        """Nothing stays open between requests."""

    def _next(self, deadline: float, what: str = "a request") -> Any:
        while True:
            text = self.buf.lstrip()
            if text:
                try:
                    obj, end = self.decoder.raw_decode(text)
                    self.buf = text[end:]
                    return obj
                except json.JSONDecodeError:
                    pass
            if time.monotonic() > deadline:
                raise TwinError(
                    f"no reply from the JMRI JSON server in time to {what} (last other replies: "
                    f"{', '.join(self.skipped[-5:]) or 'none'}; unparsed: {text[:160]!r})"
                )
            try:
                chunk = self.sock.recv(65536)
            except TimeoutError:  # the socket's own timeout is one quiet spell; the caller's deadline decides
                continue
            if not chunk:
                raise TwinError("JMRI closed the JSON connection")
            self.buf += self.utf8.decode(chunk)

    def request(self, kind: str, name: str, method: str = "get", wait: float = 10.0, **data: Any) -> dict[str, Any]:
        self.last_id += 1
        rid = self.last_id
        message = {"type": kind, "method": method, "id": rid, "data": {"name": name, **data}}
        self.sock, self.buf = self._connect(), ""
        self.utf8.reset()
        try:
            self.sock.sendall((json.dumps(message) + "\n").encode("utf-8"))
            return self._reply(rid, kind, name, method, time.monotonic() + wait)
        finally:
            self.sock.close()

    def _reply(self, rid: int, kind: str, name: str, method: str, deadline: float) -> dict[str, Any]:
        while True:
            reply = self._next(deadline, f"{method} {kind} {name!r}")
            for item in reply if isinstance(reply, list) else [reply]:
                if item.get("type") == "error" and item.get("id") in (None, rid):
                    raise TwinError(f"JMRI JSON error for {method} {kind} {name!r}: {item.get('data')}")
                if item.get("id") == rid and item.get("type") == kind and item.get("data", {}).get("name") == name:
                    return dict(item["data"])
                self.skipped.append(f"{item.get('type')} {item.get('data', {}).get('name')!r}"[:80])
                del self.skipped[:-20]


def other_jmri() -> list[str]:
    """The ``pid command`` lines of every JMRI app or CATS this user runs (none: an empty list)."""
    try:
        proc = subprocess.run(
            ["pgrep", "-u", str(os.getuid()), "-fl", OTHER_JMRI],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TwinError(f"cannot tell whether another JMRI runs (pgrep: {exc})") from exc
    if proc.returncode not in (0, 1):
        raise TwinError(f"cannot tell whether another JMRI runs (pgrep exit {proc.returncode}: {proc.stderr.strip()})")
    return [line[:160] for line in proc.stdout.splitlines() if line.strip()]


def launch_command(jmri_home: Path, twin: TwinProfile, mode: str) -> tuple[list[str], dict[str, str]]:
    """The twin's launcher arguments and environment: the twin settings folder and profile, ``HOME`` and
    ``user.home`` in the scratch folder, and none of the launcher variables the caller's shell may hold."""
    if mode not in LAUNCHERS:
        raise TwinError(f"JMRI mode {mode!r} is not one of {', '.join(LAUNCHERS)}")
    launcher = jmri_home / LAUNCHERS[mode]
    if not launcher.is_file():
        raise TwinError(f"no {mode} JMRI launcher at {launcher}")
    for path in (twin.settings, twin.profile, twin.userfiles):
        real = Path(os.path.realpath(path))
        if (
            real == OWNER_SETTINGS
            or OWNER_SETTINGS in real.parents
            or real == Path(os.path.realpath(paths.JMRI_USER_FILES))
        ):
            raise TwinError(f"the twin's {path} is the owner's JMRI folder")
    home = twin.userfiles.parent / "home"
    args = [str(launcher), f"--settingsdir={twin.settings}", f"--profile={twin.profile}", f"-Duser.home={home}"]
    env = {k: v for k, v in os.environ.items() if k not in LAUNCHER_ENV}
    env["HOME"] = str(home)
    return args, env


def start_jmri(jmri_home: Path, twin: TwinProfile, log: Path, mode: str = "gui") -> subprocess.Popen[bytes]:
    """Start one twin JMRI in its own process group; refuse while any other JMRI or CATS runs."""
    args, env = launch_command(jmri_home, twin, mode)
    running = other_jmri()
    if running:
        raise TwinError(
            "another JMRI or CATS runs, so the twin does not start (it never shares the screen or "
            "the machine with the owner's PanelPro, and runs one at a time); quit it first:\n  " + "\n  ".join(running)
        )
    Path(env["HOME"]).mkdir(exist_ok=True)
    with log.open("wb") as out:
        return subprocess.Popen(
            args, cwd=twin.settings, env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True
        )


def check_launch(command: str, twin: TwinProfile) -> None:
    """Refuse a twin java command line that does not name the twin's settings folder, profile and home."""
    want = (
        f"-Djmri.prefsdir={twin.settings}",
        f"-Dorg.jmri.profile={twin.profile}",
        f"-Duser.home={twin.userfiles.parent / 'home'}",
    )
    words = command.split()
    missing = [w for w in want if w not in words]
    owner = [w for w in words if str(OWNER_SETTINGS) in w or "My_JMRI_Railroad" in w]
    if missing or owner:
        raise TwinError(
            f"the twin java does not run on the twin profile alone (missing {missing}, owner's {owner}):"
            f" {command[:400]}"
        )


def java_command(proc: subprocess.Popen[bytes]) -> str | None:
    """The command line of the JMRI java in the launcher's process group, once it has started: not the launcher
    and not its Java version check (whose class, not jar, names JavaVersionCheckWindow; every classpath holds the jar)."""
    found = subprocess.run(["pgrep", "-g", str(proc.pid)], capture_output=True, text=True, timeout=10, check=False)
    for pid in found.stdout.split():
        cmd = subprocess.run(
            ["ps", "-ww", "-o", "command=", "-p", pid], capture_output=True, text=True, timeout=10, check=False
        ).stdout.strip()
        words = cmd.split()
        if (
            "-cp" in words
            and any(w.startswith("-Djmri.prefsdir=") for w in words)
            and "apps.JavaVersionCheckWindow" not in words
        ):
            return cmd
    return None


def stop_jmri(proc: subprocess.Popen[bytes], grace: float = 30.0) -> str:
    """Stop the launcher's process group (it and its java child) by its id; return how it ended."""
    if proc.poll() is not None:
        return f"already exited ({proc.returncode})"
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        proc.wait(10)
        return f"exited before the stop ({proc.returncode})"
    try:
        proc.wait(grace)
        return "stopped (SIGTERM)"
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(10)
        return "killed (SIGKILL)"
    except KeyboardInterrupt:  # a second Ctrl-C during the grace wait: stop the group now, then pass it on
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(10)
        raise


def _interrupt(signum: int, _frame: object) -> None:
    raise KeyboardInterrupt(f"signal {signum}")


STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)  # raised as KeyboardInterrupt while a TwinSession runs


def wait_ready(
    proc: subprocess.Popen[bytes], port: int, mast: str, timeout: float, twin: TwinProfile | None = None
) -> JsonClient:
    """Wait until the JSON server answers for ``mast``: the tables load before the server starts (profile order).
    With ``twin``, the java command line must pass ``check_launch`` before the server is used."""
    deadline = time.monotonic() + timeout
    checked = twin is None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise TwinError(f"JMRI exited ({proc.returncode}) before it was ready")
        if not checked and twin is not None:
            command = java_command(proc)
            if command is None:
                time.sleep(0.5)
                continue
            check_launch(command, twin)
            checked = True
        try:
            client = JsonClient(port, 5.0)
        except OSError:
            time.sleep(0.5)
            continue
        client.request("signalMast", mast, wait=15.0)
        return client
    raise TwinError(f"JMRI JSON server on port {port} did not answer within {timeout:.0f} s")


def watch_aspect(client: JsonClient, mast: str, before: str | None, wait: float) -> str | None:
    """Poll the mast until its aspect differs from ``before`` or ``wait`` seconds pass; return the last aspect.
    With ``before`` None it polls the whole window, so the reading is the aspect the mast settled on."""
    deadline = time.monotonic() + wait
    aspect = before
    while time.monotonic() < deadline:
        aspect = client.request("signalMast", mast).get("aspect")
        if before is not None and aspect != before:
            break
        time.sleep(0.5)
    return aspect


def prepare(
    scratch: Path, tables: Path, port: int, scripts: tuple[Path, ...] = (), logic_delay_ms: int | None = None
) -> tuple[TwinProfile, str]:
    """Build and check the twin copy and profile; refuse when the layout is being operated. ``scripts`` are the
    twin's own read-only Jython scripts the profile runs after the tables load (``twin_profile.ALLOWED_SCRIPTS``)."""
    copy = scratch / "twin" / "tables.xml"
    renames = build_twin(tables, copy, logic_delay_ms)
    twin = write_profile(scratch / "jmri", copy, port, scripts)
    install_images(twin)
    check_twin_tables(twin.tables)
    check_profile(twin)
    status = operating_status()
    if status != "not operating":
        raise TwinError(f"the operating flag says {status!r}; the twin does not start while the layout is operated")
    return twin, summary(renames)


class Feedback(NamedTuple):
    """A TWOSENSOR turnout's feedback sensors, by system name: ``thrown`` (sensor1) and ``closed`` (sensor2)."""

    thrown: str
    closed: str


class Names:
    """System names by user or system name, for one parsed tables tree, built once."""

    def __init__(self, tables: ET.Element) -> None:
        self.by_tag: dict[str, dict[str, str]] = {}
        for tag in ("sensor", "turnout", "signalmast"):
            index: dict[str, str] = {}
            for bean in tables.iter(tag):
                system = (bean.findtext("systemName") or "").strip()
                if system:
                    index[system] = system
                    user = (bean.findtext("userName") or "").strip()
                    if user:
                        index.setdefault(user, system)
            self.by_tag[tag] = index

    def system(self, tag: str, name: str) -> str:
        try:
            return self.by_tag[tag][name]
        except KeyError:
            raise TwinError(f"no {tag} named {name!r} in the twin tables") from None


def all_block_sensors(root: ET.Element) -> list[str]:
    """Every layout block's occupancy sensor, by system name, so a run starts from an empty layout."""
    names = Names(root)
    found = {lb.get("occupancysensor", "") for lb in root.iter("layoutblock")} - {""}
    return sorted({names.system("sensor", s) for s in found})


def turnout_feedback(tables: ET.Element, names: Names) -> dict[str, Feedback | None]:
    """Each turnout's system name and its feedback sensors: None for DIRECT, a ``Feedback`` for TWOSENSOR. Any
    other mode (or an inverted TWOSENSOR) is refused: the twin would not know which sensor to set."""
    out: dict[str, Feedback | None] = {}
    for bean in tables.iter("turnout"):
        system = (bean.findtext("systemName") or "").strip()
        mode = bean.get("feedback", "DIRECT")
        if mode == "DIRECT":
            out[system] = None
        elif mode == "TWOSENSOR" and bean.get("inverted", "false") == "false":
            out[system] = Feedback(
                names.system("sensor", bean.get("sensor1", "")), names.system("sensor", bean.get("sensor2", ""))
            )
        else:
            raise TwinError(
                f"turnout {system}: feedback {mode} inverted={bean.get('inverted')} is not one the twin sets"
            )
    return out


def shared_feedback(feedback: Mapping[str, Feedback | None]) -> dict[str, tuple[str, ...]]:
    """Each turnout whose feedback sensors another turnout also uses, and those other turnouts. Two names on one
    sensor pair (``DCC Switch 3`` and ``Switch 3``) are one set of points, so the twin sets them together: set
    apart, the second one's feedback posts overwrite the first's and its known state no longer follows its command."""
    by_pair: dict[Feedback, list[str]] = {}
    for name, fb in feedback.items():
        if fb is not None:
            by_pair.setdefault(fb, []).append(name)
    return {
        name: tuple(n for n in names if n != name) for names in by_pair.values() if len(names) > 1 for name in names
    }


class DeviceSetter:
    """Posts sensor and turnout states over JSON, only where they differ from what it last posted. A sensor post
    whose reply does not carry the state that was set is a TwinError.
    A turnout with feedback gets its feedback sensors set too, so its known state follows the command.
    Something else in JMRI can move a turnout after the twin posted it (the tables' start-up LogixNG sets each
    turnout's start position, and it can run after ``set_all_known``), so ``apply`` reads every turnout it was
    given back and posts again where JMRI's known state differs."""

    attempts = 3  # posts of one turnout before its known state still differing is a TwinError
    settle = 0.25  # seconds between a re-post and the next read-back

    def __init__(self, client: JsonClient, feedback: Mapping[str, Feedback | None]) -> None:
        self.client = client
        self.feedback = dict(feedback)
        self.sensors: dict[str, int] = {}
        self.turnouts: dict[str, int] = {}

    def sensor(self, name: str, state: int) -> None:
        """Post ``state`` unless it was the last one posted; JMRI's reply must carry the state that was set."""
        if state not in (ACTIVE, INACTIVE):
            raise TwinError(f"sensor {name}: state {state} is not ACTIVE or INACTIVE")
        if self.sensors.get(name) != state:
            reply = self.client.request("sensor", name, "post", state=state)
            if reply.get("state") != state:
                raise TwinError(f"sensor {name} reads {reply.get('state')} after it was set to {state}")
            self.sensors[name] = state

    def turnout(self, name: str, state: int) -> None:
        if state not in (CLOSED, THROWN):
            raise TwinError(f"turnout {name}: state {state} is not CLOSED or THROWN")
        if name not in self.feedback:
            raise TwinError(f"turnout {name} is not in the twin tables")
        fb = self.feedback[name]
        if fb is not None:
            self.sensor(fb.thrown, ACTIVE if state == THROWN else INACTIVE)
            self.sensor(fb.closed, ACTIVE if state == CLOSED else INACTIVE)
        if self.turnouts.get(name) != state:
            self.client.request("turnout", name, "post", state=state)
            self.turnouts[name] = state

    def apply(self, sensors: Mapping[str, int], turnouts: Mapping[str, int]) -> None:
        """Set every named turnout and sensor (posting only the changes), then confirm the turnouts."""
        for name, state in turnouts.items():
            self.turnout(name, state)
        for name, state in sensors.items():
            self.sensor(name, state)
        self.confirm(turnouts)

    def confirm(self, turnouts: Mapping[str, int]) -> None:
        """Read each turnout's known state back and post it again (feedback sensors too) where it differs; a
        turnout still wrong after ``attempts`` posts is a TwinError naming it and the state JMRI shows."""
        wrong = dict(turnouts)
        for attempt in range(self.attempts + 1):
            seen = {n: self.client.request("turnout", n).get("state") for n in wrong}
            wrong = {n: want for n, want in wrong.items() if seen[n] != want}
            if not wrong:
                return
            if attempt == self.attempts:
                break
            for name, want in wrong.items():
                self.turnouts.pop(name, None)  # what JMRI shows, not what the twin last posted
                fb = self.feedback.get(name)
                if fb is not None:
                    self.sensors.pop(fb.thrown, None)
                    self.sensors.pop(fb.closed, None)
                self.turnout(name, want)
            time.sleep(self.settle)
        names = {CLOSED: "CLOSED", THROWN: "THROWN"}
        raise TwinError(
            f"JMRI does not keep the twin's turnout states after {self.attempts} posts: "
            + ", ".join(f"{n} wanted {names[want]}, JMRI shows {seen[n]}" for n, want in sorted(wrong.items()))
        )

    def set_all_known(self, sensors: list[str], state: int = INACTIVE, turnout_state: int = CLOSED) -> None:
        """Post a known state to every turnout in the tables and to ``sensors``, whatever was posted before."""
        self.sensors.clear()
        self.turnouts.clear()
        self.apply(dict.fromkeys(sensors, state), dict.fromkeys(self.feedback, turnout_state))


class Settle(NamedTuple):
    into: float
    out: float
    hold: float


class Pause(NamedTuple):
    settle: float = 0.0
    hold: float = 0.0


NO_SETTLE = Settle(0.0, 0.0, 0.0)
POLL = 0.05


def settle_times(logic_delay_ms: int) -> Settle:
    # why: JMRI 5.16 DefaultSignalMastLogic shows a block or turnout-into-line change after 1.5 x logicDelay
    # why: and a turnout-out-of-line change after 0.5 x logicDelay; the hold is twice the longer (1.5 s at 500 ms)
    into = 1.5 * logic_delay_ms / 1000
    return Settle(into, 0.5 * logic_delay_ms / 1000, 2 * into)


def await_aspect(
    client: JsonClient, mast: str, want: Callable[[str | None], bool], wait: float, pause: Pause = Pause()
) -> tuple[str | None, bool]:
    """Sleep ``pause.settle``, then poll ``mast`` until ``want(aspect)`` holds and ``pause.hold`` seconds have passed,
    or ``wait`` runs out; return the last aspect and whether it matched. ``hold`` covers an aspect that already
    matched before the change (the SML logic delay): without it the old aspect would pass."""
    start = time.monotonic()
    time.sleep(min(pause.settle, wait))
    hold = pause.hold
    while True:
        aspect = client.request("signalMast", mast).get("aspect")
        elapsed = time.monotonic() - start
        if want(aspect) and elapsed >= hold:
            return aspect, True
        if elapsed >= wait:
            return aspect, False
        time.sleep(POLL)


class TwinSession:
    """One twin JMRI for many cases: ``with TwinSession(...) as s:`` builds and checks the copy and profile, checks
    the operating flag, starts JMRI and waits for the JSON server; on exit it stops JMRI by its process group."""

    def __init__(
        self,
        scratch: Path,
        tables: Path,
        port: int,
        jmri_home: Path,
        ready_mast: str,
        timeout: float = 240.0,
        scripts: tuple[Path, ...] = (),
        mode: str = "gui",
        logic_delay_ms: int | None = None,
    ) -> None:
        self.scratch, self.tables, self.port, self.jmri_home = scratch, tables, port, jmri_home
        self.ready_mast, self.timeout, self.scripts, self.mode = ready_mast, timeout, scripts, mode
        self.set_delay = logic_delay_ms
        self.logic_delay_ms = 0
        self.proc: subprocess.Popen[bytes] | None = None
        self.client: JsonClient | None = None
        self.stop = ""
        self.start_to_ready_s = 0.0
        self.handlers: dict[int, Any] = {}
        self.held = 0

    def __enter__(self) -> TwinSession:
        """From JMRI's start to the end of the ``with``, SIGTERM and SIGHUP raise KeyboardInterrupt as Ctrl-C does,
        so any of them reaches ``__exit__``: the twin JMRI runs in a process group of its own, which a terminal's
        Ctrl-C does not reach, and only ``stop_jmri`` stops it."""
        self.twin, self.renamed = prepare(self.scratch, self.tables, self.port, self.scripts, self.set_delay)
        self.root = ET.parse(self.twin.tables).getroot()
        self.logic_delay_ms = logic_delay(self.root)
        self.names = Names(self.root)
        mast = self.names.system("signalmast", self.ready_mast)
        # while start_jmri runs a stop signal (Ctrl-C too) is held: the new group must be in self.proc to be stopped
        self.handlers = {s: signal.signal(s, self._hold) for s in (signal.SIGINT, *STOP_SIGNALS)}
        try:
            t0 = time.monotonic()
            self.proc = start_jmri(self.jmri_home, self.twin, self.scratch / "jmri.log", self.mode)
            for s in STOP_SIGNALS:
                signal.signal(s, _interrupt)
            signal.signal(signal.SIGINT, self.handlers[signal.SIGINT])
            if self.held:
                raise KeyboardInterrupt(f"signal {self.held}")
            self.client = wait_ready(self.proc, self.port, mast, self.timeout, self.twin)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        self.start_to_ready_s = round(time.monotonic() - t0, 1)
        return self

    def _hold(self, signum: int, _frame: object) -> None:
        self.held = signum

    def __exit__(self, kind: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        try:
            if self.client is not None:
                self.client.close()
            if self.proc is not None:
                self.stop = stop_jmri(self.proc)
        finally:
            for s, handler in self.handlers.items():
                signal.signal(s, handler)
            self.handlers = {}


def run(args: argparse.Namespace) -> dict[str, Any]:
    t0 = time.monotonic()
    twin, renamed = prepare(args.scratch, args.tables, args.port)
    root = ET.parse(twin.tables).getroot()
    sensor = system_name(root, "sensor", block_sensor(root, args.block))
    mast = system_name(root, "signalmast", args.mast)
    result: dict[str, Any] = {
        "renamed": renamed,
        "mast": args.mast,
        "mast_system": mast,
        "block": args.block,
        "sensor": sensor,
    }
    t_start = time.monotonic()
    proc = start_jmri(args.jmri_home, twin, args.scratch / "jmri.log", args.jmri)
    result["pid"] = proc.pid
    try:
        client = wait_ready(proc, args.port, mast, args.timeout, twin)
        result["start_to_ready_s"] = round(time.monotonic() - t_start, 1)
        time.sleep(args.settle)
        client.request("sensor", sensor, "post", state=INACTIVE)
        result["aspect_clear"] = watch_aspect(client, mast, None, args.settle)
        client.request("sensor", sensor, "post", state=ACTIVE)
        result["aspect_occupied"] = watch_aspect(client, mast, result["aspect_clear"], args.settle)
        client.close()
    except OSError as exc:
        raise TwinError(f"lost the JMRI JSON connection on port {args.port}: {exc}") from exc
    finally:
        result["stop"] = stop_jmri(proc)
    result["total_s"] = round(time.monotonic() - t0, 1)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scratch", type=Path, required=True, help="an empty or new folder for this run's files")
    parser.add_argument("--tables", type=Path, default=paths.TABLES_XML)
    parser.add_argument("--jmri-home", type=Path, default=Path("/Applications/JMRI"))
    parser.add_argument("--port", type=int, default=22056, help="JSON server port (not PanelPro's 2056)")
    parser.add_argument(
        "--jmri",
        choices=sorted(LAUNCHERS),
        default="gui",
        help="gui: the PanelPro app (loads the Layout Editor panels); faceless: JmriFaceless",
    )
    parser.add_argument("--mast", help="default: the first mast of routes.csv")
    parser.add_argument("--block", help="layout block whose sensor is occupied (default: the one that mast protects)")
    parser.add_argument("--timeout", type=float, default=240.0, help="seconds to wait for JMRI to be ready")
    parser.add_argument("--settle", type=float, default=10.0, help="seconds to wait for a mast to change")
    args = parser.parse_args(argv)
    args.scratch = args.scratch.resolve()
    if args.scratch.exists() and any(args.scratch.iterdir()):
        print(f"run_twin: {args.scratch} is not empty; give a fresh folder", file=sys.stderr)
        return 2
    args.scratch.mkdir(parents=True, exist_ok=True)
    try:
        if not (args.mast and args.block):
            first = next(iter(built_in().values()))
            args.mast, args.block = args.mast or first.source, args.block or first.blocks[1]
        result = run(args)
    except TwinError as exc:
        print(f"run_twin: {exc}", file=sys.stderr)
        return 1
    (args.scratch / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
